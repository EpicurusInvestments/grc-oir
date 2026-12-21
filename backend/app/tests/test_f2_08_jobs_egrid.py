"""Pruebas del scheduler de jobs de EGRID (petición del usuario, 2026-12-05).

Ejercita el ciclo completo con el adaptador MOCK (no hay token real todavía):
"Timbrar" → `consultar_estatus_timbrado` promueve a `timbrada` reutilizando
`FacturaClienteService.timbrar()`; "Cancelar" sobre una factura timbrada queda
`pendiente_cancelado_pac` y `consultar_estatus_cancelacion` completa la cascada
(`_cancelar_efectivo`) cuando EGRID confirma — el mock reporta "En proceso" la
primera consulta y "Cancelado" la segunda (ver `adapter_mock.py`).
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
from app.integrations.almacenamiento.adapter_local import AlmacenamientoLocal
from app.integrations.egrid.adapter_mock import TimbradoExportEgridMock
from app.integrations.egrid.port import (
    ResultadoCancelacionCfdi,
    ResultadoConsultaCfdi,
    ResultadoConsultaEstatusCancelacion,
    ResultadoEnvioCfdi,
)
from app.jobs import consultar_estatus_cancelacion, consultar_estatus_timbrado
from app.jobs.lock import JobOcupadoError, candado_job
from app.jobs.models import JobEjecucion, JobLock
from app.jobs.run import ejecutar_job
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
from app.modules.cobranza.cobranza_factura import CobranzaFactura
from app.modules.facturacion.factura_cliente import EstadoFacturacion, FacturaCliente
from app.modules.facturacion.router import router as facturacion_router
from app.modules.ordenes.orden_cliente import OrdenCliente
from app.modules.ordenes.orden_estacion import OrdenEstacion  # noqa: F401 — registra la tabla
from app.modules.usuarios.models import Usuario

ADMIN_ID = uuid.uuid4()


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
            usuario_id=ADMIN_ID, nombre_usuario="dev.admin", email="admin@grcoir.com", area="admin"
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


def _orden(db: Session, cat: dict[str, uuid.UUID], folio: str) -> uuid.UUID:
    orden_id = uuid.uuid4()
    subtotal = Decimal("10000.00")
    iva = (subtotal * Decimal("0.16")).quantize(Decimal("0.01"))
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
            cantidad_spots_bonificables=0,
            subtotal=subtotal,
            iva=iva,
            total=(subtotal + iva).quantize(Decimal("0.01")),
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

    def override_get_db() -> Iterator[Session]:
        yield db

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def _hdr(area: str) -> dict[str, str]:
    return {"X-Dev-User": "dev.admin", "X-Dev-Area": area}


def _crear_y_enviar_a_egrid(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID], numero: str
) -> str:
    orden_id = _orden(db, cat, f"OC-{numero}")
    db.commit()
    r = client.post(
        "/api/v1/facturacion/clientes",
        json={
            "ordenes_ids": [str(orden_id)],
            "numero_factura": numero,
            "descripcion_factura": "Servicios de transmisión febrero 2026",
            "fecha_factura": "2026-03-01",
            "cuenta_contable_id": str(cat["cuenta_id"]),
            "metodo_pago_clave": "PUE",
            "forma_pago_clave": "03",
            "clave_prod_serv": "82101601",
            "clave_unidad": "E48",
            "moneda_sat": "MXN",
            "tipo_comprobante": "I",
        },
        headers=_hdr("facturacion"),
    )
    assert r.status_code == 201, r.text
    factura_id = r.json()["factura_id"]

    r = client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/timbrar-egrid", headers=_hdr("facturacion")
    )
    assert r.status_code == 200, r.text
    assert r.json()["estado_facturacion"] == "enviada_a_timbrado"
    return str(factura_id)


# ── consultar_estatus_timbrado ───────────────────────────────────────────────────
def test_job_promueve_a_timbrada_y_corre_el_handoff_completo(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_enviar_a_egrid(client, db, cat, "FMEX-5001")

    resultado = consultar_estatus_timbrado.ejecutar(db)
    assert resultado.procesados == 1
    assert resultado.fallidos == 0

    db.expire_all()
    factura = db.get(FacturaCliente, uuid.UUID(factura_id))
    assert factura is not None
    assert factura.estado_facturacion == EstadoFacturacion.TIMBRADA.value
    assert factura.folio_fiscal_sat

    orden = db.query(OrdenCliente).one()
    assert orden.estatus_orden == "facturada"
    cobranza = db.query(CobranzaFactura).filter(CobranzaFactura.factura_id == factura.factura_id)
    assert cobranza.count() == 1


def test_job_descarga_y_guarda_xml_pdf_via_obtener_documento(
    client: TestClient,
    db: Session,
    cat: dict[str, uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: object,
) -> None:
    """Petición del usuario (2026-12-09): además del folio fiscal, el job descarga el
    XML/PDF (`obtener_documento`, mock) y los guarda con `AlmacenamientoPort` — mismo
    criterio que la carga manual de "Registrar respuesta del timbrado"."""
    from app.jobs import consultar_estatus_timbrado as job_module

    almacenamiento = AlmacenamientoLocal(tmp_path)  # type: ignore[arg-type]
    monkeypatch.setattr(job_module, "get_almacenamiento", lambda: almacenamiento)

    factura_id = _crear_y_enviar_a_egrid(client, db, cat, "FMEX-5004")
    resultado = consultar_estatus_timbrado.ejecutar(db)
    assert resultado.procesados == 1

    db.expire_all()
    factura = db.get(FacturaCliente, uuid.UUID(factura_id))
    assert factura is not None
    assert factura.xml_path is not None
    assert factura.pdf_path is not None
    assert almacenamiento.obtener(factura.xml_path).startswith(b"<?xml")
    assert almacenamiento.obtener(factura.pdf_path).startswith(b"%PDF")


def test_job_es_idempotente_si_ya_no_hay_candidatas(db: Session) -> None:
    resultado = consultar_estatus_timbrado.ejecutar(db)
    assert resultado.procesados == 0
    assert resultado.fallidos == 0


def test_job_guarda_el_msgerror_de_searching_sin_cambiar_el_estado(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Petición del usuario (2026-12-17): un rechazo LÓGICO real de `searching`
    (`estatus` != "OK" con `msgError`) no debe quedar en silencio — se guarda en
    `ultimo_error_timbrado` tal cual, SIN cambiar el estado (sigue
    `enviada_a_timbrado`, el job lo puede seguir reintentando) y SIN contar como
    "fallido" del job (la llamada a EGRID sí funcionó)."""
    factura_id = _crear_y_enviar_a_egrid(client, db, cat, "FMEX-5005")

    monkeypatch.setattr(
        TimbradoExportEgridMock,
        "consultar",
        lambda self, numero_factura, rfc_emisor: ResultadoConsultaCfdi(
            ok=True, uuid=None, estatus="ERROR", msg_error="CFDI no encontrado"
        ),
    )
    resultado = consultar_estatus_timbrado.ejecutar(db)
    assert resultado.procesados == 0
    assert resultado.fallidos == 0

    db.expire_all()
    factura = db.get(FacturaCliente, uuid.UUID(factura_id))
    assert factura is not None
    assert factura.estado_facturacion == EstadoFacturacion.ENVIADA_A_TIMBRADO.value
    assert factura.ultimo_error_timbrado == "ERROR: CFDI no encontrado"


