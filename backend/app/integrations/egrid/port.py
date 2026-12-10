"""Puerto de timbrado real vía EGRID — patrón anti-corrupción (petición del usuario,
2026-12-05): en vez de solo preparar el archivo plano para que un humano lo suba a mano
al PAC, el sistema llama directo a las APIs de EGRID (documentación compartida por el
usuario: `APIS EGRID_Timbrado.pdf`, `API CANCELACIONES_V2.pdf`,
`Documentacion Factura.pdf`/`_json.pdf`).

**El sistema sigue sin timbrar** (CLAUDE.md §6): EGRID (el PAC) sigue siendo quien
firma el CFDI. Esto solo cambia CÓMO se le entrega la información (HTTP en vez de
archivo) y CÓMO se recibe la respuesta (consulta en vez de captura manual).

Mismo criterio que `app/integrations/timbrado/port.py`: el adaptador recibe datos YA
RESUELTOS (`DatosTimbrado`, reutilizado tal cual — ver ese módulo) para que la capa de
integración nunca consulte la base.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.integrations.timbrado.port import DatosTimbrado


@dataclass(frozen=True)
class ResultadoEnvioCfdi:
    """Respuesta de `sending` (`SendFileDB`). La documentación no muestra un cuerpo de
    éxito: se asume que cualquier 2xx es aceptado y cualquier error HTTP/red/4xx-5xx es
    `ok=False` con el detalle en `motivo`."""

    ok: bool
    motivo: str | None = None


@dataclass(frozen=True)
class ResultadoConsultaCfdi:
    """Respuesta de `searching` (`GetInfoCFDI`): `{uuid, rfcReceptor, estatus,
    msgError}`, documentado tal cual."""

    ok: bool
    motivo: str | None = None
    uuid: str | None = None
    rfc_receptor: str | None = None
    estatus: str | None = None
    msg_error: str | None = None


@dataclass(frozen=True)
class DatosCancelacionCfdi:
    """Body compartido de `CancelarCFDI`/`ObtenerEstatus` (`API CANCELACIONES_V2.pdf`):
    `RFC_Emisor, RFC_Receptor, Total_CFDI, UUID, UUID_NEW, TIPO_DE_CANCELACION`."""

    rfc_emisor: str
    rfc_receptor: str
    total_cfdi: str
    uuid: str
    tipo_de_cancelacion: str
    uuid_new: str | None = None


@dataclass(frozen=True)
class ResultadoCancelacionCfdi:
    """Respuesta de `CancelarCFDI`: `{clave, descripcion, uuid}`. `ok` se deriva de
    `clave` (ver `CLAVES_CANCELACION_ACEPTADAS` en `mapper.py`): 201/202/211/213/214 =
    aceptado en alguna forma; el resto es un error real que se reporta tal cual."""

    ok: bool
    clave: str
    descripcion: str | None = None
    uuid: str | None = None


@dataclass(frozen=True)
class ResultadoObtenerDocumento:
    """Respuesta de `ApiGetDataVM/api/GetInfo` (petición del usuario, 2026-12-09),
    acotada a los 2 campos que de verdad usamos: `xmlBase64`/`pdfBase64` ya
    decodificados a bytes (`None` si no se pidieron o si EGRID no los trajo).

    **Provisional** (confirmar con EGRID antes de dar esto por definitivo): el
    endpoint está documentado para consultar por RANGO DE FECHAS
    (`FechaDe`/`FechaHasta`) y describe "XML de Proveedores" — pinta para el módulo
    de Facturas de proveedor, no para recuperar el CFDI que NOSOTROS mandamos a
    timbrar. Mientras se confirma, se usa igual pero mandando `uuid` en vez del
    rango — ver `adapter_real.obtener_documento()`."""

    ok: bool
    motivo: str | None = None
    xml_bytes: bytes | None = None
    pdf_bytes: bytes | None = None


@dataclass(frozen=True)
class ResultadoConsultaEstatusCancelacion:
    """Respuesta de `ObtenerEstatus`: `{codigoEstatusSAT, esCancelableSAT, estadoSAT,
    estatusCancelacionSAT, validacionEfosSAT}`. `estado_sat` ∈ {Vigente, Cancelado};
    `estatus_cancelacion_sat` (solo si Vigente) ∈ {No Cancelable, Cancelable sin
    aceptación, Cancelable con aceptación, En proceso, Solicitud Rechazada}."""

    ok: bool
    motivo: str | None = None
    estado_sat: str | None = None
    estatus_cancelacion_sat: str | None = None
    es_cancelable_sat: str | None = None


class TimbradoEgridPort(Protocol):
    """Integración con las APIs de EGRID — el dominio depende SOLO de esta interfaz."""

    def enviar(self, datos: DatosTimbrado) -> ResultadoEnvioCfdi:
        """Manda a timbrar (`sending`/`SendFileDB`)."""
        ...

    def consultar(self, numero_factura: str, rfc_emisor: str) -> ResultadoConsultaCfdi:
        """Consulta el estatus de timbrado (`searching`/`GetInfoCFDI`), por
        `folioInterno` (nuestro `numero_factura`) + `rfcEmisor`."""
        ...

    def obtener_documento(
        self, uuid: str, *, obtener_pdf: bool, obtener_xml: bool
    ) -> ResultadoObtenerDocumento:
        """Descarga el XML/PDF ya timbrados (`ApiGetDataVM/api/GetInfo`, provisional
        — ver `ResultadoObtenerDocumento`)."""
        ...

    def cancelar(self, datos: DatosCancelacionCfdi) -> ResultadoCancelacionCfdi:
        """Manda a cancelar el timbrado (`CancelarCFDI`)."""
        ...

    def consultar_estatus_cancelacion(
        self, datos: DatosCancelacionCfdi
    ) -> ResultadoConsultaEstatusCancelacion:
        """Consulta el estatus de la cancelación (`ObtenerEstatus`)."""
        ...
