"""Integración con el timbrador externo (PAC).

Un solo punto de selección del adaptador, igual que `get_almacenamiento()` en la
integración de almacenamiento.

Desde que llegó el layout real (`docs/referencias/ejemplo_archivo_plano_*.txt`) existe un
único adaptador de FACTURA: `TimbradoExportPacV40`. El placeholder que se usó mientras el
formato estaba `[[POR LLENAR]]` se ELIMINÓ en vez de conservarse — mantener un generador
falso junto al real solo invita a exportar el equivocado.

El Complemento de Pago (CFDI "Pago", ADR-301) es la excepción: `TimbradoExportPagoEjemplo`
SÍ es un generador de EJEMPLO/PRUEBA a propósito — todavía no existe un ejemplo real del
PAC para ese layout (ver su propio docstring). Se mantiene separado del de factura para
que quede claro cuál es el real y cuál el provisional.
"""

from __future__ import annotations

from app.core.config import settings
from app.integrations.timbrado.adapter_ejemplo_rep import (
    ErrorCodificacionTimbradoPago,
    TimbradoExportPagoEjemplo,
)
from app.integrations.timbrado.adapter_pac_v40 import (
    ErrorCodificacionTimbrado,
    TimbradoExportPacV40,
)
from app.integrations.timbrado.lector_cfdi_pago import (
    DoctoRelacionadoLeido,
    ResultadoLecturaCfdiPago,
    parsear_cfdi_pago,
)
from app.integrations.timbrado.lector_respuesta import (
    ResultadoLecturaTimbre,
    parsear_timbre_fiscal,
)
from app.integrations.timbrado.port import (
    DatosPagoTimbrado,
    DatosTimbrado,
    DocumentoRelacionadoTimbrado,
    DomicilioFiscal,
    RenglonDetalle,
    TimbradoExportPagoPort,
    TimbradoExportPort,
)

__all__ = [
    "DatosPagoTimbrado",
    "DatosTimbrado",
    "DoctoRelacionadoLeido",
    "DocumentoRelacionadoTimbrado",
    "DomicilioFiscal",
    "ErrorCodificacionTimbrado",
    "ErrorCodificacionTimbradoPago",
    "RenglonDetalle",
    "ResultadoLecturaCfdiPago",
    "ResultadoLecturaTimbre",
    "TimbradoExportPacV40",
    "TimbradoExportPagoEjemplo",
    "TimbradoExportPagoPort",
    "TimbradoExportPort",
    "get_timbrado_export",
    "get_timbrado_export_pago",
    "parsear_cfdi_pago",
    "parsear_timbre_fiscal",
]


def get_timbrado_export() -> TimbradoExportPort:
    """Devuelve el adaptador de exportación de FACTURA configurado.

    Sin `if` por ahora: hay un único formato. La codificación sí es configurable
    (`TIMBRADO_ENCODING`) porque es el punto abierto del layout — ver el docstring del
    adaptador.
    """
    return TimbradoExportPacV40(encoding=settings.timbrado_encoding)


def get_timbrado_export_pago() -> TimbradoExportPagoPort:
    """Devuelve el adaptador de exportación del Complemento de Pago configurado.

    HOY es siempre `TimbradoExportPagoEjemplo` (ADR-301): no hay todavía un layout real
    del PAC para este documento — ver su docstring. En cuanto llegue un ejemplo real,
    este `return` cambia al adaptador real, mismo punto único de selección.
    """
    return TimbradoExportPagoEjemplo(encoding=settings.timbrado_encoding)