def test_job_guarda_motivo_de_error_de_red_en_ultimo_error_timbrado(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bug real detectado en la ronda de pruebas QA (petición del usuario, 2026-12-20):
    un error técnico/de red al consultar (EGRID caído) solo quedaba en la bitácora
    interna del job (`job_ejecucion`, sin pantalla propia) — la factura se quedaba
    `enviada_a_timbrado` sin ningún aviso visible para el usuario. Ahora se guarda en
    `ultimo_error_timbrado` igual que un rechazo de negocio, para que se vea en el
    banner de la pantalla; el job la sigue reintentando (no cambia el estado)."""
    factura_id = _crear_y_enviar_a_egrid(client, db, cat, "FMEX-5006")

    monkeypatch.setattr(
        TimbradoExportEgridMock,
        "consultar",
        lambda self, numero_factura, rfc_emisor: ResultadoConsultaCfdi(
            ok=False,
            motivo="El servicio no está disponible en este momento",
        ),
    )
    resultado = consultar_estatus_timbrado.ejecutar(db)
    assert resultado.procesados == 0
    assert resultado.fallidos == 1

    db.expire_all()
    factura = db.get(FacturaCliente, uuid.UUID(factura_id))
    assert factura is not None
    assert factura.estado_facturacion == EstadoFacturacion.ENVIADA_A_TIMBRADO.value
    assert (
        factura.ultimo_error_timbrado
        == "El servicio no está disponible en este momento"
    )

    # Bitácora de errores de integración (petición del usuario, 2026-12-20): el mismo
    # error, pero en un registro durable e independiente del campo del documento.
    log = db.query(LogErrorIntegracion).one()
    assert log.sistema == "egrid"
    assert log.operacion == "consultar"
    assert log.entidad_tipo == "factura_cliente"
    assert str(log.entidad_id) == factura_id
    assert log.documento == "FMEX-5006"
    assert log.mensaje == "El servicio no está disponible en este momento"
    assert log.origen == "job"
    assert log.job_nombre == consultar_estatus_timbrado.NOMBRE


def test_timbrar_limpia_ultimo_error_timbrado_de_un_rechazo_previo(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    """Bug real detectado en la ronda de pruebas QA (petición del usuario, 2026-12-20):
    si una factura fue rechazada antes (o tuvo una caída), `ultimo_error_timbrado` se
    quedaba con ese mensaje para siempre aunque el timbrado luego se confirmara
    exitoso — ahora se limpia justo al confirmarse."""
    factura_id = _crear_y_enviar_a_egrid(client, db, cat, "FMEX-5007")

    factura = db.get(FacturaCliente, uuid.UUID(factura_id))
    assert factura is not None
    factura.ultimo_error_timbrado = "Rechazado: mensaje viejo que ya no aplica."
    db.commit()

    resultado = consultar_estatus_timbrado.ejecutar(db)
    assert resultado.procesados == 1

    db.expire_all()
    factura = db.get(FacturaCliente, uuid.UUID(factura_id))
    assert factura is not None
    assert factura.estado_facturacion == EstadoFacturacion.TIMBRADA.value
    assert factura.ultimo_error_timbrado is None


# ── check "Facturado en sistema externo" como control de EGRID/manual (petición del
# usuario, 2026-12-13; reusa el campo ya existente desde 2026-12-15 en vez del
# `timbrado_via_egrid` original — semántica INVERTIDA: prendido = manual) ───────────
def _crear_factura_preparada(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID], numero: str
) -> str:
    """Igual que `_crear_y_enviar_a_egrid`, pero se queda en `preparada` — para probar
    el check sin mandarla a EGRID."""
    orden_id = _orden(db, cat, f"OC-{numero}")
    db.commit()
    r = client.post(
        "/api/v1/facturacion/clientes",
        json={
            "ordenes_ids": [str(orden_id)],
            "numero_factura": numero,
            "descripcion_factura": "Servicios de transmisión febrero 2026",
            "fecha_factura": "2026-03-01",
            "cuenta_contable_id": str(cat["cuenta_id"]),
            "metodo_pago_clave": "PUE",
            "forma_pago_clave": "03",
            "clave_prod_serv": "82101601",
            "clave_unidad": "E48",
            "moneda_sat": "MXN",
            "tipo_comprobante": "I",
        },
        headers=_hdr("facturacion"),
    )
    assert r.status_code == 201, r.text
    # Default False: no rompe el flujo de hoy (automático vía EGRID).
    assert r.json()["facturado_en_sistema_externo"] is False
    return str(r.json()["factura_id"])


def test_timbrar_via_egrid_rechaza_si_el_check_esta_prendido(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_factura_preparada(client, db, cat, "FMEX-5101")
    r = client.put(
        f"/api/v1/facturacion/clientes/{factura_id}",
        json={"facturado_en_sistema_externo": True},
        headers=_hdr("facturacion"),
    )
    assert r.status_code == 200, r.text
    assert r.json()["facturado_en_sistema_externo"] is True

    r = client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/timbrar-egrid", headers=_hdr("facturacion")
    )
    assert r.status_code == 409, r.text


def test_timbrar_via_egrid_rechazado_registra_en_la_bitacora_de_integracion(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bitácora de errores de integración (petición del usuario, 2026-12-20): un
    rechazo del envío a EGRID (el botón "Timbrar", acción interactiva) también debe
    quedar en `LogErrorIntegracion`, no solo en `ultimo_error_timbrado`."""
    factura_id = _crear_factura_preparada(client, db, cat, "FMEX-5104")

    monkeypatch.setattr(
        TimbradoExportEgridMock,
        "enviar",
        lambda self, datos: ResultadoEnvioCfdi(
            ok=False, motivo="El servicio no está disponible en este momento"
        ),
    )
    r = client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/timbrar-egrid", headers=_hdr("facturacion")
    )
    assert r.status_code == 409, r.text

    db.expire_all()
    factura = db.get(FacturaCliente, uuid.UUID(factura_id))
    assert factura is not None
    assert factura.estado_facturacion == EstadoFacturacion.PREPARADA.value
    assert factura.ultimo_error_timbrado == "El servicio no está disponible en este momento"

    log = db.query(LogErrorIntegracion).one()
    assert log.operacion == "enviar"
    assert log.entidad_tipo == "factura_cliente"
    assert log.documento == "FMEX-5104"
    assert log.mensaje == "El servicio no está disponible en este momento"
    assert log.origen == "interactivo"
    assert log.usuario_id is not None


