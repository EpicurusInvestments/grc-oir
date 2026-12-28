"""Adaptador MOCK de EGRID — el que corre por default en desarrollo (decisión
confirmada con el usuario, 2026-12-05: "no tengo token real todavía, constrúyelo listo
para cuando llegue"). Simula las 4 operaciones documentadas sin red, para poder probar
el flujo completo (timbrar → scheduler → cancelar → scheduler) de principio a fin.

El estado vive en un archivo JSON chico (`settings.egrid_mock_state_path`), NO solo en
memoria del proceso. Bug real (detectado al probar el CLI de jobs de verdad, no solo
bajo pytest): cada corrida del scheduler (`python -m app.jobs.run <nombre>`) es un
PROCESO NUEVO — con el estado solo en memoria, SIEMPRE se veía "primera vez" y la
cancelación nunca avanzaba de "en proceso" a "cancelado". Con el archivo, "la segunda
vez que se pregunta por este UUID" se cumple sin importar si es el mismo proceso o uno
nuevo — igual que se comportaría el EGRID real. Dentro de un mismo proceso (como la
suite de pruebas) el diccionario en memoria sigue siendo la fuente inmediata; el
archivo solo entra para ponerlo al día al principio de cada llamada y dejarlo al día al
final — dentro de un `pytest` normal nunca se nota, porque el fixture `_reset_egrid_mock`
(`conftest.py`) limpia ambos (memoria y archivo) entre pruebas.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.integrations.egrid.port import (
    DatosCancelacionCfdi,
    ResultadoCancelacionCfdi,
    ResultadoConsultaCfdi,
    ResultadoConsultaEstatusCancelacion,
    ResultadoEnvioCfdi,
    ResultadoObtenerDocumento,
)
from app.integrations.timbrado.port import DatosTimbrado

#: XML/PDF de juguete para el Modo A (sin red) — contenido fijo, no depende del UUID
#: pedido: lo único que importa aquí es que `obtener_documento()` regrese bytes no
#: vacíos para ejercitar el guardado en `AlmacenamientoPort` end to end.
_XML_SIMULADO = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b"<!-- XML de prueba del mock interno de EGRID (Modo A, sin valor fiscal). -->\n"
    b'<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4" Version="4.0"/>\n'
)
_PDF_SIMULADO = b"%PDF-1.4\n% PDF de prueba del mock interno de EGRID (Modo A).\n%%EOF"

#: UUIDs ya mandados a cancelar — la 2a solicitud sobre el mismo UUID simula "ya estaba
#: cancelado" (clave 202) en vez de "en proceso" (clave 211) otra vez.
_cancelaciones_solicitadas: set[str] = set()
#: Cuántas veces se consultó el estatus de cancelación de cada UUID — la 1a consulta
#: regresa "En proceso", de la 2a en adelante "Cancelado" (así se puede probar el ciclo
#: completo del scheduler sin esperar de verdad).
_consultas_estatus_cancelacion: dict[str, int] = {}


def _ruta_estado() -> Path:
    return Path(settings.egrid_mock_state_path)


def _cargar_estado() -> None:
    """Trae lo que haya en el archivo (si existe) a los diccionarios en memoria —
    nunca lanza: un archivo corrupto/ilegible se trata como "no hay nada guardado
    todavía", no como un error del mock."""
    ruta = _ruta_estado()
    try:
        contenido = ruta.read_text(encoding="utf-8")
        datos: dict[str, Any] = json.loads(contenido)
    except (OSError, json.JSONDecodeError):
        return
    _cancelaciones_solicitadas.update(datos.get("cancelaciones_solicitadas", []))
    _consultas_estatus_cancelacion.update(datos.get("consultas_estatus_cancelacion", {}))


def _guardar_estado() -> None:
    """Igual de tolerante que `_cargar_estado()`: si no se puede escribir (permisos,
    disco, lo que sea), el mock sigue funcionando con lo que tenga en memoria — solo
    deja de "recordar" entre procesos distintos."""
    ruta = _ruta_estado()
    try:
        ruta.write_text(
            json.dumps(
                {
                    "cancelaciones_solicitadas": sorted(_cancelaciones_solicitadas),
                    "consultas_estatus_cancelacion": _consultas_estatus_cancelacion,
                }
            ),
            encoding="utf-8",
        )
    except OSError:
        pass


