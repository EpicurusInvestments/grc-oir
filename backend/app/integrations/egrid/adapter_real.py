"""Adaptador REAL de EGRID — llama de verdad a las 4 APIs documentadas por el usuario
(2026-12-05): `sending`/`SendFileDB` y `searching`/`GetInfoCFDI` (host QA,
`APIS EGRID_Timbrado.pdf`) y `CancelarCFDI`/`ObtenerEstatus` (otro host,
`API CANCELACIONES_V2.pdf`). HOY no corre por default — ver `egrid_modo` en
`app/core/config.py` y el punto único de selección en `__init__.py` — porque no hay
token real todavía; se construye completo para el día que llegue (ADR del plan de
"Timbrado real vía EGRID", `docs/arquitectura.md`).

Un timeout o un 5xx se reintenta UNA vez con un backoff corto (falla transitoria de
red/servidor); un 4xx NUNCA se reintenta (el PAC ya respondió que el request está mal,
reintentar no lo arregla).
"""

from __future__ import annotations

import base64
import binascii
import json
import time
from collections.abc import Mapping
from pathlib import Path

import httpx

from app.integrations.egrid.mapper import a_json_egrid
from app.integrations.egrid.port import (
    DatosCancelacionCfdi,
    ResultadoCancelacionCfdi,
    ResultadoConsultaCfdi,
    ResultadoConsultaEstatusCancelacion,
    ResultadoEnvioCfdi,
    ResultadoObtenerDocumento,
)
from app.integrations.timbrado.port import DatosTimbrado

#: Claves de `CancelarCFDI` documentadas como "aceptado en alguna forma" — el resto
#: (203-210/402/601/602) es un error real que se reporta tal cual.
CLAVES_CANCELACION_ACEPTADAS = frozenset({"201", "202", "211", "213", "214"})

#: Un solo reintento, backoff corto — no es una cola de reintentos, es tolerar un
#: hipo transitorio de red/servidor.
_REINTENTOS = 1
_BACKOFF_SEGUNDOS = 1.0

#: Petición del usuario (2026-12-13): el Mock Server de Postman NO captura el cuerpo
#: de un `multipart/form-data` en su log de llamadas (muestra "This request does not
#: have a body" aunque sí llegó completo) — es una limitación del producto, no
#: configurable. Esto deja la ÚLTIMA petición mandada a EGRID en un archivo aparte,
#: para abrirlo directo en el editor en vez de buscarlo en el log de la terminal.
#: Se sobrescribe en cada llamada; nunca se versiona (ver `.gitignore`).
_RUTA_ULTIMA_PETICION = Path(".egrid_ultima_peticion.json")


def _consola_segura(texto: str) -> str:
    """Escapa cualquier carácter que la consola de Windows no pueda imprimir (su code
    page casi nunca es UTF-8) en vez de dejarlo salir como '�' — esto es solo para que
    el PRINT se vea bien; el cuerpo real que se le manda a EGRID sigue en UTF-8 de
    verdad, sin tocar (ver `enviar()`), así que esto no afecta lo que de verdad viaja
    por la red."""
    return texto.encode("ascii", errors="backslashreplace").decode("ascii")


def _cuerpo_legible(
    *,
    json_body: Mapping[str, object] | None,
    files: Mapping[str, tuple[str, bytes, str]] | None,
) -> dict[str, object]:
    """Arma una sola estructura JSON-serializable para imprimir/guardar, sin importar
    si la petición real fue `json=` o `multipart/form-data` (`files=`)."""
    if json_body is not None:
        return dict(json_body)
    archivos: dict[str, object] = {}
    for campo, (nombre_archivo, contenido, content_type) in (files or {}).items():
        texto = contenido.decode("utf-8", errors="replace")
        try:
            # El único archivo real hoy (`sending`) es un JSON — si parsea, se guarda
            # ya estructurado (más legible); si no, se guarda tal cual como texto.
            cuerpo_archivo: object = json.loads(texto)
        except json.JSONDecodeError:
            cuerpo_archivo = texto
        archivos[campo] = {
            "nombre_archivo": nombre_archivo,
            "content_type": content_type,
            "contenido": cuerpo_archivo,
        }
    return {"archivos_multipart": archivos}