def test_update_solo_permite_cambiar_el_check_mientras_preparada(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_enviar_a_egrid(client, db, cat, "FMEX-5102")  # ya enviada_a_timbrado
    r = client.put(
        f"/api/v1/facturacion/clientes/{factura_id}",
        json={"facturado_en_sistema_externo": True},
        headers=_hdr("facturacion"),
    )
    assert r.status_code == 409, r.text


def test_job_ignora_una_factura_enviada_a_timbrado_por_el_flujo_manual(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    """El flujo manual (check prendido) nunca le mandó el `sending` a EGRID — el job no
    debe tratar de confirmarla ahí ni tocarla."""
    factura_id = _crear_factura_preparada(client, db, cat, "FMEX-5103")
    client.put(
        f"/api/v1/facturacion/clientes/{factura_id}",
        json={"facturado_en_sistema_externo": True},
        headers=_hdr("facturacion"),
    )
    r = client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/enviar-a-timbrado", headers=_hdr("facturacion")
    )
    assert r.status_code == 200, r.text
    assert r.json()["estado_facturacion"] == "enviada_a_timbrado"

    resultado = consultar_estatus_timbrado.ejecutar(db)
    assert resultado.procesados == 0
    assert resultado.fallidos == 0

    db.expire_all()
    factura = db.get(FacturaCliente, uuid.UUID(factura_id))
    assert factura is not None
    assert factura.estado_facturacion == EstadoFacturacion.ENVIADA_A_TIMBRADO.value
    assert factura.folio_fiscal_sat is None


# ── cancelar() vía EGRID + consultar_estatus_cancelacion ────────────────────────
def test_cancelar_timbrada_queda_pendiente_y_el_job_confirma_la_cascada(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID]
) -> None:
    factura_id = _crear_y_enviar_a_egrid(client, db, cat, "FMEX-5002")
    consultar_estatus_timbrado.ejecutar(db)
    db.expire_all()

    r = client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/cancelar",
        json={"motivo": "Cancelación de prueba."},
        headers=_hdr("facturacion"),
    )
    assert r.status_code == 200, r.text
    assert r.json()["estado_facturacion"] == "pendiente_cancelado_pac"

    db.expire_all()
    orden = db.query(OrdenCliente).one()
    assert orden.estatus_orden == "facturada"  # todavía NO se revirtió

    # 1a corrida del job: el mock reporta "En proceso" — sigue pendiente.
    resultado_1 = consultar_estatus_cancelacion.ejecutar(db)
    assert resultado_1.procesados == 0
    db.expire_all()
    factura = db.get(FacturaCliente, uuid.UUID(factura_id))
    assert factura is not None
    assert factura.estado_facturacion == "pendiente_cancelado_pac"

    # 2a corrida: el mock ya reporta "Cancelado" — se completa la cascada.
    resultado_2 = consultar_estatus_cancelacion.ejecutar(db)
    assert resultado_2.procesados == 1
    db.expire_all()
    factura = db.get(FacturaCliente, uuid.UUID(factura_id))
    assert factura is not None
    assert factura.estado_facturacion == EstadoFacturacion.CANCELADA.value
    orden = db.query(OrdenCliente).one()
    assert orden.estatus_orden == "orden_cerrada"


