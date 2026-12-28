"""Script de UN SOLO USO (no se registra en `main()` de `seed_dev.py`): deja listos,
directo en la BD de desarrollo YA sembrada, los puntos de partida de cada escenario del
checklist manual de ADR-292 (cancelaciones en cascada), para no tener que recorrer a
mano todo el ciclo (orden -> factura cliente -> timbrado -> cobro -> factura de
proveedor -> autorizar -> requisicion) antes de poder probar la cancelacion en si.

Reutiliza catalogos YA sembrados (Anunciante/Agencia/Vendedor/Afiliado/Estacion/Plaza/
CuentaContable/EmpresaFacturadora reales de `dev_ordenes.db`) y pasa por los servicios
REALES (`FacturaClienteService`, `CobranzaFacturaService` via handoff, `PagoClienteService`,
`RequisicionService`) para la cadena de cliente, igual que lo haria la API -- así se
heredan/calculan los mismos campos que calcularía el sistema real. Las facturas de
proveedor (Agencia/Vendedor/Afiliado) y sus tablas puente se insertan directo por ORM,
mismo patron ya probado en `app/tests/test_f3_03_requisiciones_pagos.py`.

Folios con prefijo "OS-2026-11-QA0N"/"OT-2026-11-QA0NA" para poder identificarlos (y
borrarlos despues a mano si hace falta) sin tocar la demo original ni los folios reales
que ya genera el sistema (que son numericos, sin ese sufijo "QA").

Mismo guard de seguridad que `seed_dev.py`/`seed_carga_masiva.py`: aborta si
`DATABASE_URL` no es SQLite. Es idempotente: si ya corrio antes (folio "OS-2026-11-QA01"
ya existe), no vuelve a insertar nada y solo imprime el resumen.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from app.core.auth.identity import Area, CurrentUser
from app.core.config import settings
from app.core.db import get_sessionmaker
from app.modules.cobranza.cobranza_factura import (
    CobranzaFactura,
    PagoCliente,
    PagoClienteCreate,
    PagoClienteRepository,
    PagoClienteService,
)
from app.modules.cobranza.requisicion import (
    Requisicion,
    RequisicionCreate,
    RequisicionRepository,
    RequisicionService,
    TipoRequisicion,
    TransicionRequisicionIn,
)
from app.modules.facturacion.factura_afiliado import (
    EstatusFacturaProveedor,
    FacturaAfiliado,
    FacturaAfiliadoOrden,
)
from app.modules.facturacion.factura_agencia import FacturaAgencia, FacturaAgenciaOrden
from app.modules.facturacion.factura_cliente import (
    FacturaCliente,
    FacturaClienteCreate,
    FacturaClienteRepository,
    FacturaClienteService,
    TimbrarIn,
)
from app.modules.facturacion.factura_vendedor import FacturaVendedor, FacturaVendedorOrden
from app.modules.ordenes.orden_cliente import OrdenCliente
from app.modules.ordenes.orden_estacion import OrdenEstacion
from sqlalchemy import select
from sqlalchemy.orm import Session

ADMIN_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
USUARIO = CurrentUser(username="dev.admin", area=Area.ADMIN)

# Catálogos reales ya sembrados en dev_ordenes.db (confirmados por consulta directa).
ANUNCIANTE_ID = uuid.UUID("6f2fda29-77a4-42ea-80b1-bcaf328acc41")
AGENCIA_ID = uuid.UUID("4fde580a-fce6-42da-8c92-6a7a53c88411")
VENDEDOR_ID = uuid.UUID("e14c7cbf-b86c-4dbe-9ea3-f4fea55d3865")
AFILIADO_ID = uuid.UUID("79ab0d9f-b179-4c80-8607-1bc510a33904")
ESTACION_ID = uuid.UUID("9730635a-719c-4cad-a4b3-06e4737e8c81")
PLAZA_ID = uuid.UUID("db68f807-797a-4922-ae90-dc0379f14312")
CUENTA_CONTABLE_ID = uuid.UUID("8df0428e-dd84-4061-bfa1-e625a887222e")
EMPRESA_FACTURADORA_ID = uuid.UUID("0a113b90-e427-4fe4-ac38-b426b6ee9e59")


def _verificar_solo_sqlite() -> None:
    if "sqlite" not in settings.sqlalchemy_url:
        raise SystemExit(
            "DATABASE_URL no apunta a SQLite — este script es SOLO para desarrollo local. "
            "Abortado para no tocar RDS por accidente."
        )


def _ya_corrio(db: Session) -> bool:
    return db.scalar(
        select(OrdenCliente.orden_id).where(OrdenCliente.folio_orden == "OS-2026-11-QA01")
    ) is not None


def _orden(db: Session, folio: str, numero: str, total: Decimal) -> uuid.UUID:
    orden_id = uuid.uuid4()
    subtotal = (total / Decimal("1.16")).quantize(Decimal("0.01"))
    iva = (total - subtotal).quantize(Decimal("0.01"))
    db.add(
        OrdenCliente(
            orden_id=orden_id,
            folio_orden=folio,
            numero_orden_cliente=numero,
            fecha_venta=date(2026, 11, 1),
            anio_venta=2026,
            mes_venta=11,
            empresa_facturadora_id=EMPRESA_FACTURADORA_ID,
            vendedor_principal_id=VENDEDOR_ID,
            anunciante_id=ANUNCIANTE_ID,
            agencia_id=AGENCIA_ID,
            fecha_inicio_campania=date(2026, 11, 1),
            fecha_fin_campania=date(2026, 11, 30),
            total_dias_campania=30,
            duracion_spot="30s",
            precio_unitario=Decimal("1000.00"),
            total_spots=10,
            subtotal=subtotal,
            iva=iva,
            total=total,
            estatus_orden="orden_cerrada",
            created_by=ADMIN_ID,
        )
    )
    db.flush()
    return orden_id


def _orden_estacion(db: Session, folio: str, orden_id: uuid.UUID) -> uuid.UUID:
    oe_id = uuid.uuid4()
    db.add(
        OrdenEstacion(
            orden_estacion_id=oe_id,
            folio_orden_estacion=folio,
            orden_id=orden_id,
            anunciante_id=ANUNCIANTE_ID,
            vendedor_id=VENDEDOR_ID,
            estacion_id=ESTACION_ID,
            plaza_id=PLAZA_ID,
            duracion_spot="30s",
            precio_spot=Decimal("1000.00"),
            importe_estacion=Decimal("10000.00"),
            precio_unitario_cliente=Decimal("1000.00"),
            subtotal_venta=Decimal("10000.00"),
            iva_venta=Decimal("1600.00"),
            total_venta=Decimal("11600.00"),
            porcentaje_participacion_oir=Decimal("30.00"),
            importe_oir=Decimal("3000.00"),
            iva_oir=Decimal("480.00"),
            total_oir=Decimal("3480.00"),
            importe_emisora=Decimal("7000.00"),
            iva_emisora=Decimal("1120.00"),
            total_emisora=Decimal("8120.00"),
            estatus="cerrada",
            created_by=ADMIN_ID,
        )
    )
    db.flush()
    return oe_id


def _ciclo_cliente_cobrado(
    db: Session, orden_id: uuid.UUID, numero_factura: str, referencia: str
) -> None:
    """OC ya `orden_cerrada` -> factura al cliente -> timbrada (handoff crea la
    CobranzaFactura) -> un PagoCliente que la cubre completa (handoff marca `cobrada`
    hasta la orden). Pasa por los servicios REALES, igual que la API."""
    svc_fc = FacturaClienteService(FacturaClienteRepository(db, FacturaCliente))
    factura = svc_fc.create(
        FacturaClienteCreate(
            ordenes_ids=[orden_id],
            numero_factura=numero_factura,
            descripcion_factura="QA cancelaciones ADR-292",
            fecha_factura=date(2026, 11, 20),
            cuenta_contable_id=CUENTA_CONTABLE_ID,
            metodo_pago_clave="PUE",
            forma_pago_clave="03",
            clave_prod_serv="82101601",
            clave_unidad="E48",
            moneda_sat="MXN",
            tipo_comprobante="I",
        ),
        USUARIO,
    )
    svc_fc.enviar_a_timbrado(factura.factura_id, USUARIO)
    svc_fc.timbrar(
        factura.factura_id,
        TimbrarIn(folio_fiscal_sat=str(uuid.uuid4()).upper(), fecha_timbrado=date(2026, 11, 21)),
        USUARIO,
    )

    cobranza_id = db.scalar(
        select(CobranzaFactura.cobranza_id).where(CobranzaFactura.factura_id == factura.factura_id)
    )
    assert cobranza_id is not None, "El handoff de timbrar() debió crear la CobranzaFactura."

    svc_pago = PagoClienteService(PagoClienteRepository(db, PagoCliente))
    svc_pago.crear(
        cobranza_id,
        PagoClienteCreate(
            fecha_pago_cliente=date(2026, 11, 22),
            monto_aplicado=factura.total_factura,
            metodo_pago_clave="PPD",
            referencia_pago=referencia,
            forma_pago_clave="01",
            cuenta_contable_id=CUENTA_CONTABLE_ID,
        ),
        USUARIO,
    )


def _factura_agencia(db: Session, orden_id: uuid.UUID, estatus: str) -> uuid.UUID:
    factura_id = uuid.uuid4()
    db.add(
        FacturaAgencia(
            factura_agencia_id=factura_id,
            agencia_id=AGENCIA_ID,
            fecha_factura_agencia=date(2026, 11, 20),
            monto_factura_agencia=Decimal("1800.00"),
            iva_factura_agencia=Decimal("288.00"),
            total_factura_agencia=Decimal("2088.00"),
            comision_agencia=Decimal("1800.00"),
            estatus_factura_agencia=estatus,
            created_by=ADMIN_ID,
        )
    )
    db.flush()
    db.add(
        FacturaAgenciaOrden(
            id=uuid.uuid4(),
            factura_agencia_id=factura_id,
            orden_id=orden_id,
            porcentaje_comision_snap=Decimal("18.00"),
            comision_calculada=Decimal("1800.00"),
        )
    )
    db.flush()
    return factura_id


def _factura_vendedor(db: Session, orden_id: uuid.UUID, estatus: str) -> uuid.UUID:
    factura_id = uuid.uuid4()
    db.add(
        FacturaVendedor(
            factura_vendedor_id=factura_id,
            vendedor_id=VENDEDOR_ID,
            fecha_factura_vendedor=date(2026, 11, 20),
            monto_factura_vendedor=Decimal("400.00"),
            iva_factura_vendedor=Decimal("64.00"),
            total_factura_vendedor=Decimal("464.00"),
            comision_vendedor=Decimal("400.00"),
            estatus_factura_vendedor=estatus,
            created_by=ADMIN_ID,
        )
    )
    db.flush()
    db.add(
        FacturaVendedorOrden(
            id=uuid.uuid4(),
            factura_vendedor_id=factura_id,
            orden_id=orden_id,
            porcentaje_comision_snap=Decimal("4.00"),
            comision_calculada=Decimal("400.00"),
        )
    )
    db.flush()
    return factura_id


def _factura_afiliado(db: Session, orden_estacion_id: uuid.UUID, estatus: str) -> uuid.UUID:
    factura_id = uuid.uuid4()
    db.add(
        FacturaAfiliado(
            factura_afiliado_id=factura_id,
            afiliado_id=AFILIADO_ID,
            factura_emisora="AF-QA-001",
            fecha_factura_afiliado=date(2026, 11, 20),
            monto_factura_afiliado=Decimal("7000.00"),
            iva_factura_afiliado=Decimal("1120.00"),
            total_factura_afiliado=Decimal("8120.00"),
            estatus_factura_afiliado=estatus,
            created_by=ADMIN_ID,
        )
    )
    db.flush()
    db.add(
        FacturaAfiliadoOrden(
            id=uuid.uuid4(),
            factura_afiliado_id=factura_id,
            orden_estacion_id=orden_estacion_id,
            monto_asignado=Decimal("8120.00"),
        )
    )
    db.flush()
    return factura_id


def _requisicion_agencia(db: Session, factura_agencia_id: uuid.UUID, numero: str) -> uuid.UUID:
    svc = RequisicionService(RequisicionRepository(db, Requisicion))
    req = svc.create(
        RequisicionCreate(
            tipo_requisicion=TipoRequisicion.PAGO_AGENCIA,
            agencia_id=AGENCIA_ID,
            factura_agencia_id=factura_agencia_id,
            monto_requisicion=Decimal("1800.00"),
        ),
        USUARIO,
    )
    return req.requisicion_id


def _requisicion_vendedor(db: Session, factura_vendedor_id: uuid.UUID) -> uuid.UUID:
    svc = RequisicionService(RequisicionRepository(db, Requisicion))
    req = svc.create(
        RequisicionCreate(
            tipo_requisicion=TipoRequisicion.COMISION_VENDEDOR,
            vendedor_comision_id=VENDEDOR_ID,
            factura_vendedor_id=factura_vendedor_id,
            monto_requisicion=Decimal("400.00"),
        ),
        USUARIO,
    )
    return req.requisicion_id


def _requisicion_afiliado(db: Session, factura_afiliado_id: uuid.UUID) -> uuid.UUID:
    svc = RequisicionService(RequisicionRepository(db, Requisicion))
    req = svc.create(
        RequisicionCreate(
            tipo_requisicion=TipoRequisicion.PAGO_AFILIADO,
            afiliado_id=AFILIADO_ID,
            factura_afiliado_id=factura_afiliado_id,
            monto_requisicion=Decimal("7800.00"),
        ),
        USUARIO,
    )
    return req.requisicion_id


def _marcar_pagada(db: Session, requisicion_id: uuid.UUID) -> None:
    svc = RequisicionService(RequisicionRepository(db, Requisicion))
    svc.transicionar(
        requisicion_id,
        "pagada",
        TransicionRequisicionIn(estatus="pagada"),
        USUARIO,
    )


def main() -> None:
    _verificar_solo_sqlite()
    SessionLocal = get_sessionmaker()
    resumen: list[tuple[str, str]] = []

    with SessionLocal() as db:  # type: Session
        if _ya_corrio(db):
            print(
                "Ya existe la orden 'OS-2026-11-QA01' — este script ya corrió antes. "
                "No se insertó nada de nuevo (es idempotente)."
            )
            return

        # Escenario 1.1 — pago cobrado + comisión de agencia AUTORIZADA (sin requisición pagada).
        oc1 = _orden(db, "OS-2026-11-QA01", "NUM-QA01", Decimal("2088.00"))
        _ciclo_cliente_cobrado(db, oc1, "FMEX-900901", "QA01")
        fa1 = _factura_agencia(db, oc1, EstatusFacturaProveedor.AUTORIZADA.value)
        _requisicion_agencia(db, fa1, "QA01")
        resumen.append((
            "1.1 Cancelar pago — comisión AUTORIZADA",
            "Orden OS-2026-11-QA01 -> Pagos recibidos, cancela su pago.",
        ))

        # Escenario 1.2 — igual, pero con la Requisición ya PAGADA.
        oc2 = _orden(db, "OS-2026-11-QA02", "NUM-QA02", Decimal("2088.00"))
        _ciclo_cliente_cobrado(db, oc2, "FMEX-900902", "QA02")
        fa2 = _factura_agencia(db, oc2, EstatusFacturaProveedor.AUTORIZADA.value)
        req2 = _requisicion_agencia(db, fa2, "QA02")
        _marcar_pagada(db, req2)
        resumen.append((
            "1.2 Cancelar pago — comisión ya PAGADA (no se debe tocar)",
            "Orden OS-2026-11-QA02 -> Pagos recibidos, cancela su pago.",
        ))

        # Escenario 2.1 — factura al cliente cobrada, SIN ninguna comisión de proveedor.
        oc3 = _orden(db, "OS-2026-11-QA03", "NUM-QA03", Decimal("2088.00"))
        _ciclo_cliente_cobrado(db, oc3, "FMEX-900903", "QA03")
        resumen.append((
            "2.1 Cancelar factura del cliente con cobros ya recibidos",
            "Factura FMEX-900903 (Facturas al cliente) -> botón Cancelar.",
        ))

        # Escenario 3.3/3.4/4.1 — FacturaAgencia ya PAGADA con su Requisición pagada.
        oc4 = _orden(db, "OS-2026-11-QA04", "NUM-QA04", Decimal("2088.00"))
        fa4 = _factura_agencia(db, oc4, EstatusFacturaProveedor.AUTORIZADA.value)
        req4 = _requisicion_agencia(db, fa4, "QA04")
        _marcar_pagada(db, req4)
        resumen.append((
            "3.3/3.4/4.1 Cancelar Pago a Proveedor — Agencia (folio OS)",
            "Requisiciones de pago, busca RQ-...-QA04 -> Cancelar Pago a Proveedor. "
            "Verifica después el combo \"+ Nueva factura de agencia\" "
            "con folio OS-2026-11-QA04.",
        ))

        # Escenario 4.2 — mismo caso para Vendedor.
        oc5 = _orden(db, "OS-2026-11-QA05", "NUM-QA05", Decimal("2088.00"))
        fv5 = _factura_vendedor(db, oc5, EstatusFacturaProveedor.AUTORIZADA.value)
        req5 = _requisicion_vendedor(db, fv5)
        _marcar_pagada(db, req5)
        resumen.append((
            "4.2 Cancelar Pago a Proveedor — Vendedor (folio OS)",
            "Requisiciones de pago, busca la de Vendedor más reciente -> Cancelar "
            "Pago a Proveedor. Verifica el combo \"+ Nueva factura de vendedor\" "
            "con folio OS-2026-11-QA05.",
        ))

        # Escenario 4.3 — mismo caso para Afiliado (OT, no OS).
        oc6 = _orden(db, "OS-2026-11-QA06", "NUM-QA06", Decimal("2088.00"))
        oe6 = _orden_estacion(db, "OT-2026-11-QA06A", oc6)
        faf6 = _factura_afiliado(db, oe6, EstatusFacturaProveedor.AUTORIZADA.value)
        req6 = _requisicion_afiliado(db, faf6)
        _marcar_pagada(db, req6)
        resumen.append((
            "4.3 Cancelar Pago a Proveedor — Afiliado (folio OT)",
            "Requisiciones de pago, busca la de Afiliado más reciente -> Cancelar "
            "Pago a Proveedor. Verifica el combo \"+ Nueva factura de afiliado\" "
            "con folio OT-2026-11-QA06A.",
        ))

        db.commit()

    print("Datos de prueba creados en dev_ordenes.db:\n")
    for titulo, instrucciones in resumen:
        print(f"- {titulo}\n  {instrucciones}\n")
    print(
        "Todas las órdenes/folios llevan el sufijo 'QA0N' para identificarlos fácil. "
        "Vuelve a correr este script si quieres repetir las pruebas desde cero — es "
        "idempotente y no inserta nada de nuevo si 'OS-2026-11-QA01' ya existe."
    )


if __name__ == "__main__":
    main()
