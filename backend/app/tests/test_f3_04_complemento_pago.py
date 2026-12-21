"""Pruebas F3 · Complemento de Pago (CFDI "P", ADR-301, petición del usuario).

El sistema NUNCA timbra (CLAUDE.md §6): este flujo solo prepara el "Complemento de
Pago" de un pago recibido que cubra factura(s) PPD, y recibe/captura el folio fiscal
de vuelta — mismo patrón anti-corrupción que ya existe para `FacturaCliente`.

El layout real del archivo plano está PENDIENTE (no hay todavía un ejemplo real del
PAC para un CFDI de Pago) — mientras tanto `archivo_plano()` genera un archivo de
EJEMPLO/PRUEBA (`TimbradoExportPagoEjemplo`, ADR-301, petición del usuario
2026-12-02), NO el layout real; el resto del flujo (elegibilidad, crear, enviar a
timbrado, registrar folio fiscal) se prueba completo.

Timbrado real vía EGRID (petición del usuario, 2026-12-16, ver ADR-302 "Corrección
posterior 2026-12-16"): mismo check `timbrado_via_egrid` por complemento, reusando el
MISMO JSON de Factura/NC — decisión explícita del usuario, aunque un CFDI de Pago real
del SAT traiga un nodo `Pagos` que esto no reproduce.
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
from app.core.integraciones_log import LogErrorIntegracion
from app.integrations.egrid.adapter_mock import TimbradoExportEgridMock
from app.integrations.egrid.mapper import a_json_egrid
from app.integrations.egrid.port import ResultadoConsultaCfdi, ResultadoEnvioCfdi
from app.jobs import consultar_estatus_timbrado_complemento_pago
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
from app.modules.cobranza.cobranza_factura import (
    ComplementoPago,
    ComplementoPagoRepository,
    ComplementoPagoService,
    EstatusComplementoPago,
)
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


# ══════════════════════════════════════════════════════════════════════════════
# Timbrado real vía EGRID (petición del usuario, 2026-12-16)
# ══════════════════════════════════════════════════════════════════════════════
def _crear_complemento_preparado(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID], numero: str
) -> tuple[str, str]:
    """`(pago_id, complemento_pago_id)` de un Complemento recién preparado — default
    `timbrado_via_egrid = True`, igual que `FacturaCliente`."""
    factura_id = _crear_y_timbrar_factura(client, db, cat, numero, "PPD")
    cobranza_id = _cobranza_id(client, factura_id)
    pago_id = _pagar(client, cobranza_id, "11600.00", cat, "2026-03-05")
    r = client.post(f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago", headers=_hdr("cxc"))
    assert r.status_code == 201, r.text
    assert r.json()["timbrado_via_egrid"] is True  # default: no rompe el flujo de hoy
    return pago_id, r.json()["complemento_pago_id"]


def test_timbrar_via_egrid_exitoso_pasa_a_enviado_a_timbrado(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    pago_id, _ = _crear_complemento_preparado(client, db, cat, "FMEX-6001")

    r = client.post(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/timbrar-egrid", headers=_hdr("cxc")
    )
    assert r.status_code == 200, r.text
    assert r.json()["estatus_complemento_pago"] == "enviado_a_timbrado"


def test_timbrar_via_egrid_rechaza_si_el_check_esta_apagado(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    pago_id, _ = _crear_complemento_preparado(client, db, cat, "FMEX-6002")
    r = client.put(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago",
        json={"timbrado_via_egrid": False},
        headers=_hdr("cxc"),
    )
    assert r.status_code == 200, r.text
    assert r.json()["timbrado_via_egrid"] is False

    r = client.post(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/timbrar-egrid", headers=_hdr("cxc")
    )
    assert r.status_code == 409, r.text


def test_actualizar_solo_permite_cambiar_el_check_mientras_preparado(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    pago_id, _ = _crear_complemento_preparado(client, db, cat, "FMEX-6003")
    client.post(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/timbrar-egrid", headers=_hdr("cxc")
    )  # ya enviado_a_timbrado

    r = client.put(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago",
        json={"timbrado_via_egrid": False},
        headers=_hdr("cxc"),
    )
    assert r.status_code == 409, r.text


def test_job_complemento_promueve_a_timbrado_reusando_timbrar(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    pago_id, complemento_id = _crear_complemento_preparado(client, db, cat, "FMEX-6004")
    r = client.post(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/timbrar-egrid", headers=_hdr("cxc")
    )
    assert r.status_code == 200, r.text

    resultado = consultar_estatus_timbrado_complemento_pago.ejecutar(db)
    assert resultado.procesados == 1
    assert resultado.fallidos == 0

    db.expire_all()
    complemento = db.get(ComplementoPago, uuid.UUID(complemento_id))
    assert complemento is not None
    assert complemento.estatus_complemento_pago == EstatusComplementoPago.TIMBRADO.value
    assert complemento.folio_fiscal_sat
    # Bug real corregido (2026-12-16, reportado por el usuario con captura): el job
    # guardaba el XML/PDF bajo el prefijo de Factura (`facturacion/cfdi/...`) en vez
    # del de Cobranza — `GET /cobranza/adjuntos` los rechazaba con 404 porque cada
    # router de adjuntos solo sirve sus propios prefijos.
    assert complemento.xml_path is not None
    assert complemento.xml_path.startswith("cobranza/pagos/complemento/xml/")
    assert complemento.pdf_path is not None
    assert complemento.pdf_path.startswith("cobranza/pagos/complemento/pdf/")


def test_job_complemento_ignora_uno_enviado_por_el_flujo_manual(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    pago_id, complemento_id = _crear_complemento_preparado(client, db, cat, "FMEX-6005")
    client.put(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago",
        json={"timbrado_via_egrid": False},
        headers=_hdr("cxc"),
    )
    r = client.post(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/enviar-a-timbrado", headers=_hdr("cxc")
    )
    assert r.status_code == 200, r.text

    resultado = consultar_estatus_timbrado_complemento_pago.ejecutar(db)
    assert resultado.procesados == 0
    assert resultado.fallidos == 0

    db.expire_all()
    complemento = db.get(ComplementoPago, uuid.UUID(complemento_id))
    assert complemento is not None
    assert complemento.estatus_complemento_pago == EstatusComplementoPago.ENVIADO_A_TIMBRADO.value
    assert complemento.folio_fiscal_sat is None


def test_datos_timbrado_egrid_fuerza_tipo_p_y_uso_cfdi_cp01(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    """El Complemento de Pago reusa el `DatosTimbrado`/mapper de Factura/NC (decisión
    explícita del usuario), pero con 2 reglas reales del SAT que SÍ se respetan:
    `TipoDeComprobante == "P"` y `UsoCFDI == "CP01"` (esta última ya la valida
    `validar_xml()`, no es una suposición nueva)."""
    pago_id, _ = _crear_complemento_preparado(client, db, cat, "FMEX-6006")
    servicio = ComplementoPagoService(ComplementoPagoRepository(db, ComplementoPago))
    datos = servicio._datos_timbrado_egrid(uuid.UUID(pago_id))
    assert datos.tipo_comprobante == "P"
    assert datos.uso_cfdi == "CP01"
    assert datos.total == Decimal("11600.00")
    assert len(datos.renglones) == 1

    json_egrid = a_json_egrid(datos)
    assert json_egrid["Comprobante"]["TipoDeComprobante"] == "P"
    assert json_egrid["Receptor"]["UsoCFDI"] == "CP01"


def test_timbrar_via_egrid_si_egrid_esta_caido_no_truena_y_deja_ir_manual(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mismo caso que Factura/NC (petición del usuario, 2026-12-16): `enviar()` cae
    (`ok=False`, EGRID caído/sin responder) — 409 limpio, el Complemento se queda en
    `preparado` con `ultimo_error_timbrado`, y el flujo manual sigue disponible de
    inmediato apagando el check."""
    monkeypatch.setattr(
        TimbradoExportEgridMock,
        "enviar",
        lambda self, datos: ResultadoEnvioCfdi(
            ok=False, motivo="El servicio no está disponible en este momento"
        ),
    )
    pago_id, complemento_id = _crear_complemento_preparado(client, db, cat, "FMEX-6007")

    r = client.post(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/timbrar-egrid", headers=_hdr("cxc")
    )
    assert r.status_code == 409, r.text
    assert "El servicio no está disponible en este momento" in r.json()["error"]["mensaje"]

    db.expire_all()
    complemento = db.get(ComplementoPago, uuid.UUID(complemento_id))
    assert complemento is not None
    assert complemento.estatus_complemento_pago == EstatusComplementoPago.PREPARADO.value
    assert complemento.ultimo_error_timbrado == "El servicio no está disponible en este momento"

    # El flujo manual sigue disponible de inmediato: apagar el check y mandar manual.
    r_put = client.put(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago",
        json={"timbrado_via_egrid": False},
        headers=_hdr("cxc"),
    )
    assert r_put.status_code == 200, r_put.text
    r_manual = client.post(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/enviar-a-timbrado", headers=_hdr("cxc")
    )
    assert r_manual.status_code == 200, r_manual.text
    assert r_manual.json()["estatus_complemento_pago"] == "enviado_a_timbrado"

    # Bitácora de errores de integración (petición del usuario, 2026-12-20): el
    # rechazo interactivo del envío también debe quedar en `LogErrorIntegracion`.
    log = db.query(LogErrorIntegracion).one()
    assert log.operacion == "enviar"
    assert log.entidad_tipo == "complemento_pago"
    assert str(log.entidad_id) == complemento_id
    assert log.mensaje == "El servicio no está disponible en este momento"
    assert log.origen == "interactivo"
    assert log.usuario_id is not None