def test_cancelar_timbrada_rechazada_por_egrid_regresa_a_timbrada(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    factura_id = _crear_y_enviar_a_egrid(client, db, cat, "FMEX-5003")
    consultar_estatus_timbrado.ejecutar(db)
    db.expire_all()

    client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/cancelar",
        json={"motivo": "Cancelación de prueba."},
        headers=_hdr("facturacion"),
    )

    class _PortRechazo:
        def consultar_estatus_cancelacion(
            self, datos: object
        ) -> ResultadoConsultaEstatusCancelacion:
            return ResultadoConsultaEstatusCancelacion(
                ok=True, estado_sat="Vigente", estatus_cancelacion_sat="Solicitud Rechazada"
            )

    monkeypatch.setattr(
        consultar_estatus_cancelacion, "get_timbrado_egrid", lambda: _PortRechazo()
    )
    resultado = consultar_estatus_cancelacion.ejecutar(db)
    assert resultado.procesados == 1

    db.expire_all()
    factura = db.get(FacturaCliente, uuid.UUID(factura_id))
    assert factura is not None
    assert factura.estado_facturacion == EstadoFacturacion.TIMBRADA.value
    assert factura.ultimo_error_cancelacion


def test_job_cancelacion_guarda_motivo_de_error_de_red_en_ultimo_error_cancelacion(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mismo bug/fix que `consultar_estatus_timbrado.py` (petición del usuario,
    2026-12-20): un error técnico/de red al consultar el estatus de cancelación debe
    quedar visible en la propia factura (`ultimo_error_cancelacion`), no solo en la
    bitácora interna del job — sin cambiar el estado, el job lo sigue reintentando."""
    factura_id = _crear_y_enviar_a_egrid(client, db, cat, "FMEX-5009")
    consultar_estatus_timbrado.ejecutar(db)
    db.expire_all()

    client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/cancelar",
        json={"motivo": "Cancelación de prueba."},
        headers=_hdr("facturacion"),
    )

    class _PortCaido:
        def consultar_estatus_cancelacion(
            self, datos: object
        ) -> ResultadoConsultaEstatusCancelacion:
            return ResultadoConsultaEstatusCancelacion(
                ok=False,
                motivo="El servicio no está disponible en este momento",
            )

    monkeypatch.setattr(consultar_estatus_cancelacion, "get_timbrado_egrid", lambda: _PortCaido())
    resultado = consultar_estatus_cancelacion.ejecutar(db)
    assert resultado.fallidos == 1

    db.expire_all()
    factura = db.get(FacturaCliente, uuid.UUID(factura_id))
    assert factura is not None
    assert factura.estado_facturacion == "pendiente_cancelado_pac"
    assert (
        factura.ultimo_error_cancelacion
        == "El servicio no está disponible en este momento"
    )

    log = db.query(LogErrorIntegracion).one()
    assert log.operacion == "consultar_estatus_cancelacion"
    assert log.entidad_tipo == "factura_cliente"
    assert log.documento == "FMEX-5009"
    assert log.origen == "job"
    assert log.job_nombre == consultar_estatus_cancelacion.NOMBRE


def test_cancelar_timbrada_rechazo_logico_de_cancelarcfdi_muestra_clave_y_descripcion(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rechazo LÓGICO al pedir la cancelación en sí (`CancelarCFDI`, no la consulta de
    estatus después) — petición del usuario, 2026-12-17: el mensaje debe traer el
    CÓDIGO y la descripción tal cual los regresa EGRID (ej. "205: Folio Fiscal No
    Existente"), no solo la descripción a secas. La factura NO debe cambiar de
    estado (se queda `timbrada`, nunca pasa a `pendiente_cancelado_pac`)."""
    factura_id = _crear_y_enviar_a_egrid(client, db, cat, "FMEX-5004")
    consultar_estatus_timbrado.ejecutar(db)
    db.expire_all()

    monkeypatch.setattr(
        TimbradoExportEgridMock,
        "cancelar",
        lambda self, datos: ResultadoCancelacionCfdi(
            ok=False, clave="205", descripcion="Folio Fiscal No Existente"
        ),
    )
    r = client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/cancelar",
        json={"motivo": "Cancelación de prueba."},
        headers=_hdr("facturacion"),
    )
    assert r.status_code == 409, r.text
    assert r.json()["error"]["mensaje"] == (
        "EGRID rechazó la cancelación: 205: Folio Fiscal No Existente"
    )
    assert r.json()["error"]["detalles"]["clave"] == "205"

    db.expire_all()
    factura = db.get(FacturaCliente, uuid.UUID(factura_id))
    assert factura is not None
    assert factura.estado_facturacion == EstadoFacturacion.TIMBRADA.value
    assert factura.ultimo_error_cancelacion == "205: Folio Fiscal No Existente"

    # Bitácora de errores de integración (petición del usuario, 2026-12-20): este
    # rechazo vino de una acción interactiva (botón "Cancelar"), no de un job.
    log = db.query(LogErrorIntegracion).one()
    assert log.operacion == "cancelar"
    assert log.entidad_tipo == "factura_cliente"
    assert log.documento == "FMEX-5004"
    assert log.mensaje == "205: Folio Fiscal No Existente"
    assert log.detalle_tecnico == "Folio Fiscal No Existente"
    assert log.origen == "interactivo"
    assert log.job_nombre is None
    assert log.usuario_id is not None


