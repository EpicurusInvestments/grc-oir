"""Pruebas F3 · Complemento de Pago (CFDI "P", ADR-301, petición del usuario).

El sistema NUNCA timbra (CLAUDE.md §6): este flujo solo prepara el "Complemento de
Pago" de un pago recibido que cubra factura(s) PPD, y recibe/captura el folio fiscal
de vuelta — mismo patrón anti-corrupción que ya existe para `FacturaCliente`.

El layout real del archivo plano está PENDIENTE (no hay todavía un ejemplo real del
PAC para un CFDI de Pago) — mientras tanto `archivo_plano()` genera un archivo de
EJEMPLO/PRUEBA (`TimbradoExportPagoEjemplo`, ADR-301, petición del usuario
2026-12-02), NO el layout real; el resto del flujo (elegibilidad, crear, enviar a
timbrado, registrar folio fiscal) se prueba completo.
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
from app.modules.catalogos.agencia import Agencia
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


def _catalogos(db: Session) -> dict[str, uuid.UUID]:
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
    agencia_id, cuenta_id = uuid.uuid4(), uuid.uuid4()
    db.add(
        Agencia(
            agencia_id=agencia_id,
            nombre_agencia="Agencia Uno",
            rfc_agencia="AGU900101AB1",
            porcentaje_comision_agencia_default=Decimal("10.00"),
        )
    )
    db.add(
        CuentaContable(
            cuenta_contable_id=cuenta_id,
            codigo_cuenta="4100-001",
            nombre_cuenta="Ingresos",
            tipo_cuenta="ingreso",
        )
    )
    db.flush()
    return {
        "plaza_id": plaza_id,
        "afiliado_id": afiliado_id,
        "estacion_id": estacion_id,
        "empresa_id": empresa_id,
        "vendedor_id": vendedor_id,
        "anunciante_id": anunciante_id,
        "agencia_id": agencia_id,
        "cuenta_id": cuenta_id,
    }


def _orden(
    db: Session, cat: dict[str, uuid.UUID], folio: str, *, subtotal: Decimal = Decimal("10000.00")
) -> uuid.UUID:
    orden_id = uuid.uuid4()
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
            agencia_id=cat["agencia_id"],
            facturacion_directa_cliente=False,
            fecha_inicio_campania=date(2026, 2, 1),
            fecha_fin_campania=date(2026, 2, 28),
            total_dias_campania=28,
            duracion_spot="30s",
            precio_unitario=Decimal("1000.00"),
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


@pytest.fixture
def cat(db: Session) -> dict[str, uuid.UUID]:
    datos = _catalogos(db)
    db.commit()
    return datos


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


def _crear_y_timbrar_factura(
    client: TestClient,
    db: Session,
    cat: dict[str, uuid.UUID],
    numero: str,
    metodo_pago_clave: str,
    *,
    subtotal: Decimal = Decimal("10000.00"),
) -> str:
    orden_id = _orden(db, cat, f"OC-{numero}", subtotal=subtotal)
    db.commit()
    r = client.post(
        "/api/v1/facturacion/clientes",
        json={
            "ordenes_ids": [str(orden_id)],
            "numero_factura": numero,
            "descripcion_factura": "Servicios de transmisión",
            "fecha_factura": "2026-03-01",
            "cuenta_contable_id": str(cat["cuenta_id"]),
            "metodo_pago_clave": metodo_pago_clave,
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
        json={
            "folio_fiscal_sat": "A1B2C3D4-E5F6-7890-ABCD-EF1234567890",
            "fecha_timbrado": "2026-03-02",
        },
        headers=_hdr("facturacion"),
    )
    assert r2.status_code == 200, r2.text
    return factura_id


def _cobranza_id(client: TestClient, factura_id: str) -> str:
    r = client.get(
        "/api/v1/cobranza/facturas", params={"factura_id": factura_id}, headers=_hdr("cxc")
    )
    return r.json()["items"][0]["cobranza_id"]


def _pagar(
    client: TestClient, cobranza_id: str, monto: str, cat: dict[str, uuid.UUID], fecha: str
) -> str:
    r = client.post(
        f"/api/v1/cobranza/facturas/{cobranza_id}/pagos",
        json={
            "fecha_pago_cliente": fecha,
            "monto_aplicado": monto,
            "metodo_pago_clave": "PUE",
            "forma_pago_clave": "99",
            "cuenta_contable_id": str(cat["cuenta_id"]),
        },
        headers=_hdr("cxc"),
    )
    assert r.status_code == 201, r.text
    return r.json()["pago_cliente_id"]


# ══════════════════════════════════════════════════════════════════════════════
# Elegibilidad
# ══════════════════════════════════════════════════════════════════════════════
def test_factura_ppd_pagada_completo_es_elegible_con_un_documento_relacionado(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura(client, db, cat, "FMEX-1001", "PPD")
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar(client, cobranza_id, "11600.00", cat, "2026-03-05")

    r = client.get(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/elegibilidad", headers=_hdr("cxc")
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["elegible"] is True
    assert len(body["documentos_relacionados"]) == 1
    doc = body["documentos_relacionados"][0]
    assert doc["numero_factura"] == "FMEX-1001"
    assert doc["folio_fiscal_sat"] == "A1B2C3D4-E5F6-7890-ABCD-EF1234567890"
    assert doc["numero_parcialidad"] == 1
    assert Decimal(doc["importe_saldo_anterior"]) == Decimal("11600.00")
    assert Decimal(doc["importe_pagado"]) == Decimal("11600.00")
    assert Decimal(doc["importe_saldo_insoluto"]) == Decimal("0.00")


def test_factura_pue_no_es_elegible(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura(client, db, cat, "FMEX-2001", "PUE")
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar(client, cobranza_id, "11600.00", cat, "2026-03-05")

    r = client.get(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/elegibilidad", headers=_hdr("cxc")
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["elegible"] is False
    assert body["documentos_relacionados"] == []


def test_pago_en_sistema_externo_no_es_elegible_aunque_sea_ppd(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura(client, db, cat, "FMEX-1002", "PPD")
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar(client, cobranza_id, "11600.00", cat, "2026-03-05")

    # Marca el pago como "pagado en sistema externo" registrando su cancelación no es
    # el camino — se marca directo en BD (no hay endpoint de alta que lo acepte,
    # mismo criterio que `RegistrarTimbradoForm`: solo se captura al registrar, aquí
    # se simula el estado para probar el guardarraíl).
    from app.modules.cobranza.cobranza_factura import PagoCliente

    obj = db.get(PagoCliente, uuid.UUID(pago_id))
    obj.pagado_en_sistema_externo = True
    db.commit()

    r = client.get(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/elegibilidad", headers=_hdr("cxc")
    )
    assert r.json()["elegible"] is False


def test_pago_multiple_con_2_facturas_ppd_trae_2_documentos_relacionados(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_a = _crear_y_timbrar_factura(client, db, cat, "FMEX-1008", "PPD")
    factura_b = _crear_y_timbrar_factura(client, db, cat, "FMEX-1009", "PPD")
    cobranza_a = _cobranza_id(client, factura_a)
    cobranza_b = _cobranza_id(client, factura_b)

    r = client.post(
        "/api/v1/cobranza/pagos/multiples",
        json={
            "fecha_pago_cliente": "2026-03-05",
            "monto_total_pago": "23200.00",
            "forma_pago_clave": "99",
            "cuenta_contable_id": str(cat["cuenta_id"]),
            "pagos": [
                {"cobranza_id": cobranza_a, "monto_aplicado": "11600.00"},
                {"cobranza_id": cobranza_b, "monto_aplicado": "11600.00"},
            ],
        },
        headers=_hdr("cxc"),
    )
    assert r.status_code == 201, r.text
    pago_id = r.json()[0]["pago_cliente_id"]

    r2 = client.get(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/elegibilidad", headers=_hdr("cxc")
    )
    body = r2.json()
    assert body["elegible"] is True
    assert len(body["documentos_relacionados"]) == 2
    folios = {d["numero_factura"] for d in body["documentos_relacionados"]}
    assert folios == {"FMEX-1008", "FMEX-1009"}


def test_parcialidad_real_se_cuenta_entre_pagos_separados_no_el_texto_libre(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    """Petición del usuario: la parcialidad del CFDI no debe confiar en `numero_pago`
    (texto libre) — se cuenta cronológicamente entre los pagos PAGADOS reales de esa
    factura, aunque cada uno se haya capturado por separado."""
    factura_id = _crear_y_timbrar_factura(client, db, cat, "FMEX-1003", "PPD")
    cobranza_id = _cobranza_id(client, factura_id)
    _pagar(client, cobranza_id, "5000.00", cat, "2026-03-05")
    pago_2_id = _pagar(client, cobranza_id, "6600.00", cat, "2026-03-20")

    r = client.get(
        f"/api/v1/cobranza/pagos/{pago_2_id}/complemento-pago/elegibilidad", headers=_hdr("cxc")
    )
    doc = r.json()["documentos_relacionados"][0]
    assert doc["numero_parcialidad"] == 2
    assert Decimal(doc["importe_saldo_anterior"]) == Decimal("6600.00")
    assert Decimal(doc["importe_pagado"]) == Decimal("6600.00")
    assert Decimal(doc["importe_saldo_insoluto"]) == Decimal("0.00")


# ══════════════════════════════════════════════════════════════════════════════
# Crear / archivo plano / timbrado
# ══════════════════════════════════════════════════════════════════════════════
def test_crear_sobre_pago_no_elegible_se_rechaza(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura(client, db, cat, "FMEX-2002", "PUE")
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar(client, cobranza_id, "11600.00", cat, "2026-03-05")

    r = client.post(f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago", headers=_hdr("cxc"))
    assert r.status_code == 409, r.text


def test_crear_dos_veces_el_mismo_pago_se_rechaza(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura(client, db, cat, "FMEX-1004", "PPD")
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar(client, cobranza_id, "11600.00", cat, "2026-03-05")

    r1 = client.post(f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago", headers=_hdr("cxc"))
    assert r1.status_code == 201, r1.text
    assert r1.json()["estatus_complemento_pago"] == "preparado"

    r2 = client.post(f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago", headers=_hdr("cxc"))
    assert r2.status_code == 409, r2.text


def test_archivo_plano_genera_un_ejemplo_de_prueba_no_el_layout_real(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura(client, db, cat, "FMEX-1005", "PPD")
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar(client, cobranza_id, "11600.00", cat, "2026-03-05")
    client.post(f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago", headers=_hdr("cxc"))

    r = client.get(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/archivo-plano", headers=_hdr("cxc")
    )
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"].startswith('attachment; filename="EJEMPLO_PRUEBA_PAGO_')
    cuerpo = r.text
    assert "EJEMPLO DE PRUEBA, NO ES EL LAYOUT REAL DEL PAC" in cuerpo
    assert "A1B2C3D4-E5F6-7890-ABCD-EF1234567890" in cuerpo  # IdDocumento = folio fiscal
    assert "11600.00" in cuerpo
    # La factura ya está timbrada y el catálogo trae RFC emisor/receptor: no falta nada.
    assert r.headers["x-campos-faltantes"] == ""


def test_archivo_plano_sobre_pago_no_elegible_se_rechaza(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura(client, db, cat, "FMEX-2003", "PUE")
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar(client, cobranza_id, "11600.00", cat, "2026-03-05")

    r = client.get(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/archivo-plano", headers=_hdr("cxc")
    )
    assert r.status_code == 409, r.text


def test_flujo_completo_enviar_a_timbrado_y_timbrar(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura(client, db, cat, "FMEX-1006", "PPD")
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar(client, cobranza_id, "11600.00", cat, "2026-03-05")
    client.post(f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago", headers=_hdr("cxc"))

    r1 = client.post(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/enviar-a-timbrado", headers=_hdr("cxc")
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["estatus_complemento_pago"] == "enviado_a_timbrado"

    r2 = client.post(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/timbrar",
        json={
            "folio_fiscal_sat": "11111111-2222-3333-4444-555555555555",
            "fecha_timbrado": "2026-03-06",
            "xml_path": "cobranza/pagos/complemento/xml/abc.xml",
            "pdf_path": "cobranza/pagos/complemento/pdf/abc.pdf",
        },
        headers=_hdr("cxc"),
    )
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body["estatus_complemento_pago"] == "timbrado"
    assert body["folio_fiscal_sat"] == "11111111-2222-3333-4444-555555555555"
    assert body["xml_path"] == "cobranza/pagos/complemento/xml/abc.xml"

    r3 = client.get(f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago", headers=_hdr("cxc"))
    assert r3.status_code == 200, r3.text
    assert r3.json()["estatus_complemento_pago"] == "timbrado"


def test_obtener_sin_crear_regresa_404(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_timbrar_factura(client, db, cat, "FMEX-1007", "PPD")
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar(client, cobranza_id, "11600.00", cat, "2026-03-05")

    r = client.get(f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago", headers=_hdr("cxc"))
    assert r.status_code == 404, r.text
