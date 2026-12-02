"""Pruebas F3 · Validación del XML del Complemento de Pago (ADR-301, petición del
usuario 2026-12-02): comparar el CFDI de tipo "Pago" que regresa el PAC contra lo que
el sistema ya tiene capturado del pago/factura — RFC/nombre/CP/régimen fiscal/Uso CFDI
del receptor, forma/fecha/moneda/monto del pago, y cada documento relacionado
(folio fiscal/parcialidad/saldos/objeto de impuesto).

Es una validación SOLO informativa: nunca lanza 409 ni bloquea nada (el PAC ya
timbró) — siempre responde 200 con una lista de discrepancias (vacía = todo coincide).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base, get_db
from app.core.errors import register_error_handlers
from app.modules.catalogos.afiliado import Afiliado
from app.modules.catalogos.anunciante import Anunciante
from app.modules.catalogos.categoria import Categoria  # noqa: F401 — registra la tabla
from app.modules.catalogos.constantes_sistema import ConstanteSistema  # noqa: F401
from app.modules.catalogos.contrato import Contrato  # noqa: F401
from app.modules.catalogos.cuenta_contable import CuentaContable
from app.modules.catalogos.empresa_facturadora import EmpresaFacturadora
from app.modules.catalogos.estacion import Estacion
from app.modules.catalogos.plaza import Plaza
from app.modules.catalogos.vendedor import Vendedor
from app.modules.cobranza.requisicion import Requisicion  # noqa: F401 — registra la tabla
from app.modules.cobranza.router import router as cobranza_router
from app.modules.facturacion.factura_afiliado import EstatusFacturaProveedor  # noqa: F401
from app.modules.facturacion.factura_agencia import (  # noqa: F401
    FacturaAgencia,
    FacturaAgenciaOrden,
)
from app.modules.facturacion.router import router as facturacion_router
from app.modules.ordenes.orden_cliente import OrdenCliente
from app.modules.ordenes.orden_estacion import OrdenEstacion  # noqa: F401 — registra la tabla
from app.modules.usuarios.models import Usuario

ADMIN_ID = uuid.uuid4()
CENTAVOS = Decimal("0.01")
FOLIO_FISCAL_FACTURA = "A1B2C3D4-E5F6-7890-ABCD-EF1234567890"


@pytest.fixture
def db() -> Iterator[Session]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)


@pytest.fixture
def cat(db: Session) -> dict[str, uuid.UUID]:
    db.add(
        Usuario(
            usuario_id=ADMIN_ID, nombre_usuario="tester", email="admin@grcoir.com", area="admin"
        )
    )
    plaza_id, afiliado_id, estacion_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    db.add(Plaza(plaza_id=plaza_id, nombre_plaza="CDMX"))
    db.add(
        Afiliado(
            afiliado_id=afiliado_id,
            nombre_afiliado="Afiliado Uno",
            razon_social_afiliado="Afiliado Uno SA de CV",
            rfc_afiliado="AUN900101AB1",
        )
    )
    db.add(
        Estacion(
            estacion_id=estacion_id,
            afiliado_id=afiliado_id,
            plaza_id=plaza_id,
            nombre_estacion="XHTEST-FM",
            tipo_senal="fm",
        )
    )
    empresa_id, vendedor_id, anunciante_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    db.add(
        EmpresaFacturadora(
            empresa_facturadora_id=empresa_id, nombre_empresa="OIR Test", rfc_empresa="OTE900101AB1"
        )
    )
    db.add(Vendedor(vendedor_id=vendedor_id, nombre_vendedor="Vendedor Uno"))
    db.add(
        Anunciante(
            anunciante_id=anunciante_id,
            nombre_comercial="Anunciante Uno",
            nombre_fiscal="Anunciante Uno SA de CV",
            rfc_anunciante="ANU900101AB1",
            dias_credito_default=30,
        )
    )
    cuenta_id = uuid.uuid4()
    db.add(
        CuentaContable(
            cuenta_contable_id=cuenta_id,
            codigo_cuenta="4100-001",
            nombre_cuenta="Ingresos",
            tipo_cuenta="ingreso",
        )
    )
    db.flush()
    db.commit()
    return {
        "plaza_id": plaza_id,
        "afiliado_id": afiliado_id,
        "estacion_id": estacion_id,
        "empresa_id": empresa_id,
        "vendedor_id": vendedor_id,
        "anunciante_id": anunciante_id,
        "cuenta_id": cuenta_id,
    }


@pytest.fixture
def client(db: Session) -> TestClient:
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(facturacion_router, prefix="/api/v1")
    app.include_router(cobranza_router, prefix="/api/v1")

    def override_get_db() -> Iterator[Session]:
        yield db

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def _hdr(area: str) -> dict[str, str]:
    return {"X-Dev-User": "tester", "X-Dev-Area": area}


def _orden(db: Session, cat: dict[str, uuid.UUID], folio: str) -> uuid.UUID:
    orden_id = uuid.uuid4()
    subtotal = Decimal("1000.00")
    iva = (subtotal * Decimal("0.16")).quantize(CENTAVOS)
    db.add(
        OrdenCliente(
            orden_id=orden_id,
            folio_orden=folio,
            numero_orden_cliente="NUM-" + folio,
            fecha_venta=date(2026, 1, 10),
            anio_venta=2026,
            mes_venta=1,
            empresa_facturadora_id=cat["empresa_id"],
            vendedor_principal_id=cat["vendedor_id"],
            anunciante_id=cat["anunciante_id"],
            agencia_id=None,
            facturacion_directa_cliente=True,
            fecha_inicio_campania=date(2026, 2, 1),
            fecha_fin_campania=date(2026, 2, 28),
            total_dias_campania=28,
            duracion_spot="30s",
            precio_unitario=Decimal("100.00"),
            total_spots=10,
            subtotal=subtotal,
            iva=iva,
            total=(subtotal + iva).quantize(CENTAVOS),
            estatus_orden="orden_cerrada",
            created_by=ADMIN_ID,
        )
    )
    db.flush()
    return orden_id


def _crear_y_timbrar_factura_ppd(client: TestClient, db: Session, cat: dict[str, uuid.UUID]) -> str:
    """Anunciante directo (sin agencia): receptor = Anunciante Uno / ANU900101AB1,
    igual que lo que se compara en las pruebas de este archivo."""
    orden_id = _orden(db, cat, "OC-REP-0001")
    db.commit()
    r = client.post(
        "/api/v1/facturacion/clientes",
        json={
            "ordenes_ids": [str(orden_id)],
            "numero_factura": "FMEX-1006",
            "descripcion_factura": "Servicios de transmisión",
            "fecha_factura": "2026-03-01",
            "cuenta_contable_id": str(cat["cuenta_id"]),
            "metodo_pago_clave": "PPD",
            "forma_pago_clave": "99",
            "clave_prod_serv": "82101601",
            "clave_unidad": "E48",
            "moneda_sat": "MXN",
            "tipo_comprobante": "I",
        },
        headers=_hdr("facturacion"),
    )
    assert r.status_code == 201, r.text
    factura_id = r.json()["factura_id"]
    client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/enviar-a-timbrado", headers=_hdr("facturacion")
    )
    r2 = client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/timbrar",
        json={"folio_fiscal_sat": FOLIO_FISCAL_FACTURA, "fecha_timbrado": "2026-03-02"},
        headers=_hdr("facturacion"),
    )
    assert r2.status_code == 200, r2.text
    return factura_id


def _cobranza_id(client: TestClient, factura_id: str) -> str:
    r = client.get(
        "/api/v1/cobranza/facturas", params={"factura_id": factura_id}, headers=_hdr("cxc")
    )
    return r.json()["items"][0]["cobranza_id"]


def _pagar_y_preparar_complemento(
    client: TestClient, cobranza_id: str, cat: dict[str, uuid.UUID]
) -> str:
    r = client.post(
        f"/api/v1/cobranza/facturas/{cobranza_id}/pagos",
        json={
            "fecha_pago_cliente": "2026-03-05",
            "monto_aplicado": "1160.00",
            "metodo_pago_clave": "PPD",
            "forma_pago_clave": "03",
            "cuenta_contable_id": str(cat["cuenta_id"]),
        },
        headers=_hdr("cxc"),
    )
    assert r.status_code == 201, r.text
    pago_id = r.json()["pago_cliente_id"]
    client.post(f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago", headers=_hdr("cxc"))
    return pago_id


def _xml_pago(
    *,
    rfc: str = "ANU900101AB1",
    nombre: str = "Anunciante Uno SA de CV",
    uso_cfdi: str = "CP01",
    forma_de_pago: str = "03",
    moneda: str = "MXN",
    monto: str = "1160.00",
    incluir_docto: bool = True,
    imp_pagado: str = "1160.00",
    folio_fiscal_docto: str = FOLIO_FISCAL_FACTURA,
    objeto_imp_dr: str = "02",
    tipo_comprobante: str = "P",
    incluir_forma_de_pago: bool = True,
) -> bytes:
    docto = (
        f'<pago20:DoctoRelacionado IdDocumento="{folio_fiscal_docto}" Serie="" '
        f'Folio="FMEX-1006" MonedaDR="MXN" NumParcialidad="1" ImpSaldoAnt="1160.00" '
        f'ImpPagado="{imp_pagado}" ImpSaldoInsoluto="0.00" ObjetoImpDR="{objeto_imp_dr}" />'
        if incluir_docto
        else ""
    )
    forma_de_pago_attr = f'FormaDePagoP="{forma_de_pago}"' if incluir_forma_de_pago else ""
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4"
    xmlns:pago20="http://www.sat.gob.mx/Pagos20"
    TipoDeComprobante="{tipo_comprobante}" Fecha="2026-03-05T12:00:00">
  <cfdi:Receptor Rfc="{rfc}" Nombre="{nombre}" DomicilioFiscalReceptor="01000"
      RegimenFiscalReceptor="601" UsoCFDI="{uso_cfdi}" />
  <cfdi:Complemento>
    <pago20:Pagos>
      <pago20:Pago FechaPago="2026-03-05T12:00:00" {forma_de_pago_attr}
          MonedaP="{moneda}" Monto="{monto}">
        {docto}
      </pago20:Pago>
    </pago20:Pagos>
  </cfdi:Complemento>
</cfdi:Comprobante>"""
    return xml.encode("utf-8")