# ── candado anti-duplicado ───────────────────────────────────────────────────────
def test_candado_job_bloquea_una_segunda_corrida_concurrente(db: Session) -> None:
    with candado_job(db, "job-de-prueba"):
        with pytest.raises(JobOcupadoError):
            with candado_job(db, "job-de-prueba"):
                pass
    # liberado al salir del `with`: una tercera corrida ya no choca.
    with candado_job(db, "job-de-prueba"):
        pass
    assert db.query(JobLock).count() == 0


def test_candado_vencido_se_puede_retomar(db: Session) -> None:
    from datetime import datetime, timedelta

    db.add(
        JobLock(
            job_nombre="job-viejo",
            tomado_en=datetime.now() - timedelta(hours=2),
            vence_en=datetime.now() - timedelta(hours=1),
        )
    )
    db.commit()
    with candado_job(db, "job-viejo"):
        pass  # no lanza JobOcupadoError: el candado ya había vencido


# ── run.ejecutar_job (CLI) ────────────────────────────────────────────────────────
def test_ejecutar_job_registra_bitacora(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.jobs import run as run_module

    monkeypatch.setattr(run_module, "get_sessionmaker", lambda: lambda: db)
    codigo = ejecutar_job(consultar_estatus_timbrado.NOMBRE)
    assert codigo == 0

    bitacora = db.query(JobEjecucion).one()
    assert bitacora.job_nombre == consultar_estatus_timbrado.NOMBRE
    assert bitacora.fin is not None
    assert bitacora.procesados == 0
    assert db.query(JobLock).count() == 0  # liberado al terminar


def test_ejecutar_job_nombre_desconocido_regresa_2(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.jobs import run as run_module

    monkeypatch.setattr(run_module, "get_sessionmaker", lambda: lambda: db)
    assert ejecutar_job("no-existe") == 2


# ── EGRID caído al mandar "Timbrar" (petición del usuario, 2026-12-16) ───────────────
def test_timbrar_via_egrid_si_egrid_esta_caido_no_truena_y_deja_ir_manual(
    client: TestClient, db: Session, cat: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Simula que `enviar()` regresa `ok=False` (EGRID caído/sin responder, mismo
    resultado que ya produce `adapter_real.py` tras agotar reintentos) — el endpoint
    debe responder 409 LIMPIO (nunca 500), dejar la factura en `preparada` con
    `ultimo_error_timbrado`, y el flujo manual debe seguir disponible sin fricción
    (apagar el check y usar 'Marcar enviada a timbrado')."""
    monkeypatch.setattr(
        TimbradoExportEgridMock,
        "enviar",
        lambda self, datos: ResultadoEnvioCfdi(
            ok=False, motivo="El servicio no está disponible en este momento"
        ),
    )
    factura_id = _crear_factura_preparada(client, db, cat, "FMEX-5201")

    r = client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/timbrar-egrid", headers=_hdr("facturacion")
    )
    assert r.status_code == 409, r.text
    assert "El servicio no está disponible en este momento" in r.json()["error"]["mensaje"]

    r_get = client.get(f"/api/v1/facturacion/clientes/{factura_id}", headers=_hdr("facturacion"))
    assert r_get.json()["estado_facturacion"] == "preparada"
    assert r_get.json()["ultimo_error_timbrado"] == "El servicio no está disponible en este momento"

    # El flujo manual sigue disponible de inmediato: apagar el check y mandar manual.
    r_put = client.put(
        f"/api/v1/facturacion/clientes/{factura_id}",
        json={"facturado_en_sistema_externo": True},
        headers=_hdr("facturacion"),
    )
    assert r_put.status_code == 200, r_put.text
    r_manual = client.post(
        f"/api/v1/facturacion/clientes/{factura_id}/enviar-a-timbrado", headers=_hdr("facturacion")
    )
    assert r_manual.status_code == 200, r_manual.text
    assert r_manual.json()["estado_facturacion"] == "enviada_a_timbrado"
