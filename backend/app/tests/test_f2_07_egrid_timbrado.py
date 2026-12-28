"""Pruebas de la integración con EGRID (timbrado real, petición del usuario,
2026-12-05): el `mapper` que traduce `DatosTimbrado` al JSON documentado por EGRID, y el
adaptador MOCK que corre por default en desarrollo mientras no hay token real.

No hay pruebas CONTRA LA RED real (no hay token todavía): el comportamiento de EGRID en
sí (qué regresa `searching`/`sending`/etc.) se prueba por inspección de código + revisión
manual una vez que llegue el token, igual que cualquier adaptador real de un servicio
externo sin sandbox accesible desde CI.

Lo que SÍ se prueba aquí de `adapter_real.py` (petición del usuario, 2026-12-16: que una
caída de EGRID nunca tumbe la aplicación ni se escape como error genérico) es nuestro
PROPIO manejo de errores de transporte/formato — con `monkeypatch` sobre
`httpx.Client.post`, sin tocar la red real: una excepción de transporte más allá de
timeout/sin-conexión (p.ej. `httpx.ProtocolError`, típica de un proxy/balanceador
devolviendo HTTP mal formado cuando el servicio real está caído detrás) y una respuesta
2xx con cuerpo no-JSON deben regresar `ok=False` con un motivo claro, nunca propagar.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.integrations.egrid import get_timbrado_egrid
from app.integrations.egrid.adapter_mock import TimbradoExportEgridMock, _uuid_determinista
from app.integrations.egrid.adapter_real import TimbradoExportEgrid
from app.integrations.egrid.mapper import a_json_egrid
from app.integrations.egrid.port import DatosCancelacionCfdi
from app.integrations.timbrado.port import DatosTimbrado, DomicilioFiscal, RenglonDetalle


def _datos_completos(**extra: object) -> DatosTimbrado:
    base: dict[str, object] = {
        "numero_factura": "A-2001",
        "fecha_emision": datetime(2026, 12, 5, 10, 0, 0),
        "fecha_factura": date(2026, 12, 5),
        "periodo_inicio": date(2026, 11, 1),
        "periodo_fin": date(2026, 11, 30),
        "descripcion": "Servicios de transmisión publicitaria",
        "subtotal": Decimal("1000.00"),
        "iva": Decimal("160.00"),
        "total": Decimal("1160.00"),
        "tasa_iva": Decimal("0.16"),
        "moneda": "MXN",
        "renglones": (
            RenglonDetalle(
                concepto="Spots XEW", cantidad=10, precio_unitario=Decimal("100.00"),
                importe=Decimal("1000.00"),
            ),
        ),
        "emisor_nombre": "RADIO PUBLICIDAD XHMEXICO",
        "emisor_rfc": "RPX200812C8A",
        "emisor_domicilio": DomicilioFiscal(
            calle="AV. CONSTITUYENTES", numero_exterior="1154", colonia="LOMAS",
            municipio="MIGUEL HIDALGO", estado="CDMX", codigo_postal="11000",
        ),
        "receptor_nombre": "TULOTERO MEXICO",
        "receptor_rfc": "TME16062728A",
        "receptor_domicilio": DomicilioFiscal(
            calle="IGNACIO RAMIREZ", numero_exterior="20", colonia="SAN RAFAEL",
            municipio="CUAUHTEMOC", estado="CDMX", codigo_postal="06470",
        ),
        "metodo_pago_clave": "PUE",
        "forma_pago_clave": "03",
        "serie": "A",
        "regimen_fiscal_emisor": "601",
        "regimen_fiscal_receptor": "601",
        "uso_cfdi": "G03",
        "clave_prod_serv": "81161700",
        "clave_unidad": "E48",
        "codigo_postal_expedicion": "11000",
        "tipo_comprobante": "I",
    }
    base.update(extra)
    return DatosTimbrado(**base)  # type: ignore[arg-type]


# ── mapper ────────────────────────────────────────────────────────────────────────
def test_mapper_arma_el_json_con_los_bloques_esperados() -> None:
    cuerpo: dict[str, Any] = a_json_egrid(_datos_completos())

    assert cuerpo["Comprobante"]["Folio"] == "A-2001"
    assert cuerpo["Comprobante"]["TipoDeComprobante"] == "I"
    assert cuerpo["Comprobante"]["SubTotal"] == "1000.00"
    assert cuerpo["Comprobante"]["Total"] == "1160.00"
    assert cuerpo["Emisor"]["Rfc"] == "RPX200812C8A"
    assert cuerpo["Receptor"]["Rfc"] == "TME16062728A"
    assert cuerpo["Receptor"]["DomicilioFiscalReceptor"] == "06470"
    assert cuerpo["DomicilioFiscalEmisor"]["CP"] == "11000"
    assert cuerpo["DomicilioFiscalReceptor"]["CP"] == "06470"
    assert len(cuerpo["Detalle"]) == 1
    assert cuerpo["Detalle"][0]["Importe"] == "1000.00"
    assert cuerpo["Detalle"][0]["TrasladoC"][0]["Importe"] == "160.00"
    assert cuerpo["Impuestos"]["TotalImpuestosTrasladados"] == "160.00"


def test_mapper_omite_domicilio_incompleto_en_vez_de_mandarlo_con_huecos() -> None:
    datos = _datos_completos(
        emisor_domicilio=DomicilioFiscal(calle="SOLO CALLE"),  # falta CP/colonia/etc.
    )
    cuerpo: dict[str, Any] = a_json_egrid(datos)
    assert "DomicilioFiscalEmisor" not in cuerpo


def test_mapper_nota_de_credito_usa_el_tipo_relacion_real() -> None:
    datos = _datos_completos(
        tipo_comprobante="E",
        tipo_relacion_sat="01",
        folios_fiscales_relacionados=("11111111-2222-3333-4444-555555555555",),
    )
    cuerpo: dict[str, Any] = a_json_egrid(datos)
    assert cuerpo["CfdiRelacionados"] == [
        {"TipoRelacion": "01", "UUID": "11111111-2222-3333-4444-555555555555"}
    ]


def test_mapper_factura_normal_usa_tiporelacion_04_fijo() -> None:
    datos = _datos_completos(
        folios_fiscales_relacionados=("11111111-2222-3333-4444-555555555555",),
    )
    cuerpo: dict[str, Any] = a_json_egrid(datos)
    assert cuerpo["CfdiRelacionados"][0]["TipoRelacion"] == "04"


# ── adaptador mock ───────────────────────────────────────────────────────────────
def test_mock_enviar_siempre_acepta() -> None:
    resultado = TimbradoExportEgridMock().enviar(_datos_completos())
    assert resultado.ok is True


def test_mock_consultar_regresa_el_mismo_uuid_para_la_misma_factura() -> None:
    mock = TimbradoExportEgridMock()
    primero = mock.consultar("A-2001", "RPX200812C8A")
    segundo = mock.consultar("A-2001", "RPX200812C8A")
    assert primero.uuid == segundo.uuid
    assert primero.estatus == "OK"
    assert primero.uuid == _uuid_determinista("RPX200812C8A:A-2001")


def test_mock_consultar_regresa_uuid_distinto_para_otra_factura() -> None:
    mock = TimbradoExportEgridMock()
    a = mock.consultar("A-2001", "RPX200812C8A")
    b = mock.consultar("A-2002", "RPX200812C8A")
    assert a.uuid != b.uuid


def test_mock_obtener_documento_regresa_xml_y_pdf_segun_lo_pedido() -> None:
    mock = TimbradoExportEgridMock()
    ambos = mock.obtener_documento("cualquier-uuid", obtener_pdf=True, obtener_xml=True)
    assert ambos.ok is True
    assert ambos.xml_bytes is not None
    assert ambos.pdf_bytes is not None

    solo_xml = mock.obtener_documento("cualquier-uuid", obtener_pdf=False, obtener_xml=True)
    assert solo_xml.xml_bytes is not None
    assert solo_xml.pdf_bytes is None


def test_mock_cancelar_primera_vez_queda_en_proceso_segunda_ya_cancelado() -> None:
    mock = TimbradoExportEgridMock()
    datos = DatosCancelacionCfdi(
        rfc_emisor="RPX200812C8A", rfc_receptor="TME16062728A", total_cfdi="1160.00",
        uuid="99999999-8888-7777-6666-555555555555", tipo_de_cancelacion="02",
    )
    primera = mock.cancelar(datos)
    assert primera.clave == "211"
    assert primera.ok is True

    segunda = mock.cancelar(datos)
    assert segunda.clave == "202"
    assert segunda.ok is True


def test_mock_consultar_estatus_cancelacion_pasa_de_en_proceso_a_cancelado() -> None:
    mock = TimbradoExportEgridMock()
    datos = DatosCancelacionCfdi(
        rfc_emisor="RPX200812C8A", rfc_receptor="TME16062728A", total_cfdi="1160.00",
        uuid="11111111-1111-1111-1111-111111111111", tipo_de_cancelacion="02",
    )
    primera = mock.consultar_estatus_cancelacion(datos)
    assert primera.estado_sat == "Vigente"
    assert primera.estatus_cancelacion_sat == "En proceso"

    segunda = mock.consultar_estatus_cancelacion(datos)
    assert segunda.estado_sat == "Cancelado"


# ── punto único de selección ─────────────────────────────────────────────────────
def test_get_timbrado_egrid_regresa_mock_por_default(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "egrid_modo", "mock")
    assert isinstance(get_timbrado_egrid(), TimbradoExportEgridMock)


# ── `adapter_real.py`: EGRID caído (petición del usuario, 2026-12-16) ────────────────
# Nunca contra la red real — ver docstring del módulo. `monkeypatch` sobre
# `httpx.Client.post` simula la caída sin abrir ningún socket.
def _adaptador_real() -> TimbradoExportEgrid:
    return TimbradoExportEgrid(
        token="token-de-prueba",
        base_url_facturacion="https://egrid-caido.invalid",
        base_url_cancelacion="https://egrid-caido.invalid",
        timeout_seconds=1.0,
    )


def _datos_cancelacion() -> DatosCancelacionCfdi:
    return DatosCancelacionCfdi(
        rfc_emisor="RPX200812C8A", rfc_receptor="TME16062728A", total_cfdi="1160.00",
        uuid="11111111-1111-1111-1111-111111111111", tipo_de_cancelacion="02",
    )


def test_enviar_atrapa_protocol_error_no_solo_timeout_o_conexion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`httpx.ProtocolError` (HTTP mal formado — típico de un proxy/balanceador cuando
    el servicio real está caído detrás) NO es `TimeoutException` ni `NetworkError`; con
    el `except` viejo se habría escapado sin control."""
    def _post_que_truena(self: httpx.Client, *args: object, **kwargs: object) -> httpx.Response:
        raise httpx.ProtocolError("respuesta HTTP mal formada")

    monkeypatch.setattr(httpx.Client, "post", _post_que_truena)
    monkeypatch.setattr("app.integrations.egrid.adapter_real.time.sleep", lambda _s: None)
    resultado = _adaptador_real().enviar(_datos_completos())
    assert resultado.ok is False
    # Mensaje genérico y único para toda caída/no-respuesta (petición del usuario,
    # 2026-12-20): sin excepción, sin mencionar el flujo manual como "alternativa".
    assert resultado.motivo == "El servicio no está disponible en este momento"


