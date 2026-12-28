"""Script de UN SOLO USO (no se registra en `main()` de `seed_dev.py`): agrega ~300
OrdenCliente + ~300 OrdenEstacion (una por OC) a la BD de desarrollo YA sembrada, para
probar la velocidad real de paginación de "Órdenes de Servicio"/"Órdenes de Transmisión"
(ADR-285) con un volumen de datos mayor al de la demo (10 OC / 18 OE).

No inventa catálogos: reutiliza los primeros registros YA sembrados de
EmpresaFacturadora/Vendedor/Anunciante/Estación (con su Plaza) que encuentre en la BD.
Folios con prefijo "OC-CARGA-"/"OE-CARGA-" para poder identificarlos/borrarlos después
sin tocar la demo original.

Mismo guard de seguridad que `seed_dev.py`: aborta si `DATABASE_URL` no es SQLite.
"""

from __future__ import annotations

import sys
import uuid
from datetime import date, time, timedelta
from decimal import Decimal

from app.core.config import settings
from app.core.db import get_sessionmaker
from app.modules.catalogos.anunciante import Anunciante
from app.modules.catalogos.empresa_facturadora import EmpresaFacturadora
from app.modules.catalogos.estacion import Estacion
from app.modules.catalogos.vendedor import Vendedor
from app.modules.ordenes.orden_cliente import OrdenCliente
from app.modules.ordenes.orden_estacion import OrdenEstacion, OrdenEstacionDia
from sqlalchemy import func, select

IVA_RATE = Decimal(str(settings.iva_rate))
ADMIN_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


def _verificar_solo_sqlite() -> None:
    if "sqlite" not in settings.sqlalchemy_url:
        raise SystemExit(
            "DATABASE_URL no apunta a SQLite — este script es SOLO para desarrollo local. "
            "Abortado para no tocar RDS por accidente."
        )


def _totales(total_spots: int, precio_unitario: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    subtotal = (Decimal(total_spots) * precio_unitario).quantize(Decimal("0.01"))
    iva = (subtotal * IVA_RATE).quantize(Decimal("0.01"))
    return subtotal, iva, subtotal + iva


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    _verificar_solo_sqlite()
    SessionLocal = get_sessionmaker()

    with SessionLocal() as db:
        # Continúa el índice donde se haya quedado la última corrida — así se puede
        # volver a invocar (p.ej. "mete otras 500 más") sin chocar con los folios
        # únicos ya insertados.
        ya_sembradas = (
            db.scalar(
                select(func.count())
                .select_from(OrdenCliente)
                .where(OrdenCliente.folio_orden.like("OC-CARGA-%"))
            )
            or 0
        )
        inicio_idx = ya_sembradas + 1

        empresa_id = db.scalar(select(EmpresaFacturadora.empresa_facturadora_id).limit(1))
        vendedor_id = db.scalar(select(Vendedor.vendedor_id).limit(1))
        anunciante_id = db.scalar(select(Anunciante.anunciante_id).limit(1))
        estacion = db.execute(select(Estacion.estacion_id, Estacion.plaza_id).limit(1)).first()
        if not (empresa_id and vendedor_id and anunciante_id and estacion):
            raise SystemExit(
                "Faltan catálogos base (EmpresaFacturadora/Vendedor/Anunciante/Estación) — "
                "corre primero `python scripts/seed_dev.py`."
            )
        estacion_id, plaza_id = estacion

        precio_unitario = Decimal("1000.00")
        precio_spot = Decimal("800.00")
        pct_oir = Decimal("30.00")
        total_spots = 50
        inicio = date(2026, 1, 1)

        for i in range(inicio_idx, inicio_idx + n):
            oc_id = uuid.uuid4()
            fecha_venta = inicio + timedelta(days=i % 300)
            subtotal, iva, total = _totales(total_spots, precio_unitario)
            db.add(
                OrdenCliente(
                    orden_id=oc_id,
                    folio_orden=f"OC-CARGA-{i:04d}",
                    numero_orden_cliente=f"PO-CARGA-{i:04d}",
                    fecha_venta=fecha_venta,
                    anio_venta=fecha_venta.year,
                    mes_venta=fecha_venta.month,
                    empresa_facturadora_id=empresa_id,
                    vendedor_principal_id=vendedor_id,
                    anunciante_id=anunciante_id,
                    producto="Carga de prueba (paginación)",
                    direccion_facturacion="N/A — carga de prueba",
                    fecha_inicio_campania=fecha_venta,
                    fecha_fin_campania=fecha_venta + timedelta(days=29),
                    total_dias_campania=30,
                    duracion_spot="30s",
                    precio_unitario=precio_unitario,
                    total_spots=total_spots,
                    subtotal=subtotal,
                    iva=iva,
                    total=total,
                    estatus_orden="capturada",
                    created_by=ADMIN_ID,
                )
            )

            importe_estacion = (Decimal(total_spots) * precio_spot).quantize(Decimal("0.01"))
            importe_oir = (importe_estacion * pct_oir / Decimal(100)).quantize(Decimal("0.01"))
            iva_oir = (importe_oir * IVA_RATE).quantize(Decimal("0.01"))
            importe_emisora = importe_estacion - importe_oir
            iva_emisora = (importe_emisora * IVA_RATE).quantize(Decimal("0.01"))
            oe_id = uuid.uuid4()
            db.add(
                OrdenEstacion(
                    orden_estacion_id=oe_id,
                    folio_orden_estacion=f"OE-CARGA-{i:04d}A",
                    orden_id=oc_id,
                    anunciante_id=anunciante_id,
                    vendedor_id=vendedor_id,
                    producto_tarifa="spot",
                    estacion_id=estacion_id,
                    plaza_id=plaza_id,
                    duracion_spot="30s",
                    precio_spot=precio_spot,
                    importe_estacion=importe_estacion,
                    precio_unitario_cliente=precio_unitario,
                    subtotal_venta=subtotal,
                    iva_venta=iva,
                    total_venta=total,
                    porcentaje_participacion_oir=pct_oir,
                    importe_oir=importe_oir,
                    iva_oir=iva_oir,
                    total_oir=importe_oir + iva_oir,
                    importe_emisora=importe_emisora,
                    iva_emisora=iva_emisora,
                    total_emisora=importe_emisora + iva_emisora,
                    estatus="asignada",
                    created_by=ADMIN_ID,
                )
            )
            db.add(
                OrdenEstacionDia(
                    orden_estacion_dia_id=uuid.uuid4(),
                    orden_estacion_id=oe_id,
                    fecha_transmision=fecha_venta,
                    hora_inicio=time(7, 0),
                    hora_fin=time(8, 0),
                    spots_solicitados=total_spots,
                    spots_asignados=total_spots,
                )
            )

            if (i - inicio_idx + 1) % 50 == 0:
                db.commit()
                print(f"  ... {i - inicio_idx + 1}/{n}")

        db.commit()
        print(
            f"Listo: {n} OrdenCliente + {n} OrdenEstacion agregadas (prefijo "
            f"*-CARGA-*, folios {inicio_idx:04d}-{inicio_idx + n - 1:04d})."
        )


if __name__ == "__main__":
    main()
