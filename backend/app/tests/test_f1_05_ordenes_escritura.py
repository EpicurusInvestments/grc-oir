"""Pruebas F1-05 · Escritura y lógica de negocio de Órdenes (SQLite).

Cubre lo que se movió del reducer de React al backend real: alta/edición de
OrdenCliente (cálculos, folio, checklist de Vo.Bo., comisiones snapshot auditadas),
el canal sensible de comisiones (Dirección/Admin únicamente), asignación de
OrdenEstacion (herencia de la OC, % OIR calculado, validaciones de tarifa/balance),
el avance 2.1→2.2→2.3 (generación automática de Verificacion/Incidencia, cascada de
estatus OE→OC) y el cierre de la OC (precondiciones, backfill de comisiones).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import date, time, timedelta
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.audit import LogCambioParametro
from app.core.db import Base, get_db
from app.core.errors import DomainError, NotFoundError, PermissionDeniedError, StateTransitionError
from app.core.security import Area, CurrentUser
from app.modules.catalogos.afiliado import Afiliado
from app.modules.catalogos.agencia import Agencia
from app.modules.catalogos.anunciante import Anunciante, Marca
from app.modules.catalogos.categoria import Categoria
from app.modules.catalogos.contrato import Contrato
from app.modules.catalogos.empresa_facturadora import EmpresaFacturadora
from app.modules.catalogos.estacion import Estacion
from app.modules.catalogos.plaza import Plaza
from app.modules.catalogos.tarifa import TarifaPlaza
from app.modules.catalogos.vendedor import Vendedor
from app.modules.ordenes.incidencia import Incidencia, ResolucionIncidencia
from app.modules.ordenes.orden_cliente import (
    EstatusOrden,
    OrdenCliente,
    OrdenClienteCerrarIn,
    OrdenClienteComisionesUpdate,
    OrdenClienteCreate,
    OrdenClienteRepository,
    OrdenClienteService,
    OrdenClienteUpdate,
)
from app.modules.ordenes.orden_estacion import (
    EstatusOrdenEstacion,
    OrdenEstacion,
    OrdenEstacionCreate,
    OrdenEstacionDiaCreate,
    OrdenEstacionDiaProgramadoIn,
    OrdenEstacionDiaRealIn,
    OrdenEstacionProgramadosIn,
    OrdenEstacionRealesIn,
    OrdenEstacionRepository,
    OrdenEstacionService,
    OrdenEstacionUpdate,
)
from app.modules.ordenes.router import router as ordenes_router
from app.modules.ordenes.verificacion import Verificacion
from app.modules.usuarios.models import Usuario

# Un solo usuario real (`dev.admin`, el único sembrado en cualquier entorno — nunca
# personas de demo adicionales) en las 4 áreas: `área` viaja en un header INDEPENDIENTE
# de `username` (`core/security.py::get_current_user`), así que basta con variar `area`
# para probar el RBAC por área sin necesitar un `Usuario` distinto por persona.
VENTAS = CurrentUser(username="dev.admin", area=Area.VENTAS, ip="127.0.0.1")
DIRECCION = CurrentUser(username="dev.admin", area=Area.DIRECCION, ip="127.0.0.1")
ADMIN = CurrentUser(username="dev.admin", area=Area.ADMIN, ip="127.0.0.1")
NOMINAS = CurrentUser(username="dev.admin", area=Area.NOMINAS, ip="127.0.0.1")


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
    ids: dict[str, uuid.UUID] = {}
    for username, area in [
        ("dev.admin", "admin"),
    ]:
        uid = uuid.uuid4()
        db.add(
            Usuario(usuario_id=uid, nombre_usuario=username, email=f"{username}@x.com", area=area)
        )
        ids[f"usuario:{username}"] = uid

    plaza_id = uuid.uuid4()
    db.add(Plaza(plaza_id=plaza_id, nombre_plaza="CDMX"))
    ids["plaza"] = plaza_id

    afiliado_id = uuid.uuid4()
    db.add(
        Afiliado(
            afiliado_id=afiliado_id,
            nombre_afiliado="Afiliado Uno",
            razon_social_afiliado="Afiliado Uno SA de CV",
            rfc_afiliado="AUN900101AB1",
        )
    )
    ids["afiliado"] = afiliado_id

    estacion_id = uuid.uuid4()
    db.add(
        Estacion(
            estacion_id=estacion_id,
            afiliado_id=afiliado_id,
            plaza_id=plaza_id,
            nombre_estacion="XHTEST-FM",
            tipo_senal="fm",
        )
    )
    ids["estacion"] = estacion_id

    empresa_id = uuid.uuid4()
    db.add(
        EmpresaFacturadora(
            empresa_facturadora_id=empresa_id, nombre_empresa="OIR Test", rfc_empresa="OTE900101AB1"
        )
    )
    ids["empresa"] = empresa_id

    vendedor_id = uuid.uuid4()
    db.add(
        Vendedor(
            vendedor_id=vendedor_id,
            nombre_vendedor="Vendedor Uno",
            porcentaje_comision_default=Decimal("4.00"),
        )
    )
    ids["vendedor"] = vendedor_id

    agencia_id = uuid.uuid4()
    db.add(
        Agencia(
            agencia_id=agencia_id,
            nombre_agencia="Agencia Uno",
            rfc_agencia="AGU900101AB1",
            porcentaje_comision_agencia_default=Decimal("15.00"),
        )
    )
    ids["agencia"] = agencia_id

    anunciante_id = uuid.uuid4()
    db.add(
        Anunciante(
            anunciante_id=anunciante_id,
            agencia_id=agencia_id,
            nombre_comercial="Anunciante Uno",
            nombre_fiscal="Anunciante Uno SA de CV",
            rfc_anunciante="ANU900101AB1",
            dias_credito_default=30,
        )
    )
    ids["anunciante"] = anunciante_id

    otro_id = uuid.uuid4()
    db.add(
        Anunciante(
            anunciante_id=otro_id,
            agencia_id=None,
            nombre_comercial="Otro Anunciante",
            nombre_fiscal="Otro Anunciante SA de CV",
            rfc_anunciante="OTR900101AB1",
            dias_credito_default=30,
        )
    )
    ids["otro_anunciante"] = otro_id

    contrato_id = uuid.uuid4()
    db.add(
        Contrato(
            contrato_id=contrato_id,
            anunciante_id=anunciante_id,
            numero_contrato="CT-001",
            nombre_contrato="Contrato Uno",
            fecha_inicio_contrato=date(2025, 1, 1),
            fecha_fin_contrato=date(2025, 12, 31),
            estado_contrato="vigente",
        )
    )
    ids["contrato"] = contrato_id

    marca_id = uuid.uuid4()
    db.add(Marca(marca_id=marca_id, anunciante_id=anunciante_id, nombre_marca="Marca Uno"))
    ids["marca"] = marca_id

    categoria_id = uuid.uuid4()
    db.add(Categoria(categoria_id=categoria_id, nombre_categoria="Categoria Uno"))
    ids["categoria"] = categoria_id

    db.commit()
    return ids


@pytest.fixture
def oc_svc(db: Session) -> OrdenClienteService:
    repo = OrdenClienteRepository(db, OrdenCliente, search_columns=[OrdenCliente.folio_orden])
    return OrdenClienteService(repo)


@pytest.fixture
def oe_svc(db: Session) -> OrdenEstacionService:
    repo = OrdenEstacionRepository(
        db, OrdenEstacion, search_columns=[OrdenEstacion.folio_orden_estacion]
    )
    return OrdenEstacionService(repo)


def _oc_payload(cat: dict[str, uuid.UUID], **overrides: object) -> OrdenClienteCreate:
    base: dict[str, object] = dict(
        numero_orden_cliente="NUM-001",
        fecha_venta=date(2026, 1, 10),
        empresa_facturadora_id=cat["empresa"],
        vendedor_principal_id=cat["vendedor"],
        anunciante_id=cat["anunciante"],
        agencia_id=cat["agencia"],
        contrato_id=cat["contrato"],
        marca_id=cat["marca"],
        categoria_id=cat["categoria"],
        producto="Producto de prueba",
        # Relativas a hoy (no fijas): OrdenClienteCreate rechaza fecha_inicio_campania pasada.
        fecha_inicio_campania=date.today() + timedelta(days=30),
        fecha_fin_campania=date.today() + timedelta(days=57),
        producto_tarifa="spot",  # ADR-168: obligatorio desde ahora
        duracion_spot="30s",
        precio_unitario=Decimal("1000.00"),
        total_spots=100,
    )
    base.update(overrides)
    return OrdenClienteCreate(**base)


# ── Alta de OrdenCliente ──────────────────────────────────────────────────────
def test_crear_oc_calcula_totales_y_folio(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): `subtotal`/
    # `iva`/`total`/`total_spots` ya NO se capturan al crear la OC — son un rollup de
    # sus `OrdenEstacion` hijas (ver `recalcular_rollup_oc`), y una OC recién creada
    # todavía no tiene ninguna. El rollup con OE real se cubre en
    # `test_crear_oe_hace_rollup_de_tarifa_venta_en_la_oc` (sección Tarifa de Venta).
    assert oc.subtotal == Decimal("0.00")
    assert oc.iva == Decimal("0.00")
    assert oc.total == Decimal("0.00")
    assert oc.total_spots == 0
    assert oc.anio_venta == 2026
    assert oc.mes_venta == 1
    assert oc.total_dias_campania == 28
    assert oc.estatus_orden == EstatusOrden.CAPTURADA  # ADR-100: sin Vo.Bo., directo aquí
    # ADR-237: formato nuevo; ADR-254: piso en 0; ADR-275: sin ceros a la izquierda
    assert oc.folio_orden == "OS-2026-01-1"


def test_siguiente_folio_sigue_contando_los_folios_en_formato_viejo(
    db: Session, oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    """ADR-237 (petición del usuario): el consecutivo es GLOBAL y las órdenes viejas
    (`OC-AAAA-####`) NO se regeneran — si el escaneo solo reconociera el formato nuevo,
    el consecutivo se reiniciaría de golpe en vez de seguir donde iba."""
    vieja = oc_svc.create(_oc_payload(cat), VENTAS)
    vieja_db = db.get(OrdenCliente, vieja.orden_id)
    vieja_db.folio_orden = "OC-2026-0099"
    db.commit()

    nueva = oc_svc.create(_oc_payload(cat), VENTAS)
    assert nueva.folio_orden == "OS-2026-01-100"  # ADR-275: sin ceros a la izquierda


# ── ADR-167/168: producto_tarifa/duracion_spot texto libre ───────────────────────
def test_crear_oc_sin_producto_tarifa_rechazado(
    cat: dict[str, uuid.UUID],
) -> None:
    """ADR-168 (petición del usuario): `producto_tarifa` es OBLIGATORIO al crear —
    a diferencia de `duracion_spot`, que sí se puede omitir por completo (p.ej. un
    producto como Mención, cuyo catálogo solo tiene "sin resultado")."""
    with pytest.raises(ValidationError):
        _oc_payload(cat, producto_tarifa=None)


def test_crear_oc_sin_duracion_spot(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat, duracion_spot=None), VENTAS)
    assert oc.duracion_spot is None


def test_crear_oc_acepta_producto_tarifa_y_duracion_texto_libre(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(
        _oc_payload(cat, producto_tarifa="Jingle promocional", duracion_spot="15"), VENTAS
    )
    assert oc.producto_tarifa == "Jingle promocional"
    assert oc.duracion_spot == "15"


def test_crear_oc_acepta_duracion_sin_resultado(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    """A diferencia de Tarifa (que la rechaza, ADR-166), OrdenCliente SÍ acepta el
    literal "sin resultado" como `duracion_spot` — aquí nunca se bloquea el guardado."""
    oc = oc_svc.create(
        _oc_payload(cat, producto_tarifa="Mención", duracion_spot="sin resultado"), VENTAS
    )
    assert oc.duracion_spot == "sin resultado"


def test_crear_oc_folio_correlativo(oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]) -> None:
    primera = oc_svc.create(_oc_payload(cat), VENTAS)
    segunda = oc_svc.create(_oc_payload(cat, numero_orden_cliente="NUM-002"), VENTAS)
    n1 = int(primera.folio_orden.rsplit("-", 1)[1])
    n2 = int(segunda.folio_orden.rsplit("-", 1)[1])
    assert n2 == n1 + 1


def test_crear_oc_fk_inexistente_404(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    with pytest.raises(NotFoundError):
        oc_svc.create(_oc_payload(cat, anunciante_id=uuid.uuid4()), VENTAS)


def test_crear_oc_rechaza_fecha_inicio_pasada(cat: dict[str, uuid.UUID]) -> None:
    # ADR-261: la validación compara contra "hoy" en hora de México, no la del proceso
    # que corre la prueba (en CI, UTC) — con solo 1 día de margen, esta prueba podía
    # fallar en la madrugada UTC (ahí "ayer en UTC" todavía es "hoy" en México). 2 días
    # de margen la deja inequívocamente pasada sin importar en qué huso corra el runner.
    with pytest.raises(ValidationError):
        _oc_payload(
            cat,
            fecha_inicio_campania=date.today() - timedelta(days=2),
            fecha_fin_campania=date.today() + timedelta(days=10),
        )


# ADR-261 (corrige un bug real, petición del usuario con captura): la regla de "fecha
# pasada" usaba `date.today()`, que depende de la zona horaria del SERVIDOR (en el
# contenedor, UTC) — un usuario en México (UTC-6) sigue en "hoy" entre las 18:00 y las
# 23:59 hora de CDMX, mientras el servidor ya marca el día SIGUIENTE en UTC. Reportado
# con una captura real: orden enviada a las 18:43 hora de CDMX (00:43 UTC del día
# siguiente) con `fecha_inicio_campania` = HOY (hora de México) rechazada como "pasada".
def test_crear_oc_fecha_inicio_hoy_no_se_rechaza_si_el_servidor_ya_marca_manana_en_utc(
    cat: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC
    from datetime import datetime as _datetime_real

    from app.modules.ordenes import orden_cliente as orden_cliente_mod

    # 18:43 hora de Ciudad de México del 11-nov == 00:43 UTC del 12-nov (el caso real).
    instante_utc = _datetime_real(2026, 11, 12, 0, 43, tzinfo=UTC)

    class _DatetimeFalso(_datetime_real):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return instante_utc.astimezone(tz) if tz else instante_utc

    monkeypatch.setattr(orden_cliente_mod, "datetime", _DatetimeFalso)

    # Con el bug (usando `date.today()`, que en el servidor caería en UTC), "hoy" sería
    # 2026-11-12 y esta fecha (2026-11-11, "hoy" en México) se hubiera rechazado.
    oc = _oc_payload(
        cat,
        fecha_inicio_campania=date(2026, 11, 11),
        fecha_fin_campania=date(2026, 11, 15),
    )
    assert oc.fecha_inicio_campania == date(2026, 11, 11)

    # Control: la zona horaria de México sí sigue rechazando una fecha genuinamente
    # pasada (ayer en México, no solo en UTC).
    with pytest.raises(ValidationError):
        _oc_payload(
            cat,
            fecha_inicio_campania=date(2026, 11, 10),
            fecha_fin_campania=date(2026, 11, 15),
        )


def test_crear_oc_contrato_de_otro_anunciante_400(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    with pytest.raises(DomainError):
        oc_svc.create(_oc_payload(cat, anunciante_id=cat["otro_anunciante"]), VENTAS)


# ADR-263 (petición del usuario, con captura): el mismo vendedor no puede quedar como
# principal Y secundario a la vez — antes el frontend lo permitía sin filtrar el select.
def test_crear_oc_rechaza_mismo_vendedor_principal_y_secundario(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    with pytest.raises(DomainError):
        oc_svc.create(
            _oc_payload(cat, vendedor_secundario_id=cat["vendedor"]), VENTAS
        )


def test_editar_oc_rechaza_mismo_vendedor_principal_y_secundario(
    db: Session, oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    otro_vendedor_id = uuid.uuid4()
    db.add(
        Vendedor(
            vendedor_id=otro_vendedor_id,
            nombre_vendedor="Vendedor Dos",
            porcentaje_comision_default=Decimal("4.00"),
        )
    )
    db.commit()

    oc = oc_svc.create(
        _oc_payload(cat, vendedor_secundario_id=otro_vendedor_id), VENTAS
    )
    with pytest.raises(DomainError):
        oc_svc.update(
            oc.orden_id,
            OrdenClienteUpdate(vendedor_principal_id=otro_vendedor_id),
            VENTAS,
        )


# ── Bug corregido (petición del usuario, con captura): no se puede facturar a la
# agencia sin haber seleccionado una ─────────────────────────────────────────
def test_crear_oc_factura_a_la_agencia_sin_agencia_400(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    with pytest.raises(DomainError):
        oc_svc.create(
            _oc_payload(cat, agencia_id=None, afiliado_factura_directo_al_cliente=True),
            VENTAS,
        )


def test_crear_oc_factura_a_la_agencia_con_agencia_ok(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(
        _oc_payload(cat, afiliado_factura_directo_al_cliente=True), VENTAS
    )
    assert oc.afiliado_factura_directo_al_cliente is True
    assert oc.agencia_id == cat["agencia"]


def test_editar_oc_quitar_agencia_mientras_factura_a_la_agencia_400(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(
        _oc_payload(cat, afiliado_factura_directo_al_cliente=True), VENTAS
    )
    with pytest.raises(DomainError):
        oc_svc.update(oc.orden_id, OrdenClienteUpdate(agencia_id=None), VENTAS)


# ── Bug corregido (petición del usuario, con captura): sin agencia elegida no debe
# quedar un % de comisión de agencia capturado (estado inconsistente) ─────────────
def test_crear_oc_rechaza_comision_agencia_sin_agencia(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    with pytest.raises(DomainError):
        oc_svc.create(
            _oc_payload(
                cat, agencia_id=None, porcentaje_comision_agencia_snap=Decimal("10.00")
            ),
            VENTAS,
        )


def test_editar_oc_quitar_agencia_con_comision_ya_capturada_400(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    # 15.00 == el default del catálogo de `cat["agencia"]`: no diverge, no exige motivo.
    oc = oc_svc.create(
        _oc_payload(cat, porcentaje_comision_agencia_snap=Decimal("15.00")), VENTAS
    )
    with pytest.raises(DomainError):
        oc_svc.update(oc.orden_id, OrdenClienteUpdate(agencia_id=None), VENTAS)


def test_comisiones_rechaza_porcentaje_agencia_si_la_orden_no_tiene_agencia(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat, agencia_id=None), VENTAS)
    with pytest.raises(DomainError):
        oc_svc.actualizar_comisiones(
            oc.orden_id,
            OrdenClienteComisionesUpdate(
                porcentaje_comision_agencia_snap=Decimal("10.00"),
                motivo_cambio="intento inválido",
            ),
            DIRECCION,
        )


def test_crear_oc_comision_auditada_sin_motivo_si_coincide_con_el_catalogo(
    db: Session, oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    """ADR-249 (reversa puntual de ADR-029 para el caso de divergencia, ver el test de
    abajo): capturar un % IGUAL al sugerido del catálogo (`cat["vendedor"]` default
    4.00) sigue sin pedir motivo — ADR-029 original intacto para este caso."""
    oc = oc_svc.create(
        _oc_payload(cat, porcentaje_comision_vendedor_principal_snap=Decimal("4.00")), VENTAS
    )
    logs = db.scalars(
        select(LogCambioParametro).where(LogCambioParametro.entidad_id == str(oc.orden_id))
    ).all()
    assert len(logs) == 1
    assert logs[0].valor_anterior is None
    assert logs[0].valor_nuevo == "4.00"
    assert logs[0].motivo_cambio is None


# ADR-249 (petición del usuario): "también debe aplicar cuando es una nueva orden" — en
# alta, el motivo se exige si el % capturado diverge del sugerido del catálogo (mismo
# criterio que el badge "sobrescrito" del frontend), aunque sea la primera vez que se
# captura (no hay valor previo guardado contra qué comparar).
def test_crear_oc_rechaza_comision_que_diverge_del_catalogo_sin_motivo(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    with pytest.raises(DomainError):
        oc_svc.create(
            _oc_payload(cat, porcentaje_comision_vendedor_principal_snap=Decimal("5.00")), VENTAS
        )


def test_crear_oc_acepta_comision_que_diverge_del_catalogo_con_motivo(
    db: Session, oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(
        _oc_payload(
            cat,
            porcentaje_comision_vendedor_principal_snap=Decimal("5.00"),
            motivo_cambio_comision="Negociación comercial con el cliente",
        ),
        VENTAS,
    )
    logs = db.scalars(
        select(LogCambioParametro).where(LogCambioParametro.entidad_id == str(oc.orden_id))
    ).all()
    assert len(logs) == 1
    assert logs[0].valor_nuevo == "5.00"
    assert logs[0].motivo_cambio == "Negociación comercial con el cliente"


def test_crear_oc_con_dos_comisiones_divergentes_un_solo_motivo_cubre_las_dos(
    db: Session, oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    """Petición del usuario (probando en vivo, con captura): modificar vendedor
    principal Y agencia a la vez — un solo motivo compartido debe bastar para ambas,
    mismo criterio que ya usa la edición."""
    oc = oc_svc.create(
        _oc_payload(
            cat,
            porcentaje_comision_vendedor_principal_snap=Decimal("9.00"),  # catálogo: 4.00
            porcentaje_comision_agencia_snap=Decimal("20.00"),  # catálogo: 15.00
            motivo_cambio_comision="Negociación comercial distinta al % default del catálogo",
        ),
        VENTAS,
    )
    logs = db.scalars(
        select(LogCambioParametro).where(LogCambioParametro.entidad_id == str(oc.orden_id))
    ).all()
    campos = {log.campo: log for log in logs}
    assert set(campos) == {
        "porcentaje_comision_vendedor_principal_snap",
        "porcentaje_comision_agencia_snap",
    }
    assert campos["porcentaje_comision_vendedor_principal_snap"].valor_nuevo == "9.00"
    assert campos["porcentaje_comision_agencia_snap"].valor_nuevo == "20.00"
    for log in logs:
        assert log.motivo_cambio == "Negociación comercial distinta al % default del catálogo"


# ── Sin checklist de Vo.Bo. (ADR-100) ─────────────────────────────────────────
def test_crear_oc_pasa_directo_a_capturada(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    assert oc.estatus_orden == EstatusOrden.CAPTURADA


# ── Edición normal ────────────────────────────────────────────────────────────
# Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): las pruebas de
# cálculo de tarifa/spots bonificables/subtotal/IVA/total sobre OrdenCliente
# (`test_editar_oc_recalcula_totales`, `test_crear_oc_con_spots_bonificables_
# calcula_sobre_lo_facturable`, `test_crear_oc_spots_bonificables_excede_total_400`,
# `test_crear_oc_spots_bonificables_excede_total_por_edicion_400`,
# `test_editar_oc_recalcula_solo_al_cambiar_spots_bonificables`) se quitan: esos campos
# ya no se capturan/editan en OrdenCliente — ahora viven en OrdenEstacion (sección
# "Tarifa de Venta por Estación" más abajo), donde está la cobertura equivalente.


def test_editar_oc_con_campania_ya_pasada_no_se_bloquea(
    db: Session, oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    """La regla de 'fecha_inicio_campania no puede ser pasada' solo aplica si el valor
    REALMENTE cambia (ver `_pre_update`): una orden ya en curso, cuya campaña por
    definición ya empezó, debe poder seguir editándose (aquí, otro campo) sin que el
    simple paso del calendario la bloquee."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    obj = db.get(OrdenCliente, oc.orden_id)
    assert obj is not None
    obj.fecha_inicio_campania = date.today() - timedelta(days=5)
    obj.fecha_fin_campania = date.today() + timedelta(days=5)
    db.commit()

    editada = oc_svc.update(
        oc.orden_id, OrdenClienteUpdate(numero_orden_cliente="PO-OTRO"), VENTAS
    )
    assert editada.numero_orden_cliente == "PO-OTRO"


