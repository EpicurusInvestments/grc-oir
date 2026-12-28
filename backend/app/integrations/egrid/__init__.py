"""Integración con EGRID — timbrado real vía HTTP (petición del usuario, 2026-12-05).

Un solo punto de selección del adaptador, mismo criterio que
`app.integrations.timbrado.get_timbrado_export()`: `EGRID_MODO=mock` (default, sin
token real todavía) o `real`.
"""

from __future__ import annotations

from app.core.config import settings
from app.integrations.egrid.adapter_mock import TimbradoExportEgridMock
from app.integrations.egrid.adapter_real import TimbradoExportEgrid
from app.integrations.egrid.mapper import a_json_egrid
from app.integrations.egrid.port import (
    DatosCancelacionCfdi,
    ResultadoCancelacionCfdi,
    ResultadoConsultaCfdi,
    ResultadoConsultaEstatusCancelacion,
    ResultadoEnvioCfdi,
    TimbradoEgridPort,
)

__all__ = [
    "DatosCancelacionCfdi",
    "ResultadoCancelacionCfdi",
    "ResultadoConsultaCfdi",
    "ResultadoConsultaEstatusCancelacion",
    "ResultadoEnvioCfdi",
    "TimbradoEgridPort",
    "TimbradoExportEgrid",
    "TimbradoExportEgridMock",
    "a_json_egrid",
    "get_timbrado_egrid",
]


def get_timbrado_egrid() -> TimbradoEgridPort:
    """Devuelve el adaptador de EGRID configurado. `mock` por default: todavía no hay
    token real (decisión confirmada con el usuario, 2026-12-05)."""
    if settings.egrid_modo == "real":
        return TimbradoExportEgrid(
            token=settings.egrid_token,
            base_url_facturacion=settings.egrid_base_url_facturacion,
            base_url_cancelacion=settings.egrid_base_url_cancelacion,
            timeout_seconds=settings.egrid_timeout_seconds,
        )
    return TimbradoExportEgridMock()