def _resetear_estado() -> None:
    """Limpia memoria Y archivo — lo usa el fixture `_reset_egrid_mock` de las
    pruebas para que no se contaminen entre sí ni con una sesión manual olvidada."""
    _cancelaciones_solicitadas.clear()
    _consultas_estatus_cancelacion.clear()
    try:
        _ruta_estado().unlink(missing_ok=True)
    except OSError:
        pass


def _uuid_determinista(semilla: str) -> str:
    """UUID simulado pero ESTABLE: la misma `semilla` siempre regresa el mismo valor,
    con forma de UUID real (8-4-4-4-12 hex) para que el resto del sistema (regex de
    folio fiscal, etc.) lo acepte sin trato especial."""
    hexdigest = hashlib.sha256(semilla.encode("utf-8")).hexdigest()[:32]
    return (
        f"{hexdigest[0:8]}-{hexdigest[8:12]}-{hexdigest[12:16]}-"
        f"{hexdigest[16:20]}-{hexdigest[20:32]}"
    ).upper()


class TimbradoExportEgridMock:
    """Simula EGRID: `enviar()` siempre acepta; `consultar()` siempre regresa un folio
    fiscal ya "timbrado"; `cancelar()`/`consultar_estatus_cancelacion()` simulan el
    ciclo asíncrono real (en proceso → cancelado) para poder probar el scheduler."""

    def enviar(self, datos: DatosTimbrado) -> ResultadoEnvioCfdi:
        return ResultadoEnvioCfdi(ok=True)

    def consultar(self, numero_factura: str, rfc_emisor: str) -> ResultadoConsultaCfdi:
        uuid_simulado = _uuid_determinista(f"{rfc_emisor}:{numero_factura}")
        return ResultadoConsultaCfdi(
            ok=True,
            uuid=uuid_simulado,
            rfc_receptor=None,
            estatus="OK",
        )

    def obtener_documento(
        self, uuid: str, *, obtener_pdf: bool, obtener_xml: bool
    ) -> ResultadoObtenerDocumento:
        return ResultadoObtenerDocumento(
            ok=True,
            xml_bytes=_XML_SIMULADO if obtener_xml else None,
            pdf_bytes=_PDF_SIMULADO if obtener_pdf else None,
        )

    def cancelar(self, datos: DatosCancelacionCfdi) -> ResultadoCancelacionCfdi:
        _cargar_estado()
        if datos.uuid in _cancelaciones_solicitadas:
            resultado = ResultadoCancelacionCfdi(
                ok=True,
                clave="202",
                descripcion="Folio Fiscal Previamente Cancelado (mock)",
                uuid=datos.uuid,
            )
        else:
            _cancelaciones_solicitadas.add(datos.uuid)
            resultado = ResultadoCancelacionCfdi(
                ok=True,
                clave="211",
                descripcion="Comprobante enviado a cancelar exitosamente (mock)",
                uuid=datos.uuid,
            )
        _guardar_estado()
        return resultado

    def consultar_estatus_cancelacion(
        self, datos: DatosCancelacionCfdi
    ) -> ResultadoConsultaEstatusCancelacion:
        _cargar_estado()
        intentos = _consultas_estatus_cancelacion.get(datos.uuid, 0) + 1
        _consultas_estatus_cancelacion[datos.uuid] = intentos
        _guardar_estado()
        if intentos == 1:
            return ResultadoConsultaEstatusCancelacion(
                ok=True,
                estado_sat="Vigente",
                estatus_cancelacion_sat="En proceso",
                es_cancelable_sat="Cancelable sin aceptación",
            )
        return ResultadoConsultaEstatusCancelacion(
            ok=True,
            estado_sat="Cancelado",
            estatus_cancelacion_sat=None,
            es_cancelable_sat="No Cancelable",
        )