def test_job_complemento_guarda_el_msgerror_de_searching_sin_cambiar_el_estado(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mismo caso que Factura/NC (petición del usuario, 2026-12-17): un rechazo
    LÓGICO real de `searching` no debe quedar en silencio — se guarda en
    `ultimo_error_timbrado` tal cual, sin cambiar el estado ni contar como
    "fallido" del job."""
    pago_id, complemento_id = _crear_complemento_preparado(client, db, cat, "FMEX-6008")
    r = client.post(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/timbrar-egrid", headers=_hdr("cxc")
    )
    assert r.status_code == 200, r.text

    monkeypatch.setattr(
        TimbradoExportEgridMock,
        "consultar",
        lambda self, numero_factura, rfc_emisor: ResultadoConsultaCfdi(
            ok=True, uuid=None, estatus="ERROR", msg_error="CFDI no encontrado"
        ),
    )
    resultado = consultar_estatus_timbrado_complemento_pago.ejecutar(db)
    assert resultado.procesados == 0
    assert resultado.fallidos == 0

    db.expire_all()
    complemento = db.get(ComplementoPago, uuid.UUID(complemento_id))
    assert complemento is not None
    assert complemento.estatus_complemento_pago == EstatusComplementoPago.ENVIADO_A_TIMBRADO.value
    assert complemento.ultimo_error_timbrado == "ERROR: CFDI no encontrado"


def test_job_complemento_guarda_motivo_de_error_de_red_en_ultimo_error_timbrado(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mismo bug/fix que Factura/NC (petición del usuario, 2026-12-20): un error
    técnico/de red al consultar (EGRID caído) solo quedaba en la bitácora interna del
    job — el Complemento se quedaba `enviado_a_timbrado` sin ningún aviso visible.
    Ahora se guarda en `ultimo_error_timbrado` igual que un rechazo de negocio."""
    pago_id, complemento_id = _crear_complemento_preparado(client, db, cat, "FMEX-6009")
    r = client.post(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/timbrar-egrid", headers=_hdr("cxc")
    )
    assert r.status_code == 200, r.text

    monkeypatch.setattr(
        TimbradoExportEgridMock,
        "consultar",
        lambda self, numero_factura, rfc_emisor: ResultadoConsultaCfdi(
            ok=False,
            motivo="El servicio no está disponible en este momento",
        ),
    )
    resultado = consultar_estatus_timbrado_complemento_pago.ejecutar(db)
    assert resultado.procesados == 0
    assert resultado.fallidos == 1

    db.expire_all()
    complemento = db.get(ComplementoPago, uuid.UUID(complemento_id))
    assert complemento is not None
    assert complemento.estatus_complemento_pago == EstatusComplementoPago.ENVIADO_A_TIMBRADO.value
    assert (
        complemento.ultimo_error_timbrado
        == "El servicio no está disponible en este momento"
    )

    log = db.query(LogErrorIntegracion).one()
    assert log.operacion == "consultar"
    assert log.entidad_tipo == "complemento_pago"
    assert str(log.entidad_id) == complemento_id
    assert log.origen == "job"
    assert log.job_nombre == consultar_estatus_timbrado_complemento_pago.NOMBRE


def test_job_complemento_limpia_ultimo_error_timbrado_de_un_rechazo_previo(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    """Bug real detectado en la ronda de pruebas QA (petición del usuario, 2026-12-20):
    si un Complemento de Pago fue rechazado antes (o tuvo una caída),
    `ultimo_error_timbrado` se quedaba con ese mensaje para siempre aunque el timbrado
    luego se confirmara exitoso — ahora se limpia justo al confirmarse."""
    pago_id, complemento_id = _crear_complemento_preparado(client, db, cat, "FMEX-6010")
    r = client.post(
        f"/api/v1/cobranza/pagos/{pago_id}/complemento-pago/timbrar-egrid", headers=_hdr("cxc")
    )
    assert r.status_code == 200, r.text

    complemento = db.get(ComplementoPago, uuid.UUID(complemento_id))
    assert complemento is not None
    complemento.ultimo_error_timbrado = "Rechazado: mensaje viejo que ya no aplica."
    db.commit()

    resultado = consultar_estatus_timbrado_complemento_pago.ejecutar(db)
    assert resultado.procesados == 1

    db.expire_all()
    complemento = db.get(ComplementoPago, uuid.UUID(complemento_id))
    assert complemento is not None
    assert complemento.estatus_complemento_pago == EstatusComplementoPago.TIMBRADO.value
    assert complemento.ultimo_error_timbrado is None