def _guardar_ultima_peticion(url: str, cuerpo: dict[str, object]) -> None:
    """Sobrescribe `_RUTA_ULTIMA_PETICION` con la última petición mandada a EGRID —
    pensado para abrirse directo en el editor, ya que el Mock Server de Postman no
    muestra el cuerpo de un `multipart/form-data` en su log de llamadas. "Mejor
    esfuerzo": si no se puede escribir (permisos, disco lleno), no debe tumbar el
    timbrado — ya se mandó la petición real antes de llegar aquí."""
    try:
        _RUTA_ULTIMA_PETICION.write_text(
            json.dumps({"url": url, "cuerpo": cuerpo}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass


def _imprimir_peticion(
    url: str,
    *,
    json_body: Mapping[str, object] | None,
    files: Mapping[str, tuple[str, bytes, str]] | None,
) -> None:
    """Dos formas de ver lo que se le manda a EGRID (petición del usuario,
    2026-12-13): en consola Y en `_RUTA_ULTIMA_PETICION` — el "Request body" del Mock
    Server de Postman no muestra bien un `multipart/form-data` (como manda
    `sending/SendFileDB`), así que ninguna de las dos depende de Postman. Solo corre
    por ESTE adaptador — el mock que usan las pruebas automáticas (`adapter_mock.py`)
    nunca pasa por aquí."""
    cuerpo = _cuerpo_legible(json_body=json_body, files=files)
    print(f"\n[EGRID] POST {url}")
    print(_consola_segura(json.dumps(cuerpo, ensure_ascii=False, indent=2)))
    _guardar_ultima_peticion(url, cuerpo)


def _decodificar_base64(valor: object) -> bytes | None:
    """`None` si el campo vino vacío/ausente o si el base64 es inválido — un XML/PDF
    que no se pudo decodificar no debe tumbar el timbrado, que ya se confirmó por
    `searching` antes de llegar aquí."""
    if not isinstance(valor, str) or not valor:
        return None
    try:
        return base64.b64decode(valor, validate=True)
    except (binascii.Error, ValueError):
        return None


class TimbradoExportEgrid:
    """Adaptador real: un `httpx.Client` por instancia (vida corta — una petición de la
    aplicación), Bearer token, timeout configurable."""

    def __init__(
        self,
        *,
        token: str,
        base_url_facturacion: str,
        base_url_cancelacion: str,
        timeout_seconds: float,
    ) -> None:
        self._token = token
        self._base_url_facturacion = base_url_facturacion.rstrip("/")
        self._base_url_cancelacion = base_url_cancelacion.rstrip("/")
        self._timeout = timeout_seconds

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    def _post_con_reintento(
        self,
        url: str,
        *,
        json_body: Mapping[str, object] | None = None,
        files: Mapping[str, tuple[str, bytes, str]] | None = None,
    ) -> httpx.Response | None:
        """`None` = se agotaron los reintentos sin una respuesta usable (el llamador lo
        traduce a `ok=False` con el motivo de red)."""
        _imprimir_peticion(url, json_body=json_body, files=files)
        intentos_restantes = _REINTENTOS + 1
        ultimo_error: Exception | None = None
        while intentos_restantes > 0:
            intentos_restantes -= 1
            try:
                with httpx.Client(timeout=self._timeout) as cliente:
                    respuesta = cliente.post(
                        url, headers=self._headers(), json=json_body, files=files
                    )
                if respuesta.status_code >= 500 and intentos_restantes > 0:
                    time.sleep(_BACKOFF_SEGUNDOS)
                    continue
                return respuesta
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                ultimo_error = exc
                if intentos_restantes > 0:
                    time.sleep(_BACKOFF_SEGUNDOS)
                    continue
        if ultimo_error is not None:
            raise ultimo_error
        return None

    # ── API del puerto ────────────────────────────────────────────────────────
    def enviar(self, datos: DatosTimbrado) -> ResultadoEnvioCfdi:
        cuerpo = json.dumps(a_json_egrid(datos), ensure_ascii=False).encode("utf-8")
        url = f"{self._base_url_facturacion}/sending/api/SendFileDB"
        try:
            respuesta = self._post_con_reintento(
                url, files={"file": (f"{datos.numero_factura}.json", cuerpo, "application/json")}
            )
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            return ResultadoEnvioCfdi(ok=False, motivo=f"Error de red con EGRID: {exc}")
        if respuesta is None:
            return ResultadoEnvioCfdi(ok=False, motivo="EGRID no respondió tras reintentar.")
        if respuesta.is_success:
            return ResultadoEnvioCfdi(ok=True)
        return ResultadoEnvioCfdi(
            ok=False,
            motivo=f"EGRID rechazó el envío ({respuesta.status_code}): {respuesta.text[:500]}",
        )

    def consultar(self, numero_factura: str, rfc_emisor: str) -> ResultadoConsultaCfdi:
        url = f"{self._base_url_facturacion}/searching/api/GetInfoCFDI"
        cuerpo = {"folioInterno": numero_factura, "rfcEmisor": rfc_emisor}
        try:
            respuesta = self._post_con_reintento(url, json_body=cuerpo)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            return ResultadoConsultaCfdi(ok=False, motivo=f"Error de red con EGRID: {exc}")
        if respuesta is None:
            return ResultadoConsultaCfdi(ok=False, motivo="EGRID no respondió tras reintentar.")
        if not respuesta.is_success:
            return ResultadoConsultaCfdi(
                ok=False,
                motivo=f"EGRID rechazó la consulta ({respuesta.status_code}): "
                f"{respuesta.text[:500]}",
            )
        datos = respuesta.json()
        return ResultadoConsultaCfdi(
            ok=True,
            uuid=datos.get("uuid"),
            rfc_receptor=datos.get("rfcReceptor"),
            estatus=datos.get("estatus"),
            msg_error=datos.get("msgError"),
        )

    def obtener_documento(
        self, uuid: str, *, obtener_pdf: bool, obtener_xml: bool
    ) -> ResultadoObtenerDocumento:
        # Provisional (petición del usuario, 2026-12-09 — ver docstring de
        # `ResultadoObtenerDocumento`): el contrato documentado de este endpoint es
        # por RANGO DE FECHAS (`FechaDe`/`FechaHasta`), no por `uuid` — se usa así
        # mientras se confirma con EGRID si también acepta/resuelve por `uuid`.
        url = f"{self._base_url_facturacion}/ApiGetDataVM/api/GetInfo"
        cuerpo = {
            "uuid": uuid,
            "ObtenerPDF": "true" if obtener_pdf else "false",
            "ObtenerXML": "true" if obtener_xml else "false",
        }
        try:
            respuesta = self._post_con_reintento(url, json_body=cuerpo)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            return ResultadoObtenerDocumento(ok=False, motivo=f"Error de red con EGRID: {exc}")
        if respuesta is None:
            return ResultadoObtenerDocumento(ok=False, motivo="EGRID no respondió tras reintentar.")
        if not respuesta.is_success:
            return ResultadoObtenerDocumento(
                ok=False,
                motivo=f"EGRID rechazó la descarga del documento ({respuesta.status_code}): "
                f"{respuesta.text[:500]}",
            )
        datos_resp = respuesta.json()
        xml_bytes = _decodificar_base64(datos_resp.get("xmlBase64"))
        pdf_bytes = _decodificar_base64(datos_resp.get("pdfBase64"))
        return ResultadoObtenerDocumento(ok=True, xml_bytes=xml_bytes, pdf_bytes=pdf_bytes)

    def cancelar(self, datos: DatosCancelacionCfdi) -> ResultadoCancelacionCfdi:
        url = f"{self._base_url_cancelacion}/canceling/api/CancelarCFDI"
        cuerpo: dict[str, object] = {
            "RFC_Emisor": datos.rfc_emisor,
            "RFC_Receptor": datos.rfc_receptor,
            "Total_CFDI": datos.total_cfdi,
            "UUID": datos.uuid,
            "TIPO_DE_CANCELACION": datos.tipo_de_cancelacion,
        }
        if datos.uuid_new:
            cuerpo["UUID_NEW"] = datos.uuid_new
        try:
            respuesta = self._post_con_reintento(url, json_body=cuerpo)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            return ResultadoCancelacionCfdi(
                ok=False, clave="", descripcion=f"Error de red con EGRID: {exc}"
            )
        if respuesta is None:
            return ResultadoCancelacionCfdi(
                ok=False, clave="", descripcion="EGRID no respondió tras reintentar."
            )
        if not respuesta.is_success:
            return ResultadoCancelacionCfdi(
                ok=False,
                clave="",
                descripcion=f"EGRID rechazó la cancelación ({respuesta.status_code}): "
                f"{respuesta.text[:500]}",
            )
        cuerpo_resp = respuesta.json()
        clave = str(cuerpo_resp.get("clave", ""))
        return ResultadoCancelacionCfdi(
            ok=clave in CLAVES_CANCELACION_ACEPTADAS,
            clave=clave,
            descripcion=cuerpo_resp.get("descripcion"),
            uuid=cuerpo_resp.get("uuid"),
        )

    def consultar_estatus_cancelacion(
        self, datos: DatosCancelacionCfdi
    ) -> ResultadoConsultaEstatusCancelacion:
        url = f"{self._base_url_cancelacion}/canceling/api/ObtenerEstatus"
        cuerpo = {
            "RFC_Emisor": datos.rfc_emisor,
            "RFC_Receptor": datos.rfc_receptor,
            "Total_CFDI": datos.total_cfdi,
            "UUID": datos.uuid,
            "TIPO_DE_CANCELACION": datos.tipo_de_cancelacion,
        }
        try:
            respuesta = self._post_con_reintento(url, json_body=cuerpo)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            return ResultadoConsultaEstatusCancelacion(
                ok=False, motivo=f"Error de red con EGRID: {exc}"
            )
        if respuesta is None:
            return ResultadoConsultaEstatusCancelacion(
                ok=False, motivo="EGRID no respondió tras reintentar."
            )
        if not respuesta.is_success:
            return ResultadoConsultaEstatusCancelacion(
                ok=False,
                motivo=f"EGRID rechazó la consulta de estatus ({respuesta.status_code}): "
                f"{respuesta.text[:500]}",
            )
        datos_resp = respuesta.json()
        return ResultadoConsultaEstatusCancelacion(
            ok=True,
            estado_sat=datos_resp.get("estadoSAT"),
            estatus_cancelacion_sat=datos_resp.get("estatusCancelacionSAT"),
            es_cancelable_sat=datos_resp.get("esCancelableSAT"),
        )