def test_consultar_con_respuesta_200_no_json_no_truena(monkeypatch: pytest.MonkeyPatch) -> None:
    """Un balanceador caído a veces regresa 200 con una página de error en vez del
    JSON esperado — no debe propagar `JSONDecodeError`."""
    def _post_200_html(self: httpx.Client, *args: object, **kwargs: object) -> httpx.Response:
        return httpx.Response(200, content=b"<html>Service Unavailable</html>")

    monkeypatch.setattr(httpx.Client, "post", _post_200_html)
    resultado = _adaptador_real().consultar("FSOIR-1", "RPX200812C8A")
    assert resultado.ok is False
    assert "formato inesperado" in (resultado.motivo or "")


def test_cancelar_con_respuesta_200_no_json_no_truena(monkeypatch: pytest.MonkeyPatch) -> None:
    def _post_200_texto_plano(
        self: httpx.Client, *args: object, **kwargs: object
    ) -> httpx.Response:
        return httpx.Response(200, content=b"Gateway Timeout")

    monkeypatch.setattr(httpx.Client, "post", _post_200_texto_plano)
    resultado = _adaptador_real().cancelar(_datos_cancelacion())
    assert resultado.ok is False
    assert "formato inesperado" in (resultado.descripcion or "")


def test_consultar_estatus_cancelacion_atrapa_proxy_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def _post_que_truena(self: httpx.Client, *args: object, **kwargs: object) -> httpx.Response:
        raise httpx.ProxyError("el proxy delante de EGRID no responde")

    monkeypatch.setattr(httpx.Client, "post", _post_que_truena)
    monkeypatch.setattr("app.integrations.egrid.adapter_real.time.sleep", lambda _s: None)
    resultado = _adaptador_real().consultar_estatus_cancelacion(_datos_cancelacion())
    assert resultado.ok is False
    assert resultado.motivo == "El servicio no está disponible en este momento"


def test_obtener_documento_con_respuesta_200_no_json_no_truena(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _post_200_vacio(self: httpx.Client, *args: object, **kwargs: object) -> httpx.Response:
        return httpx.Response(200, content=b"")

    monkeypatch.setattr(httpx.Client, "post", _post_200_vacio)
    resultado = _adaptador_real().obtener_documento(
        "11111111-1111-1111-1111-111111111111", obtener_pdf=True, obtener_xml=True
    )
    assert resultado.ok is False
    assert "formato inesperado" in (resultado.motivo or "")