def test_editar_oc_rechaza_cambiar_fecha_inicio_a_pasada(
    db: Session, oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    """A diferencia del caso anterior, aquí sí se intenta CAMBIAR fecha_inicio_campania
    a un valor nuevo — ese nuevo valor no puede ser una fecha pasada."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    # ADR-261: ver el comentario de `test_crear_oc_rechaza_fecha_inicio_pasada` — 2 días
    # de margen, no 1, para que la prueba no dependa de la hora/huso del runner.
    with pytest.raises(DomainError):
        oc_svc.update(
            oc.orden_id,
            OrdenClienteUpdate(fecha_inicio_campania=date.today() - timedelta(days=2)),
            VENTAS,
        )


def test_editar_oc_permite_cambiar_fecha_inicio_a_futura(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    nueva_fecha = date.today() + timedelta(days=45)
    editada = oc_svc.update(
        oc.orden_id,
        OrdenClienteUpdate(
            fecha_inicio_campania=nueva_fecha, motivo_cambio_fecha="Se redujo el periodo"
        ),
        VENTAS,
    )
    assert editada.fecha_inicio_campania == nueva_fecha


def test_editar_oc_amplia_rango_libremente_aunque_haya_dias_de_oe(
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """Ampliar el rango de campaña NUNCA rompe nada: todo día ya capturado seguía
    cabiendo, así que no se valida contra las OE hijas."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)  # días en hoy+32 y hoy+39

    editada = oc_svc.update(
        oc.orden_id,
        OrdenClienteUpdate(
            fecha_inicio_campania=date.today() + timedelta(days=20),
            fecha_fin_campania=date.today() + timedelta(days=70),
            motivo_cambio_fecha="Se redujo el periodo",
        ),
        VENTAS,
    )
    assert editada.fecha_fin_campania == date.today() + timedelta(days=70)


def test_editar_oc_angosta_rango_sin_tocar_dias_de_oe_se_permite(
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """Angostar es válido en tanto ningún día ya capturado quede fuera del nuevo rango."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)  # días en hoy+32 y hoy+39

    editada = oc_svc.update(
        oc.orden_id,
        OrdenClienteUpdate(
            fecha_inicio_campania=date.today() + timedelta(days=31),
            fecha_fin_campania=date.today() + timedelta(days=45),
            motivo_cambio_fecha="Se cancelaron spots",
        ),
        VENTAS,
    )
    assert editada.fecha_inicio_campania == date.today() + timedelta(days=31)


def test_editar_oc_angosta_fecha_fin_dejando_fuera_un_dia_de_oe_400(
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)  # días en hoy+32 y hoy+39

    with pytest.raises(DomainError):
        oc_svc.update(
            oc.orden_id,
            # Deja fuera el día de hoy+39.
            OrdenClienteUpdate(fecha_fin_campania=date.today() + timedelta(days=35)),
            VENTAS,
        )


def test_editar_oc_angosta_fecha_inicio_dejando_fuera_un_dia_de_oe_400(
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)  # días en hoy+32 y hoy+39

    with pytest.raises(DomainError):
        oc_svc.update(
            oc.orden_id,
            # Deja fuera el día de hoy+32.
            OrdenClienteUpdate(fecha_inicio_campania=date.today() + timedelta(days=33)),
            VENTAS,
        )


# ── ADR-180 — motivo obligatorio + auditoría al cambiar fechas de campaña ────────
def test_editar_oc_cambia_fecha_sin_motivo_rechazada(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    with pytest.raises(DomainError):
        oc_svc.update(
            oc.orden_id,
            OrdenClienteUpdate(fecha_inicio_campania=date.today() + timedelta(days=45)),
            VENTAS,
        )


def test_editar_oc_mismas_fechas_no_exige_motivo_ni_audita(
    db: Session, oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    """El front siempre reenvía las fechas tal cual (aunque no las toque) — si el valor
    no cambia de verdad, no debe pedir motivo ni dejar rastro en la bitácora."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    editada = oc_svc.update(
        oc.orden_id,
        OrdenClienteUpdate(
            fecha_inicio_campania=oc.fecha_inicio_campania,
            fecha_fin_campania=oc.fecha_fin_campania,
        ),
        VENTAS,
    )
    assert editada.fecha_inicio_campania == oc.fecha_inicio_campania
    logs = db.scalars(
        select(LogCambioParametro).where(
            LogCambioParametro.entidad == "OrdenCliente",
            LogCambioParametro.entidad_id == str(oc.orden_id),
            LogCambioParametro.campo.in_(["fecha_inicio_campania", "fecha_fin_campania"]),
        )
    ).all()
    assert logs == []


def test_editar_oc_cambia_una_fecha_con_motivo_audita_solo_esa(
    db: Session, oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    nueva_fecha = date.today() + timedelta(days=45)
    oc_svc.update(
        oc.orden_id,
        OrdenClienteUpdate(
            fecha_inicio_campania=nueva_fecha,
            motivo_cambio_fecha="Se cancelaron spots",
        ),
        VENTAS,
    )
    logs = db.scalars(
        select(LogCambioParametro).where(
            LogCambioParametro.entidad == "OrdenCliente",
            LogCambioParametro.entidad_id == str(oc.orden_id),
            LogCambioParametro.campo.in_(["fecha_inicio_campania", "fecha_fin_campania"]),
        )
    ).all()
    assert len(logs) == 1
    assert logs[0].campo == "fecha_inicio_campania"
    assert logs[0].valor_anterior == str(oc.fecha_inicio_campania)
    assert logs[0].valor_nuevo == str(nueva_fecha)
    assert logs[0].motivo_cambio == "Se cancelaron spots"


def test_editar_oc_cambia_ambas_fechas_con_motivo_audita_las_dos(
    db: Session, oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    nueva_inicio = date.today() + timedelta(days=20)
    nueva_fin = date.today() + timedelta(days=70)
    oc_svc.update(
        oc.orden_id,
        OrdenClienteUpdate(
            fecha_inicio_campania=nueva_inicio,
            fecha_fin_campania=nueva_fin,
            motivo_cambio_fecha="Se redujo el periodo",
        ),
        VENTAS,
    )
    logs = db.scalars(
        select(LogCambioParametro).where(
            LogCambioParametro.entidad == "OrdenCliente",
            LogCambioParametro.entidad_id == str(oc.orden_id),
            LogCambioParametro.campo.in_(["fecha_inicio_campania", "fecha_fin_campania"]),
        )
    ).all()
    assert {log.campo for log in logs} == {"fecha_inicio_campania", "fecha_fin_campania"}
    assert all(log.motivo_cambio == "Se redujo el periodo" for log in logs)


def test_editar_oc_sin_tocar_fechas_no_exige_motivo(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    editada = oc_svc.update(
        oc.orden_id, OrdenClienteUpdate(numero_orden_cliente="PO-OTRO"), VENTAS
    )
    assert editada.numero_orden_cliente == "PO-OTRO"


def test_editar_oc_congelada_409(
    db: Session, oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    obj = db.get(OrdenCliente, oc.orden_id)
    assert obj is not None
    obj.estatus_orden = EstatusOrden.ORDEN_CERRADA.value
    db.commit()
    with pytest.raises(StateTransitionError):
        oc_svc.update(oc.orden_id, OrdenClienteUpdate(numero_orden_cliente="X"), VENTAS)


# ── Comisiones (canal dedicado) ───────────────────────────────────────────────
def test_comisiones_ventas_403(oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    with pytest.raises(PermissionDeniedError):
        oc_svc.actualizar_comisiones(
            oc.orden_id,
            OrdenClienteComisionesUpdate(
                porcentaje_comision_vendedor_principal_snap=Decimal("6.00"),
                motivo_cambio="ajuste",
            ),
            VENTAS,
        )


def test_comisiones_direccion_sin_motivo_400(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(
        _oc_payload(cat, porcentaje_comision_vendedor_principal_snap=Decimal("4.00")), VENTAS
    )
    with pytest.raises(DomainError):
        oc_svc.actualizar_comisiones(
            oc.orden_id,
            OrdenClienteComisionesUpdate(
                porcentaje_comision_vendedor_principal_snap=Decimal("6.00")
            ),
            DIRECCION,
        )


def test_comisiones_direccion_con_motivo_ok(
    db: Session, oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(
        _oc_payload(cat, porcentaje_comision_vendedor_principal_snap=Decimal("4.00")), VENTAS
    )
    editada = oc_svc.actualizar_comisiones(
        oc.orden_id,
        OrdenClienteComisionesUpdate(
            porcentaje_comision_vendedor_principal_snap=Decimal("6.00"),
            motivo_cambio="Ajuste autorizado por desempeño.",
        ),
        DIRECCION,
    )
    assert editada.porcentaje_comision_vendedor_principal_snap == Decimal("6.00")
    logs = db.scalars(
        select(LogCambioParametro).where(LogCambioParametro.entidad_id == str(oc.orden_id))
    ).all()
    cambio = [log_ for log_ in logs if log_.valor_anterior == "4.00"]
    assert len(cambio) == 1
    assert cambio[0].valor_nuevo == "6.00"
    assert cambio[0].motivo_cambio == "Ajuste autorizado por desempeño."


def test_comisiones_sin_cambios_no_exige_motivo(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(
        _oc_payload(cat, porcentaje_comision_vendedor_principal_snap=Decimal("4.00")), VENTAS
    )
    # Mismo valor que ya tiene -> no es un cambio, no debe exigir motivo ni fallar.
    resultado = oc_svc.actualizar_comisiones(
        oc.orden_id,
        OrdenClienteComisionesUpdate(porcentaje_comision_vendedor_principal_snap=Decimal("4.00")),
        DIRECCION,
    )
    assert resultado.porcentaje_comision_vendedor_principal_snap == Decimal("4.00")


# ── OrdenEstacion ─────────────────────────────────────────────────────────────
def _oe_payload(
    cat: dict[str, uuid.UUID], orden_id: uuid.UUID, **overrides: object
) -> OrdenEstacionCreate:
    base: dict[str, object] = dict(
        orden_id=orden_id,
        estacion_id=cat["estacion"],
        producto_tarifa="spot",
        duracion_spot="30s",
        precio_spot=Decimal("800.00"),
        precio_unitario_cliente=Decimal("1000.00"),
        observaciones_estacion=None,
        # Mismo rango relativo que la campaña de `_oc_payload` (hoy+30 .. hoy+57).
        dias=[
            OrdenEstacionDiaCreate(
                fecha_transmision=date.today() + timedelta(days=32),
                hora_inicio=time(7, 0),
                hora_fin=time(9, 0),
                spots_asignados=10,
            ),
            OrdenEstacionDiaCreate(
                fecha_transmision=date.today() + timedelta(days=39),
                hora_inicio=time(7, 0),
                hora_fin=time(9, 0),
                spots_asignados=10,
            ),
        ],
    )
    base.update(overrides)
    return OrdenEstacionCreate(**base)


def test_crear_oe_hereda_calcula_y_promueve_oc(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)

    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)

    assert oe.anunciante_id == oc.anunciante_id
    assert oe.vendedor_id == oc.vendedor_principal_id
    assert oe.agencia_id == oc.agencia_id
    assert oe.duracion_spot == oc.duracion_spot
    assert oe.plaza_id == cat["plaza"]
    assert oe.estatus == EstatusOrdenEstacion.ASIGNADA
    # 20 spots * 800 = 16000; % OIR = (1000-800)/1000*100 = 20.0
    assert oe.importe_estacion == Decimal("16000.00")
    assert oe.porcentaje_participacion_oir == Decimal("20.0")
    assert oe.importe_oir == Decimal("3200.00")
    assert oe.folio_orden_estacion == oc.folio_orden.replace("OS-", "OT-") + "A"

    oc_tras = oc_svc.get(oc.orden_id)
    assert oc_tras.estatus_orden == EstatusOrden.EN_TRANSMISION


def test_crear_oe_bajo_oc_en_formato_viejo_conserva_el_prefijo_oe(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """ADR-237 (petición del usuario): una OC vieja no se regenera — si se le agrega una
    OE nueva, esa OE debe seguir usando el prefijo `OE-` (derivado del folio REAL de su
    padre), no `OT-` (que solo aplica cuando la OC padre ya es `OS-...`)."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oc_db = db.get(OrdenCliente, oc.orden_id)
    oc_db.folio_orden = "OC-2026-0099"
    db.commit()

    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    assert oe.folio_orden_estacion == "OE-2026-0099A"


def test_crear_oe_con_hora_inicio_igual_a_hora_fin_no_falla(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    """ADR-108/ADR-112: "Horario de transmisión" es un solo valor — el frontend manda
    SIEMPRE `hora_inicio == hora_fin`. Antes de ADR-112 esto era rechazado (422 en el
    schema, CHECK en la base): un día real capturado desde la app nunca llegaba a
    guardarse. Regresión detectada en vivo, no por ninguna prueba (los fixtures de este
    archivo siguen usando un rango real de 7:00 a 9:00 para las demás pruebas)."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(
        _oe_payload(
            cat,
            oc.orden_id,
            dias=[
                OrdenEstacionDiaCreate(
                    fecha_transmision=date.today() + timedelta(days=32),
                    hora_inicio=time(7, 0),
                    hora_fin=time(7, 0),
                    spots_asignados=20,
                ),
            ],
        ),
        VENTAS,
    )
    assert oe.orden_estacion_id is not None


def test_crear_oe_precio_mayor_a_tarifa_cliente_se_rechaza(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    """ADR-222 (petición del usuario, revierte ADR-101): `precio_spot` (costo) NO puede
    exceder `precio_unitario_cliente` (venta) de la misma OE — se rechaza con un mensaje
    claro, no se deja guardar. Tarifa de Cliente por Estación (2026-12-21): la tarifa de
    venta ya no vive en la OC, vive en esta misma OE (`_oe_payload` la fija en 1000.00
    por default)."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    with pytest.raises(DomainError):
        oe_svc.create(_oe_payload(cat, oc.orden_id, precio_spot=Decimal("1500.00")), VENTAS)


def test_crear_oe_precio_igual_a_tarifa_cliente_se_permite(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    """Caso límite de ADR-222: igual a la tarifa de venta SÍ se permite (pct_oir = 0.0) —
    solo se rechaza si la EXCEDE, no si la iguala."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id, precio_spot=Decimal("1000.00")), VENTAS)
    assert oe.porcentaje_participacion_oir == Decimal("0.0")


def test_crear_oe_tarifa_desproporcionada_se_rechaza(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    """Bug reportado 2026-10-30: una tarifa muy por encima de la tarifa de venta producía
    un `porcentaje_participacion_oir` que desbordaba la columna `NUMERIC(5,2)` (±999.99) —
    en SQL Server eso tronaba con un error crudo de BD que el front veía como "Network
    Error". ADR-222 corrige esto de raíz: CUALQUIER exceso sobre la tarifa de venta se
    rechaza desde `_validar_costo_no_excede_venta`, mucho antes de llegar a calcular el %
    o escribir en BD — ya no existe un "extremo tolerado"."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    with pytest.raises(DomainError):
        oe_svc.create(_oe_payload(cat, oc.orden_id, precio_spot=Decimal("100000.00")), VENTAS)


def test_editar_oe_tarifa_mayor_a_la_de_la_oc_se_rechaza(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    """ADR-222: idem alta — editar para poner una tarifa de costo mayor a la de venta de
    la misma OE también se rechaza (antes, bajo ADR-101, se permitía)."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    with pytest.raises(DomainError):
        oe_svc.update(
            oe.orden_estacion_id, OrdenEstacionUpdate(precio_spot=Decimal("1500.00")), VENTAS
        )


# Tarifa de Cliente por Estación (petición del usuario, 2026-12-21):
# `test_crear_oe_excede_balance_de_spots_400` se quita — comparaba contra
# `OrdenCliente.total_spots` como presupuesto CAPTURADO, que ya no existe (ahora es un
# rollup, no un tope independiente). Ver "Decisión de diseño" del feature.


# ── Spots bonificables de la OE (ADR-068) ─────────────────────────────────────
def test_crear_oe_con_spots_bonificables_reduce_el_importe(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    """20 spots asignados a $800.00, 5 bonificables -> 15 facturables: importe_estacion
    = 15*800 = 12000.00 (antes hubiera sido 16000.00). Los bonificables SIGUEN contando
    para el balance de spots de la OC (no se valida aquí; ver test de balance aparte)."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id, cantidad_spots_bonificables=5), VENTAS)
    assert oe.cantidad_spots_bonificables == 5
    assert oe.importe_estacion == Decimal("12000.00")
    # % OIR no cambia: solo depende de las tarifas, no del importe.
    assert oe.porcentaje_participacion_oir == Decimal("20.0")
    assert oe.importe_oir == Decimal("2400.00")


def test_crear_oe_spots_bonificables_excede_asignados_400(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    with pytest.raises(DomainError):
        # 20 spots asignados, 21 bonificables.
        oe_svc.create(_oe_payload(cat, oc.orden_id, cantidad_spots_bonificables=21), VENTAS)


# ── Tarifa de Venta por Estación (petición del usuario, 2026-12-21) ───────────────
def test_crear_oe_calcula_tarifa_venta_y_hace_rollup_en_la_oc(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    """20 spots asignados a $1,000.00 de venta (default de `_oe_payload`), sin
    bonificables al cliente: subtotal_venta=20000.00, iva_venta=3200.00,
    total_venta=23200.00 — y la OC (que ya NO captura nada de esto) refleja el mismo
    total como rollup (`recalcular_rollup_oc`)."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    assert oe.precio_unitario_cliente == Decimal("1000.00")
    assert oe.subtotal_venta == Decimal("20000.00")
    assert oe.iva_venta == Decimal("3200.00")
    assert oe.total_venta == Decimal("23200.00")

    oc_tras = oc_svc.get(oc.orden_id)
    assert oc_tras.total_spots == 20
    assert oc_tras.subtotal == Decimal("20000.00")
    assert oc_tras.iva == Decimal("3200.00")
    assert oc_tras.total == Decimal("23200.00")


def test_crear_oe_spots_bonificables_cliente_reduce_subtotal_venta(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    """20 asignados, 5 bonificables al cliente -> 15 facturables: subtotal_venta =
    15*1000 = 15000.00 (antes hubiera sido 20000.00) — y el rollup de la OC lo refleja."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(
        _oe_payload(cat, oc.orden_id, cantidad_spots_bonificables_cliente=5), VENTAS
    )
    assert oe.cantidad_spots_bonificables_cliente == 5
    assert oe.subtotal_venta == Decimal("15000.00")
    assert oe.iva_venta == Decimal("2400.00")
    assert oe.total_venta == Decimal("17400.00")

    oc_tras = oc_svc.get(oc.orden_id)
    assert oc_tras.cantidad_spots_bonificables == 5
    assert oc_tras.subtotal_spots_bonificables == Decimal("5000.00")
    assert oc_tras.subtotal == Decimal("15000.00")


def test_crear_oe_spots_bonificables_cliente_excede_asignados_400(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    with pytest.raises(DomainError):
        # 20 spots asignados, 21 bonificables al cliente.
        oe_svc.create(
            _oe_payload(cat, oc.orden_id, cantidad_spots_bonificables_cliente=21), VENTAS
        )


def test_editar_oe_recalcula_al_cambiar_solo_spots_bonificables(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)  # 20 spots, precio 800, sin bonificar
    assert oe.importe_estacion == Decimal("16000.00")

    editada = oe_svc.update(
        oe.orden_estacion_id, OrdenEstacionUpdate(cantidad_spots_bonificables=8), VENTAS
    )
    assert editada.cantidad_spots_bonificables == 8
    assert editada.importe_estacion == Decimal("9600.00")  # (20-8)*800


def test_crear_oe_fecha_fuera_de_campania_400(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    with pytest.raises(DomainError):
        oe_svc.create(
            _oe_payload(
                cat,
                oc.orden_id,
                dias=[
                    OrdenEstacionDiaCreate(
                        fecha_transmision=date.today() + timedelta(days=100),  # fuera de la campaña
                        hora_inicio=time(7, 0),
                        hora_fin=time(9, 0),
                        spots_asignados=10,
                    )
                ],
            ),
            VENTAS,
        )


# ── Edición de OE (corrección de errores de captura, antes de transmitir) ──────
def test_editar_oe_en_asignada_permite_corregir_tarifa_y_dias(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)  # 20 spots, precio 800

    editada = oe_svc.update(
        oe.orden_estacion_id,
        OrdenEstacionUpdate(
            precio_spot=Decimal("700.00"),
            dias=[
                OrdenEstacionDiaCreate(
                    fecha_transmision=date.today() + timedelta(days=33),
                    hora_inicio=time(7, 0),
                    hora_fin=time(9, 0),
                    spots_asignados=15,
                )
            ],
        ),
        VENTAS,
    )
    # 15 spots * 700 = 10500; % OIR = (1000-700)/1000*100 = 30.0
    assert editada.precio_spot == Decimal("700.00")
    assert editada.importe_estacion == Decimal("10500.00")
    assert editada.porcentaje_participacion_oir == Decimal("30.0")
    assert editada.importe_oir == Decimal("3150.00")

    dias_tras = oe_svc.dias(oe.orden_estacion_id)
    assert len(dias_tras) == 1
    assert dias_tras[0].spots_asignados == 15


def test_editar_oe_solo_tarifa_conserva_los_dias_existentes(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)  # 20 spots, precio 800

    editada = oe_svc.update(
        oe.orden_estacion_id, OrdenEstacionUpdate(precio_spot=Decimal("900.00")), VENTAS
    )
    # Los días no se tocaron: siguen siendo 20 spots en total. 20 * 900 = 18000.
    assert editada.importe_estacion == Decimal("18000.00")
    assert len(oe_svc.dias(oe.orden_estacion_id)) == 2


def test_editar_oe_rechaza_dia_fuera_de_campania(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    with pytest.raises(DomainError):
        oe_svc.update(
            oe.orden_estacion_id,
            OrdenEstacionUpdate(
                dias=[
                    OrdenEstacionDiaCreate(
                        fecha_transmision=date.today() + timedelta(days=100),
                        hora_inicio=time(7, 0),
                        hora_fin=time(9, 0),
                        spots_asignados=10,
                    )
                ]
            ),
            VENTAS,
        )


# Tarifa de Cliente por Estación (petición del usuario, 2026-12-21):
# `test_editar_oe_rechaza_exceder_balance_de_spots_de_la_oc` se quita por el mismo
# motivo que `test_crear_oe_excede_balance_de_spots_400` (comentario arriba).


def test_editar_oe_congelada_en_transmision_409(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    obj = db.get(OrdenEstacion, oe.orden_estacion_id)
    assert obj is not None
    obj.estatus = EstatusOrdenEstacion.EN_TRANSMISION.value
    db.commit()

    with pytest.raises(StateTransitionError):
        oe_svc.update(
            oe.orden_estacion_id, OrdenEstacionUpdate(precio_spot=Decimal("700.00")), VENTAS
        )


# ── Tarifa sugerida del catálogo (ADR-102) ─────────────────────────────────────
def _seed_tarifa(
    db: Session,
    cat: dict[str, uuid.UUID],
    *,
    tarifa_bruta: Decimal,
    descuento_pct: Decimal = Decimal("0"),
    producto: str = "spot",
    duracion_spot: str = "30s",
) -> None:
    factor = (Decimal(100) - descuento_pct) / Decimal(100)
    tarifa_neta = (tarifa_bruta * factor).quantize(Decimal("0.01"))
    db.add(
        TarifaPlaza(
            tarifa_plaza_id=uuid.uuid4(),
            # ADR-177: Anunciante ahora es parte de la llave que busca
            # `_tarifa_sugerida` — sin este campo, la tarifa sembrada aquí ya no
            # coincide con el anunciante de la OC de `_oc_payload` y deja de sugerirse.
            anunciante_id=cat["anunciante"],
            estacion_id=cat["estacion"],
            duracion_spot=duracion_spot,
            producto=producto,
            tarifa_bruta=tarifa_bruta,
            descuento_pct=descuento_pct,
            tarifa_neta=tarifa_neta,
            activo=True,
        )
    )
    db.commit()


def test_crear_oe_sin_tarifa_en_catalogo_no_exige_motivo_ni_audita(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """Sin ninguna `TarifaPlaza` activa para la combinación, no hay nada contra qué
    comparar: `precio_spot` sigue siendo libre en cuanto a motivo/auditoría (ADR-102),
    dentro del límite de ADR-222 (no exceder la tarifa de la OC, 1000.00 en el fixture)."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe_svc.create(_oe_payload(cat, oc.orden_id, precio_spot=Decimal("900.00")), VENTAS)
    assert db.query(LogCambioParametro).filter_by(entidad="OrdenEstacion").count() == 0


# ── ADR-169: producto_tarifa/duracion_spot texto libre (catálogo Producto Duración) ──
def test_crear_oe_sin_duracion_spot_no_truena_ni_sugiere_tarifa(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """ADR-169: si el producto elegido no tiene ninguna duración real en el catálogo
    (p.ej. Mención), `duracion_spot` puede quedar sin capturar — sigue sin exigir motivo
    ni bloquear nada, precio_spot 100% libre (igual que sin ninguna tarifa en catálogo)."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(
        _oe_payload(cat, oc.orden_id, duracion_spot=None, precio_spot=Decimal("999.00")),
        VENTAS,
    )
    assert oe.duracion_spot is None
    assert db.query(LogCambioParametro).filter_by(entidad="OrdenEstacion").count() == 0


def test_crear_oe_producto_y_duracion_texto_libre_coincide_con_tarifa_sembrada(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """ADR-169 (petición del usuario): "si selecciono Spot y 20 y ese valor ya fue
    configurado en Tarifas debe traerme el valor de la tarifa" — con valores de texto
    libre más allá del enum anterior, la sugerencia de tarifa sigue funcionando igual:
    coincidir con `tarifa_neta` no audita ni exige motivo."""
    _seed_tarifa(
        db, cat, tarifa_bruta=Decimal("450.00"), producto="Jingle promocional", duracion_spot="15"
    )
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(
        _oe_payload(
            cat,
            oc.orden_id,
            producto_tarifa="Jingle promocional",
            duracion_spot="15",
            precio_spot=Decimal("450.00"),
        ),
        VENTAS,
    )
    assert oe.producto_tarifa == "Jingle promocional"
    assert oe.duracion_spot == "15"
    assert db.query(LogCambioParametro).filter_by(entidad="OrdenEstacion").count() == 0


def test_crear_oe_producto_y_duracion_texto_libre_precio_distinto_exige_motivo(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    _seed_tarifa(
        db, cat, tarifa_bruta=Decimal("450.00"), producto="Jingle promocional", duracion_spot="15"
    )
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    with pytest.raises(DomainError):
        oe_svc.create(
            _oe_payload(
                cat,
                oc.orden_id,
                producto_tarifa="Jingle promocional",
                duracion_spot="15",
                precio_spot=Decimal("600.00"),
            ),
            VENTAS,
        )


def test_crear_oe_precio_igual_a_tarifa_sugerida_no_exige_motivo_ni_audita(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    _seed_tarifa(db, cat, tarifa_bruta=Decimal("800.00"))
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    # `_oe_payload` default: precio_spot=800.00, producto_tarifa="spot" — coincide.
    oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    assert db.query(LogCambioParametro).filter_by(entidad="OrdenEstacion").count() == 0


def test_crear_oe_usa_duracion_propia_no_la_de_la_oc_para_buscar_tarifa(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """ADR-106: la duración de la OE es propia (capturada por el usuario), no heredada
    de la OC — la tarifa se busca con la duración de ESTA OE, aunque sea distinta a la
    de la Orden de Servicio (que sigue en "30s", el default de `_oc_payload`)."""
    _seed_tarifa(db, cat, tarifa_bruta=Decimal("1000.00"), duracion_spot="60s")
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(
        _oe_payload(cat, oc.orden_id, duracion_spot="60s", precio_spot=Decimal("1000.00")),
        VENTAS,
    )
    assert oe.duracion_spot == "60s"
    # Coincide con la tarifa sembrada para 60s → no exige motivo ni audita.
    assert db.query(LogCambioParametro).filter_by(entidad="OrdenEstacion").count() == 0


def test_crear_oe_duracion_sin_tarifa_sembrada_para_esa_duracion_sigue_libre(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """Hay una tarifa activa para 30s, pero la OE se captura en 60s: no hay nada contra
    qué comparar para esa combinación — sigue 100% libre (no exige motivo ni audita),
    aunque SÍ exista tarifa para otra duración de la misma estación/producto."""
    _seed_tarifa(db, cat, tarifa_bruta=Decimal("800.00"), duracion_spot="30s")
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    # ADR-222: idem nota de arriba — libre, dentro del límite de no exceder la OC.
    oe_svc.create(
        _oe_payload(cat, oc.orden_id, duracion_spot="60s", precio_spot=Decimal("900.00")),
        VENTAS,
    )
    assert db.query(LogCambioParametro).filter_by(entidad="OrdenEstacion").count() == 0


def test_editar_oe_cambia_duracion_y_recalcula_tarifa_sugerida(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """Al editar, cambiar `duracion_spot` vuelve a buscar la tarifa con la duración
    NUEVA — no se queda pegada a la que tenía la OE al crearse."""
    _seed_tarifa(db, cat, tarifa_bruta=Decimal("1000.00"), duracion_spot="60s")
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)  # 30s, sin tarifa sembrada
    assert db.query(LogCambioParametro).filter_by(entidad="OrdenEstacion").count() == 0

    oe_svc.update(
        oe.orden_estacion_id,
        OrdenEstacionUpdate(duracion_spot="60s", precio_spot=Decimal("1000.00")),
        VENTAS,
    )
    actualizada = oe_svc.get(oe.orden_estacion_id)
    assert actualizada.duracion_spot == "60s"
    # Coincide con la tarifa de 60s → sigue sin auditar.
    assert db.query(LogCambioParametro).filter_by(entidad="OrdenEstacion").count() == 0

    oe_svc.update(
        oe.orden_estacion_id,
        OrdenEstacionUpdate(precio_spot=Decimal("900.00"), motivo_cambio_tarifa="Ajuste"),
        VENTAS,
    )
    assert db.query(LogCambioParametro).filter_by(entidad="OrdenEstacion").count() == 1


def test_crear_oe_precio_distinto_a_tarifa_sugerida_sin_motivo_400(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    _seed_tarifa(db, cat, tarifa_bruta=Decimal("800.00"))
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    with pytest.raises(DomainError):
        oe_svc.create(_oe_payload(cat, oc.orden_id, precio_spot=Decimal("950.00")), VENTAS)
    assert db.query(LogCambioParametro).filter_by(entidad="OrdenEstacion").count() == 0


def test_crear_oe_precio_distinto_a_tarifa_sugerida_con_motivo_audita(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """ADR-102: sin candado de permiso (a diferencia de `TarifaPlaza.tarifa_bruta`) —
    Ventas sigue pudiendo capturar un precio distinto al sugerido, solo que queda
    auditado con el motivo que dio."""
    _seed_tarifa(db, cat, tarifa_bruta=Decimal("800.00"))
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(
        _oe_payload(
            cat,
            oc.orden_id,
            precio_spot=Decimal("950.00"),
            motivo_cambio_tarifa="Negociación especial con el afiliado",
        ),
        VENTAS,
    )
    log = (
        db.query(LogCambioParametro)
        .filter_by(entidad="OrdenEstacion", entidad_id=str(oe.orden_estacion_id))
        .one()
    )
    assert log.campo == "precio_spot"
    assert log.valor_anterior == "800.00"
    assert log.valor_nuevo == "950.00"
    assert log.motivo_cambio == "Negociación especial con el afiliado"


def test_editar_oe_precio_distinto_a_tarifa_sugerida_sin_motivo_400(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    _seed_tarifa(db, cat, tarifa_bruta=Decimal("800.00"))
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)  # 800.00, coincide

    with pytest.raises(DomainError):
        oe_svc.update(
            oe.orden_estacion_id, OrdenEstacionUpdate(precio_spot=Decimal("700.00")), VENTAS
        )


def test_editar_oe_precio_distinto_a_tarifa_sugerida_con_motivo_audita(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    _seed_tarifa(db, cat, tarifa_bruta=Decimal("800.00"))
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)  # 800.00, coincide

    oe_svc.update(
        oe.orden_estacion_id,
        OrdenEstacionUpdate(
            precio_spot=Decimal("700.00"), motivo_cambio_tarifa="Ajuste por baja demanda"
        ),
        VENTAS,
    )
    log = (
        db.query(LogCambioParametro)
        .filter_by(entidad="OrdenEstacion", entidad_id=str(oe.orden_estacion_id))
        .one()
    )
    assert log.valor_anterior == "800.00"
    assert log.valor_nuevo == "700.00"


def test_editar_oe_sin_cambiar_precio_no_vuelve_a_exigir_motivo_ni_audita(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """ADR-162: una vez auditado un `precio_spot` que se aparta del catálogo, volver a
    guardar la OE SIN tocar el precio (p.ej. solo cambiando observaciones) no debe
    volver a exigir `motivo_cambio_tarifa` ni generar un segundo registro en
    `LogCambioParametro` — la divergencia ya quedó justificada la primera vez."""
    _seed_tarifa(db, cat, tarifa_bruta=Decimal("800.00"))
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)  # 800.00, coincide
    oe_svc.update(
        oe.orden_estacion_id,
        OrdenEstacionUpdate(
            precio_spot=Decimal("700.00"), motivo_cambio_tarifa="Ajuste por baja demanda"
        ),
        VENTAS,
    )

    # Mismo precio (700.00), SIN motivo — no debe lanzar ni auditar de nuevo.
    oe_svc.update(
        oe.orden_estacion_id,
        OrdenEstacionUpdate(precio_spot=Decimal("700.00"), observaciones_estacion="Sin cambios"),
        VENTAS,
    )

    logs = (
        db.query(LogCambioParametro)
        .filter_by(entidad="OrdenEstacion", entidad_id=str(oe.orden_estacion_id))
        .all()
    )
    assert len(logs) == 1


def test_editar_oe_cambia_precio_de_nuevo_exige_motivo_y_audita_otra_vez(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """ADR-162: un cambio REAL de `precio_spot` (distinto al ya guardado) sigue
    exigiendo motivo y generando un nuevo registro de auditoría, aunque ya hubiera uno
    previo por una divergencia anterior."""
    _seed_tarifa(db, cat, tarifa_bruta=Decimal("800.00"))
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)  # 800.00, coincide
    oe_svc.update(
        oe.orden_estacion_id,
        OrdenEstacionUpdate(
            precio_spot=Decimal("700.00"), motivo_cambio_tarifa="Ajuste por baja demanda"
        ),
        VENTAS,
    )

    with pytest.raises(DomainError):
        oe_svc.update(
            oe.orden_estacion_id, OrdenEstacionUpdate(precio_spot=Decimal("650.00")), VENTAS
        )

    oe_svc.update(
        oe.orden_estacion_id,
        OrdenEstacionUpdate(
            precio_spot=Decimal("650.00"), motivo_cambio_tarifa="Segundo ajuste"
        ),
        VENTAS,
    )
    logs = (
        db.query(LogCambioParametro)
        .filter_by(entidad="OrdenEstacion", entidad_id=str(oe.orden_estacion_id))
        .order_by(LogCambioParametro.fecha_cambio)
        .all()
    )
    assert len(logs) == 2
    assert logs[1].valor_nuevo == "650.00"


# ── Programados / Reales / cascada de estatus ─────────────────────────────────
def test_flujo_programados_reales_genera_incidencia_y_cascada(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    primer_dia_id = next(
        d.orden_estacion_dia_id
        for d in oe_svc.dias(oe.orden_estacion_id)
        if d.fecha_transmision == date.today() + timedelta(days=32)
    )

    # 2.1 -> 2.2: confirma un día distinto (el primer día, hoy+32 -> 8, en vez de 10).
    programada = oe_svc.avanzar_programados(
        oe.orden_estacion_id,
        OrdenEstacionProgramadosIn(
            dias=[
                OrdenEstacionDiaProgramadoIn(
                    orden_estacion_dia_id=primer_dia_id, spots_programados=8
                )
            ],
            reporte_programados_ref="reporte_prog.pdf",
        ),
        VENTAS,
    )
    assert programada.estatus == EstatusOrdenEstacion.EN_TRANSMISION

    # 2.2 -> 2.3: el primer día (hoy+32) se transmite con 6 (faltante de 2 vs programado=8);
    # el segundo día (hoy+39) se transmite tal cual programado (10, sin override -> sin incidencia).
    cerrada = oe_svc.avanzar_reales(
        oe.orden_estacion_id,
        OrdenEstacionRealesIn(
            dias=[
                OrdenEstacionDiaRealIn(
                    orden_estacion_dia_id=primer_dia_id, spots_verificados=6
                )
            ],
            notas_transmision="Corte de programación.",
        ),
        VENTAS,
    )
    assert cerrada.estatus == EstatusOrdenEstacion.CERRADA

    verificaciones = db.scalars(select(Verificacion)).all()
    assert len(verificaciones) == 2  # una por día, SIEMPRE (spec)

    incidencias = db.scalars(select(Incidencia)).all()
    assert len(incidencias) == 1
    inc = incidencias[0]
    assert inc.tipo_incidencia == "faltante"
    assert inc.diferencia_spots == -2
    assert inc.monto_ajuste == Decimal("-1600.00")  # -2 * 800
    assert inc.resolucion == "pendiente"

    # Única OE de la OC ya cerrada -> la OC pasa a en_verificacion.
    oc_tras = oc_svc.get(oc.orden_id)
    assert oc_tras.estatus_orden == EstatusOrden.EN_VERIFICACION


def test_avanzar_reales_directo_desde_asignada_salta_2_2(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """ADR-121: "Capturar Programados" (2.2) ya no es un paso obligatorio — se puede
    avanzar a reales directo desde 'asignada', sin pasar por `avanzar_programados`. El
    fallback de `spots_programados` (None) a `spots_asignados` cubre la comparación de
    incidencias exactamente igual que si sí se hubiera confirmado "tal cual asignado"."""
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    assert oe.estatus == EstatusOrdenEstacion.ASIGNADA
    primer_dia_id = next(
        d.orden_estacion_dia_id
        for d in oe_svc.dias(oe.orden_estacion_id)
        if d.fecha_transmision == date.today() + timedelta(days=32)
    )

    cerrada = oe_svc.avanzar_reales(
        oe.orden_estacion_id,
        OrdenEstacionRealesIn(
            dias=[
                OrdenEstacionDiaRealIn(
                    orden_estacion_dia_id=primer_dia_id, spots_verificados=6
                )
            ],
            notas_transmision="Corte de programación.",
        ),
        VENTAS,
    )
    assert cerrada.estatus == EstatusOrdenEstacion.CERRADA

    verificaciones = db.scalars(select(Verificacion)).all()
    assert len(verificaciones) == 2

    incidencias = db.scalars(select(Incidencia)).all()
    assert len(incidencias) == 1
    inc = incidencias[0]
    # El día sin verificado explícito (hoy+39) sigue en 10 (spots_asignados, sin
    # spots_programados): faltante calculado contra el ASIGNADO, no contra un
    # "programado" que en este flujo nunca se llegó a capturar.
    assert inc.diferencia_spots == -4  # 6 verificados vs 10 asignados


# ── Pendientes 1812 (petición del usuario, 2026-12-23): reabrir Reales ────────────
# "Avanzar a 2.3" dejaba la OE 'cerrada' de forma terminal. El usuario pidió poder
# seguir editando la captura de Reales mientras la OrdenCliente padre NO esté
# cerrada — solo al cerrar la ORDEN (no la OT) se vuelve de verdad definitivo.
def test_avanzar_reales_reabre_oe_cerrada_actualiza_sin_duplicar(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    primer_dia_id = next(
        d.orden_estacion_dia_id
        for d in oe_svc.dias(oe.orden_estacion_id)
        if d.fecha_transmision == date.today() + timedelta(days=32)
    )

    cerrada = oe_svc.avanzar_reales(
        oe.orden_estacion_id,
        OrdenEstacionRealesIn(
            dias=[
                OrdenEstacionDiaRealIn(orden_estacion_dia_id=primer_dia_id, spots_verificados=6)
            ],
            notas_transmision="Primer corte.",
        ),
        VENTAS,
    )
    assert cerrada.estatus == EstatusOrdenEstacion.CERRADA
    assert len(db.scalars(select(Verificacion)).all()) == 2
    assert len(db.scalars(select(Incidencia)).all()) == 1

    # Se reabre: la OC sigue sin cerrarse (quedó en 'en_verificacion', no es
    # 'orden_cerrada'/'facturada'/'cobrada') — se corrige el spot verificado.
    oc_tras = oc_svc.get(oc.orden_id)
    assert oc_tras.estatus_orden == EstatusOrden.EN_VERIFICACION

    reabierta = oe_svc.avanzar_reales(
        oe.orden_estacion_id,
        OrdenEstacionRealesIn(
            dias=[
                OrdenEstacionDiaRealIn(orden_estacion_dia_id=primer_dia_id, spots_verificados=7)
            ],
            notas_transmision="Corrección tras reabrir.",
        ),
        VENTAS,
    )
    assert reabierta.estatus == EstatusOrdenEstacion.CERRADA

    # Sin duplicar: sigue habiendo una Verificacion por día (no una segunda) y una
    # sola Incidencia (se ACTUALIZÓ, no se agregó otra).
    verificaciones = db.scalars(select(Verificacion)).all()
    assert len(verificaciones) == 2
    verificacion_dia = next(v for v in verificaciones if v.orden_estacion_dia_id == primer_dia_id)
    assert verificacion_dia.spots_verificados == 7

    incidencias = db.scalars(select(Incidencia)).all()
    assert len(incidencias) == 1
    assert incidencias[0].diferencia_spots == -3  # 7 verificados vs 10 asignados
    assert incidencias[0].resolucion == "pendiente"


def test_avanzar_reales_reabre_conserva_resolucion_ya_dada_a_la_incidencia(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """Si CxC/CxP ya resolvió la Incidencia (p.ej. 'descuento_afiliado'), reabrir y
    corregir los spots NO debe resetearla a 'pendiente' — solo se actualizan los
    números (spots/diferencia/monto), la resolución ya dada se conserva."""
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    primer_dia_id = next(
        d.orden_estacion_dia_id
        for d in oe_svc.dias(oe.orden_estacion_id)
        if d.fecha_transmision == date.today() + timedelta(days=32)
    )
    oe_svc.avanzar_reales(
        oe.orden_estacion_id,
        OrdenEstacionRealesIn(
            dias=[
                OrdenEstacionDiaRealIn(orden_estacion_dia_id=primer_dia_id, spots_verificados=6)
            ],
        ),
        VENTAS,
    )
    incidencia = db.scalars(select(Incidencia)).one()
    incidencia.resolucion = ResolucionIncidencia.DESCUENTO_AFILIADO.value
    db.commit()

    oe_svc.avanzar_reales(
        oe.orden_estacion_id,
        OrdenEstacionRealesIn(
            dias=[
                OrdenEstacionDiaRealIn(orden_estacion_dia_id=primer_dia_id, spots_verificados=7)
            ],
        ),
        VENTAS,
    )

    incidencias = db.scalars(select(Incidencia)).all()
    assert len(incidencias) == 1
    assert incidencias[0].diferencia_spots == -3
    assert incidencias[0].resolucion == "descuento_afiliado"


def test_avanzar_reales_reabre_quita_incidencia_si_ya_no_hay_diferencia(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    primer_dia_id = next(
        d.orden_estacion_dia_id
        for d in oe_svc.dias(oe.orden_estacion_id)
        if d.fecha_transmision == date.today() + timedelta(days=32)
    )
    oe_svc.avanzar_reales(
        oe.orden_estacion_id,
        OrdenEstacionRealesIn(
            dias=[
                OrdenEstacionDiaRealIn(orden_estacion_dia_id=primer_dia_id, spots_verificados=6)
            ],
        ),
        VENTAS,
    )
    assert len(db.scalars(select(Incidencia)).all()) == 1

    # Se corrige el spot verificado al asignado original (10) — ya no hay diferencia.
    oe_svc.avanzar_reales(
        oe.orden_estacion_id,
        OrdenEstacionRealesIn(
            dias=[
                OrdenEstacionDiaRealIn(orden_estacion_dia_id=primer_dia_id, spots_verificados=10)
            ],
        ),
        VENTAS,
    )

    assert len(db.scalars(select(Verificacion)).all()) == 2
    assert db.scalars(select(Incidencia)).all() == []


def test_avanzar_reales_bloqueado_si_la_orden_ya_esta_cerrada(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    oe_svc.avanzar_programados(oe.orden_estacion_id, OrdenEstacionProgramadosIn(), VENTAS)
    oe_svc.avanzar_reales(oe.orden_estacion_id, OrdenEstacionRealesIn(), VENTAS)
    oc_svc.cerrar(oc.orden_id, OrdenClienteCerrarIn(odc_cerrada_ref="odc.pdf"), VENTAS)

    with pytest.raises(StateTransitionError):
        oe_svc.avanzar_reales(oe.orden_estacion_id, OrdenEstacionRealesIn(), VENTAS)


def test_avanzar_reales_mover_fecha_a_una_que_ya_ocupa_otro_dia_400_no_truena(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """Corrige un bug real (petición del usuario, con captura del error): mover un día a
    una fecha+hora que YA ocupa otro día de la misma OE violaba
    `uq_orden_estacion_dia_oe_fecha_hora` sin validar antes — IntegrityError/500 crudo en
    vez de un 400 claro. `_oe_payload` crea 2 días, ambos a las 7:00 (hoy+32 y hoy+39)."""
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    primer_dia_id = next(
        d.orden_estacion_dia_id
        for d in oe_svc.dias(oe.orden_estacion_id)
        if d.fecha_transmision == date.today() + timedelta(days=32)
    )
    segundo_dia_fecha = date.today() + timedelta(days=39)

    with pytest.raises(DomainError):
        oe_svc.avanzar_reales(
            oe.orden_estacion_id,
            OrdenEstacionRealesIn(
                dias=[
                    OrdenEstacionDiaRealIn(
                        orden_estacion_dia_id=primer_dia_id,
                        spots_verificados=10,
                        fecha_transmision_real=segundo_dia_fecha,
                    )
                ],
            ),
            VENTAS,
        )

    # Nada quedó a medias — ni la OE avanzó ni se generó ninguna Verificacion.
    assert oe_svc.get(oe.orden_estacion_id).estatus == EstatusOrdenEstacion.ASIGNADA
    assert db.scalars(select(Verificacion)).all() == []


def test_avanzar_reales_mover_fecha_sin_choque_audita_y_se_refleja_en_historial(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    primer_dia_id = next(
        d.orden_estacion_dia_id
        for d in oe_svc.dias(oe.orden_estacion_id)
        if d.fecha_transmision == date.today() + timedelta(days=32)
    )
    fecha_real = date.today() + timedelta(days=33)  # libre, sin choque

    oe_svc.avanzar_reales(
        oe.orden_estacion_id,
        OrdenEstacionRealesIn(
            dias=[
                OrdenEstacionDiaRealIn(
                    orden_estacion_dia_id=primer_dia_id,
                    spots_verificados=10,
                    fecha_transmision_real=fecha_real,
                )
            ],
        ),
        VENTAS,
    )

    dia = next(
        d for d in oe_svc.dias(oe.orden_estacion_id) if d.orden_estacion_dia_id == primer_dia_id
    )
    assert dia.fecha_transmision == fecha_real

    log = (
        db.query(LogCambioParametro)
        .filter_by(
            entidad="OrdenEstacion",
            entidad_id=str(oe.orden_estacion_id),
            campo="fecha_transmision_real",
        )
        .one()
    )
    assert log.valor_nuevo == str(fecha_real)


def test_avanzar_reales_mover_horario_a_uno_que_ya_ocupa_otro_dia_de_la_misma_fecha_400(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """Corrige un bug real (petición del usuario, con captura del PDF): el campo
    "Horario" de un día existente en "Capturar Reales" se veía editable pero nunca se
    mandaba al backend — ahora sí se persiste, con la misma validación de choque que ya
    tiene mover la fecha."""
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)
    oe = oe_svc.create(
        _oe_payload(
            cat,
            oc.orden_id,
            dias=[
                OrdenEstacionDiaCreate(
                    fecha_transmision=date.today() + timedelta(days=32),
                    hora_inicio=time(7, 0),
                    hora_fin=time(9, 0),
                    spots_asignados=5,
                ),
                OrdenEstacionDiaCreate(
                    fecha_transmision=date.today() + timedelta(days=32),
                    hora_inicio=time(11, 0),
                    hora_fin=time(13, 0),
                    spots_asignados=5,
                ),
            ],
        ),
        VENTAS,
    )
    dias = oe_svc.dias(oe.orden_estacion_id)
    primer_dia_id = next(d.orden_estacion_dia_id for d in dias if d.hora_inicio == time(7, 0))

    with pytest.raises(DomainError):
        oe_svc.avanzar_reales(
            oe.orden_estacion_id,
            OrdenEstacionRealesIn(
                dias=[
                    OrdenEstacionDiaRealIn(
                        orden_estacion_dia_id=primer_dia_id,
                        spots_verificados=5,
                        hora_transmision_real=time(11, 0),
                    )
                ],
            ),
            VENTAS,
        )
    assert db.scalars(select(Verificacion)).all() == []


def test_avanzar_reales_mover_horario_sin_choque_persiste_y_audita(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    primer_dia_id = next(
        d.orden_estacion_dia_id
        for d in oe_svc.dias(oe.orden_estacion_id)
        if d.fecha_transmision == date.today() + timedelta(days=32)
    )
    hora_real = time(7, 0, 5)  # mismo minuto, con segundos — libre, sin choque

    oe_svc.avanzar_reales(
        oe.orden_estacion_id,
        OrdenEstacionRealesIn(
            dias=[
                OrdenEstacionDiaRealIn(
                    orden_estacion_dia_id=primer_dia_id,
                    spots_verificados=10,
                    hora_transmision_real=hora_real,
                )
            ],
        ),
        VENTAS,
    )

    dia = next(
        d for d in oe_svc.dias(oe.orden_estacion_id) if d.orden_estacion_dia_id == primer_dia_id
    )
    assert dia.hora_inicio == hora_real
    assert dia.hora_fin == hora_real  # ADR-196: un solo punto en el tiempo, no un rango

    log = (
        db.query(LogCambioParametro)
        .filter_by(
            entidad="OrdenEstacion",
            entidad_id=str(oe.orden_estacion_id),
            campo="hora_transmision_real",
        )
        .one()
    )
    assert log.valor_nuevo == str(hora_real)


def test_avanzar_reales_mover_fecha_y_horario_juntos_a_una_combinacion_libre(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """Mover la fecha al día del otro spot (hoy+39) Y el horario a uno libre en esa
    fecha, en la MISMA captura — cada cambio por separado podría parecer sospechoso
    (la fecha "choca" con el otro día si se evaluara antes de mover también el horario),
    pero la combinación FINAL (hoy+39, 09:00) no choca con nada."""
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    primer_dia_id = next(
        d.orden_estacion_dia_id
        for d in oe_svc.dias(oe.orden_estacion_id)
        if d.fecha_transmision == date.today() + timedelta(days=32)
    )
    nueva_fecha = date.today() + timedelta(days=39)
    nueva_hora = time(9, 0)

    oe_svc.avanzar_reales(
        oe.orden_estacion_id,
        OrdenEstacionRealesIn(
            dias=[
                OrdenEstacionDiaRealIn(
                    orden_estacion_dia_id=primer_dia_id,
                    spots_verificados=10,
                    fecha_transmision_real=nueva_fecha,
                    hora_transmision_real=nueva_hora,
                )
            ],
        ),
        VENTAS,
    )

    dia = next(
        d for d in oe_svc.dias(oe.orden_estacion_id) if d.orden_estacion_dia_id == primer_dia_id
    )
    assert dia.fecha_transmision == nueva_fecha
    assert dia.hora_inicio == nueva_hora


def test_avanzar_reales_con_2_spots_misma_fecha_no_se_pisan(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """ADR-127 (corrige un bug real): antes el match de overrides era por
    `fecha_transmision` — con 2 `OrdenEstacionDia` de la MISMA fecha (2 horarios/spots
    distintos, algo que el modelo ya permitía: `uq_orden_estacion_dia_oe_fecha_hora`
    incluye `hora_inicio`), el dict `{fecha: valor}` solo dejaba vivo el último override
    y aplicaba ESE valor a AMBAS filas. Ahora el match es por `orden_estacion_dia_id`:
    cada fila debe recibir su propio verificado, sin pisarse."""
    fecha = date.today() + timedelta(days=32)
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)
    oe = oe_svc.create(
        _oe_payload(
            cat,
            oc.orden_id,
            dias=[
                OrdenEstacionDiaCreate(
                    fecha_transmision=fecha,
                    hora_inicio=time(7, 0),
                    hora_fin=time(7, 0),
                    spots_asignados=1,
                ),
                OrdenEstacionDiaCreate(
                    fecha_transmision=fecha,
                    hora_inicio=time(7, 1),
                    hora_fin=time(7, 1),
                    spots_asignados=1,
                ),
            ],
        ),
        VENTAS,
    )
    dias = oe_svc.dias(oe.orden_estacion_id)
    dia_a, dia_b = dias[0], dias[1]

    oe_svc.avanzar_reales(
        oe.orden_estacion_id,
        OrdenEstacionRealesIn(
            dias=[
                OrdenEstacionDiaRealIn(
                    orden_estacion_dia_id=dia_a.orden_estacion_dia_id, spots_verificados=1
                ),
                OrdenEstacionDiaRealIn(
                    orden_estacion_dia_id=dia_b.orden_estacion_dia_id, spots_verificados=0
                ),
            ],
        ),
        VENTAS,
    )

    verificaciones = {
        v.orden_estacion_dia_id: v.spots_verificados
        for v in db.scalars(select(Verificacion)).all()
    }
    assert verificaciones[dia_a.orden_estacion_dia_id] == 1
    assert verificaciones[dia_b.orden_estacion_dia_id] == 0

    incidencias = db.scalars(select(Incidencia)).all()
    assert len(incidencias) == 1  # solo dia_b difiere (0 vs 1 asignado)
    assert incidencias[0].diferencia_spots == -1


def test_crear_oe_guarda_reporte_del_afiliado(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    """ADR-121: el reporte del afiliado (antes solo en `avanzar_programados`) ya se puede
    adjuntar desde el alta — mismo campo/columna, sin cambio de esquema."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(
        _oe_payload(cat, oc.orden_id, reporte_programados_ref="reporte_afiliado.pdf"), VENTAS
    )
    assert oe.reporte_programados_ref == "reporte_afiliado.pdf"


def test_editar_oe_en_asignada_permite_corregir_reporte_del_afiliado(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    """ADR-121: mientras la OE siga editable (no llegó a 2.3 Reales), el reporte del
    afiliado se puede adjuntar o corregir por la vía normal de edición."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    assert oe.reporte_programados_ref is None

    editada = oe_svc.update(
        oe.orden_estacion_id,
        OrdenEstacionUpdate(reporte_programados_ref="reporte_afiliado_v2.pdf"),
        VENTAS,
    )
    assert editada.reporte_programados_ref == "reporte_afiliado_v2.pdf"


def test_cascada_solo_al_cerrar_la_ultima_oe(
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    oc = oc_svc.create(_oc_payload(cat, total_spots=40), VENTAS)
    oe1 = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    oe2 = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)

    for oe in (oe1, oe2):
        oe_svc.avanzar_programados(oe.orden_estacion_id, OrdenEstacionProgramadosIn(), VENTAS)

    oe_svc.avanzar_reales(oe1.orden_estacion_id, OrdenEstacionRealesIn(), VENTAS)
    assert oc_svc.get(oc.orden_id).estatus_orden == EstatusOrden.EN_TRANSMISION  # aún falta oe2

    oe_svc.avanzar_reales(oe2.orden_estacion_id, OrdenEstacionRealesIn(), VENTAS)
    assert oc_svc.get(oc.orden_id).estatus_orden == EstatusOrden.EN_VERIFICACION


def test_crear_oe_permitido_en_verificacion_si_quedan_spots_sin_asignar(
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """Bug real: `en_verificacion` se alcanza automáticamente en cuanto la ÚLTIMA OE que
    existe EN ESE MOMENTO cierra — no cuando ya no quedan spots de la OC por asignar. Si
    la primera OE no agotó el total_spots, debe poder seguir agregándose otra."""
    oc = oc_svc.create(_oc_payload(cat, total_spots=30), VENTAS)  # 20 en la 1a OE, 10 sobran
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    oe_svc.avanzar_programados(oe.orden_estacion_id, OrdenEstacionProgramadosIn(), VENTAS)
    oe_svc.avanzar_reales(oe.orden_estacion_id, OrdenEstacionRealesIn(), VENTAS)
    assert oc_svc.get(oc.orden_id).estatus_orden == EstatusOrden.EN_VERIFICACION

    segunda = oe_svc.create(
        _oe_payload(
            cat,
            oc.orden_id,
            dias=[
                OrdenEstacionDiaCreate(
                    fecha_transmision=date.today() + timedelta(days=45),
                    hora_inicio=time(7, 0),
                    hora_fin=time(9, 0),
                    spots_asignados=10,
                )
            ],
        ),
        VENTAS,
    )
    assert segunda.folio_orden_estacion == oc.folio_orden.replace("OS-", "OT-") + "B"


def test_crear_oe_rechaza_orden_cerrada(
    db: Session,
    oc_svc: OrdenClienteService,
    oe_svc: OrdenEstacionService,
    cat: dict[str, uuid.UUID],
) -> None:
    """A diferencia de 'en_verificacion', esto NO se relaja: orden_cerrada/facturada/
    cobrada/cancelada son estados asentados, no un efecto colateral de cuántas OE
    existían al momento en que la última cerró."""
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    obj = db.get(OrdenCliente, oc.orden_id)
    assert obj is not None
    obj.estatus_orden = EstatusOrden.ORDEN_CERRADA.value
    db.commit()

    with pytest.raises(StateTransitionError):
        oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)


# ── Cierre ────────────────────────────────────────────────────────────────────
def test_cerrar_sin_orden_estacion_409(
    oc_svc: OrdenClienteService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat), VENTAS)
    with pytest.raises(StateTransitionError):
        oc_svc.cerrar(oc.orden_id, OrdenClienteCerrarIn(), VENTAS)


def test_cerrar_con_oe_pendiente_409(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)
    oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)  # se queda en "asignada"
    with pytest.raises(StateTransitionError):
        oc_svc.cerrar(oc.orden_id, OrdenClienteCerrarIn(), VENTAS)


def test_cerrar_backfill_comisiones_y_flags(
    oc_svc: OrdenClienteService, oe_svc: OrdenEstacionService, cat: dict[str, uuid.UUID]
) -> None:
    oc = oc_svc.create(_oc_payload(cat, total_spots=20), VENTAS)  # sin comisiones
    oe = oe_svc.create(_oe_payload(cat, oc.orden_id), VENTAS)
    oe_svc.avanzar_programados(oe.orden_estacion_id, OrdenEstacionProgramadosIn(), VENTAS)
    oe_svc.avanzar_reales(oe.orden_estacion_id, OrdenEstacionRealesIn(), VENTAS)

    cerrada = oc_svc.cerrar(oc.orden_id, OrdenClienteCerrarIn(odc_cerrada_ref="odc.pdf"), VENTAS)
    assert cerrada.estatus_orden == EstatusOrden.ORDEN_CERRADA
    assert cerrada.porcentaje_comision_vendedor_principal_snap == Decimal(
        "4.00"
    )  # default vendedor
    assert cerrada.porcentaje_comision_agencia_snap == Decimal("15.00")  # default agencia
    assert cerrada.cierre_sin_odc_cerrada is False
    assert cerrada.cierre_sin_carta_conciliacion is True  # no se mandó carta_conciliacion_ref
    assert cerrada.fecha_cierre is not None


# ══════════════════════════════════════════════════════════════════════════════
# HTTP: RBAC de escritura (Nóminas sin acceso; Dirección solo por el canal dedicado)
# ══════════════════════════════════════════════════════════════════════════════
@pytest.fixture
def client(db: Session) -> TestClient:
    app = FastAPI()
    from app.core.errors import register_error_handlers

    register_error_handlers(app)
    app.include_router(ordenes_router, prefix="/api/v1")

    def override_get_db() -> Iterator[Session]:
        yield db

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def _hdr(area: str, user: str = "dev.admin") -> dict[str, str]:
    return {"X-Dev-User": user, "X-Dev-Area": area}


def test_http_nominas_no_puede_crear_orden(client: TestClient, cat: dict[str, uuid.UUID]) -> None:
    r = client.post(
        "/api/v1/ordenes/clientes",
        json={
            "numero_orden_cliente": "NUM-HTTP",
            "fecha_venta": "2026-01-10",
            "empresa_facturadora_id": str(cat["empresa"]),
            "vendedor_principal_id": str(cat["vendedor"]),
            "anunciante_id": str(cat["anunciante"]),
            "fecha_inicio_campania": str(date.today() + timedelta(days=30)),
            "fecha_fin_campania": str(date.today() + timedelta(days=57)),
            "producto_tarifa": "spot",
            "duracion_spot": "30s",
            "precio_unitario": "1000.00",
            "total_spots": 10,
        },
        headers=_hdr("nominas"),
    )
    assert r.status_code == 403
    assert r.json()["error"]["codigo"] == "sin_permiso"


def test_http_direccion_no_puede_crear_pero_si_editar_comisiones(
    client: TestClient, cat: dict[str, uuid.UUID]
) -> None:
    fecha_inicio = str(date.today() + timedelta(days=30))
    fecha_fin = str(date.today() + timedelta(days=57))
    r_crear = client.post(
        "/api/v1/ordenes/clientes",
        json={
            "numero_orden_cliente": "NUM-HTTP2",
            "fecha_venta": "2026-01-10",
            "empresa_facturadora_id": str(cat["empresa"]),
            "vendedor_principal_id": str(cat["vendedor"]),
            "anunciante_id": str(cat["anunciante"]),
            "fecha_inicio_campania": fecha_inicio,
            "fecha_fin_campania": fecha_fin,
            "producto_tarifa": "spot",
            "duracion_spot": "30s",
            "precio_unitario": "1000.00",
            "total_spots": 10,
        },
        headers=_hdr("direccion", "dev.admin"),
    )
    assert r_crear.status_code == 403

    r_creada = client.post(
        "/api/v1/ordenes/clientes",
        json={
            "numero_orden_cliente": "NUM-HTTP3",
            "fecha_venta": "2026-01-10",
            "empresa_facturadora_id": str(cat["empresa"]),
            "vendedor_principal_id": str(cat["vendedor"]),
            "anunciante_id": str(cat["anunciante"]),
            "fecha_inicio_campania": fecha_inicio,
            "fecha_fin_campania": fecha_fin,
            "producto_tarifa": "spot",
            "duracion_spot": "30s",
            "precio_unitario": "1000.00",
            "total_spots": 10,
            "porcentaje_comision_vendedor_principal_snap": "4.00",
        },
        headers=_hdr("ventas", "dev.admin"),
    )
    assert r_creada.status_code == 201
    orden_id = r_creada.json()["orden_id"]

    r_com = client.patch(
        f"/api/v1/ordenes/clientes/{orden_id}/comisiones",
        json={
            "porcentaje_comision_vendedor_principal_snap": "7.00",
            "motivo_cambio": "Ajuste por negociación.",
        },
        headers=_hdr("direccion", "dev.admin"),
    )
    assert r_com.status_code == 200
    assert r_com.json()["porcentaje_comision_vendedor_principal_snap"] == "7.00"