def _validar(client: TestClient, pago_id: str, contenido: bytes) -> list[str]:
    r = client.post(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/validar-xml",
        files={"archivo": ("cfdi_pago.xml", contenido, "application/xml")},
        headers=_hdr("cxc"),
    )
    assert r.status_code == 200, r.text
    return r.json()["discrepancias"]


def test_xml_que_coincide_exacto_no_tiene_discrepancias(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura_ppd(client, db, cat)
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar_y_preparar_complemento(client, cobranza_id, cat)

    discrepancias = _validar(client, pago_id, _xml_pago())
    assert discrepancias == []


def test_rfc_receptor_distinto_se_reporta(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura_ppd(client, db, cat)
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar_y_preparar_complemento(client, cobranza_id, cat)

    discrepancias = _validar(client, pago_id, _xml_pago(rfc="XXX000000X11"))
    assert any("RFC del receptor" in d for d in discrepancias), discrepancias


def test_uso_cfdi_distinto_de_cp01_se_reporta(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura_ppd(client, db, cat)
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar_y_preparar_complemento(client, cobranza_id, cat)

    discrepancias = _validar(client, pago_id, _xml_pago(uso_cfdi="G03"))
    assert any("CP01" in d for d in discrepancias), discrepancias


def test_forma_de_pago_99_se_reporta_siempre(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura_ppd(client, db, cat)
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar_y_preparar_complemento(client, cobranza_id, cat)

    discrepancias = _validar(client, pago_id, _xml_pago(forma_de_pago="99"))
    assert any("nunca debe quedar en 99" in d for d in discrepancias), discrepancias


def test_campo_ausente_en_el_xml_se_reporta_claro_sin_mostrar_none(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    """Petición del usuario (2026-12-02): si un campo no viene en el XML, el mensaje
    debe avisarlo claramente — nunca mostrar el texto literal "None" de Python."""
    factura_id = _crear_y_timbrar_factura_ppd(client, db, cat)
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar_y_preparar_complemento(client, cobranza_id, cat)

    discrepancias = _validar(client, pago_id, _xml_pago(incluir_forma_de_pago=False))
    assert any("Falta la Forma de Pago" in d for d in discrepancias), discrepancias
    assert not any("None" in d for d in discrepancias), discrepancias


def test_monto_distinto_se_reporta(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura_ppd(client, db, cat)
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar_y_preparar_complemento(client, cobranza_id, cat)

    discrepancias = _validar(client, pago_id, _xml_pago(monto="999.00"))
    assert any("Monto total pagado" in d for d in discrepancias), discrepancias


def test_imp_pagado_de_un_documento_distinto_se_reporta_con_su_folio(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura_ppd(client, db, cat)
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar_y_preparar_complemento(client, cobranza_id, cat)

    discrepancias = _validar(client, pago_id, _xml_pago(imp_pagado="500.00"))
    assert any("FMEX-1006" in d and "importe pagado" in d for d in discrepancias), discrepancias


def test_falta_el_documento_relacionado_se_reporta(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura_ppd(client, db, cat)
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar_y_preparar_complemento(client, cobranza_id, cat)

    discrepancias = _validar(client, pago_id, _xml_pago(incluir_docto=False))
    assert any("Falta el documento relacionado" in d for d in discrepancias), discrepancias


def test_xml_malformado_regresa_un_solo_mensaje(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura_ppd(client, db, cat)
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar_y_preparar_complemento(client, cobranza_id, cat)

    discrepancias = _validar(client, pago_id, b"<algo>esto no es un CFDI</algo>")
    assert len(discrepancias) == 1
    assert "Comprobante" in discrepancias[0]


def test_pago_no_elegible_regresa_mensaje_informativo_sin_409(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    orden_id = _orden(db, cat, "OC-PUE-0001")
    db.commit()
    r = client.post(
        "/api/v1/facturacion/clientes",
        json={
            "ordenes_ids": [str(orden_id)],
            "numero_factura": "FMEX-2006",
            "descripcion_factura": "Servicios de transmisión",
            "fecha_factura": "2026-03-01",
            "cuenta_contable_id": str(cat["cuenta_id"]),
            "metodo_pago_clave": "PUE",
            "forma_pago_clave": "99",
            "clave_prod_serv": "82101601",
            "clave_unidad": "E48",
            "moneda_sat": "MXN",
            "tipo_comprobante": "I",
        },
        headers=_hdr("facturacion"),
    )
    assert r.status_code == 201, r.text
    factura_id = r.json()["factura_id"]
    client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/enviar-a-timbrado", headers=_hdr("facturacion")
    )
    client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/timbrar",
        json={"folio_fiscal_sat": FOLIO_FISCAL_FACTURA, "fecha_timbrado": "2026-03-02"},
        headers=_hdr("facturacion"),
    )
    cobranza_id = _cobranza_id(client, factura_id)
    r2 = client.post(
        f"/api/v1/cobranza/facturas/{cobranza_id}/pagos",
        json={
            "fecha_pago_cliente": "2026-03-05",
            "monto_aplicado": "1160.00",
            "metodo_pago_clave": "PUE",
            "forma_pago_clave": "03",
            "cuenta_contable_id": str(cat["cuenta_id"]),
        },
        headers=_hdr("cxc"),
    )
    assert r2.status_code == 201, r2.text
    pago_id = r2.json()["pago_cliente_id"]

    discrepancias = _validar(client, pago_id, _xml_pago())
    assert discrepancias == ["Este pago no cubre ninguna factura PPD; no hay nada que validar."]
