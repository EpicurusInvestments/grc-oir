"""backfill precio_unitario_cliente desde oc.precio_unitario (ordenes legadas)

Migración de DATOS (petición del usuario, 2026-12-28) — complementa a `4c7dfc420fea`
("tarifa de cliente por estacion"), que agregó `orden_estacion.precio_unitario_cliente`
con `server_default='0'` para las filas ya existentes, documentando ahí mismo que no
había forma honesta de reconstruir la tarifa de venta histórica por estación a partir
de una sola tarifa de orden ya repartida.

El usuario pidió reconsiderar eso para las órdenes legadas que SÍ traían
`OrdenCliente.precio_unitario` capturado (de antes de este feature): recuperar ese
valor en vez de dejarlo en 0. Caso por caso:
- OC con 1 sola OE hija: inequívoco, se copia directo.
- OC con 2+ OE hijas (precio histórico repartido entre varias, caso ambiguo que el
  docstring de `4c7dfc420fea` ya señalaba): confirmado con el usuario (`AskUserQuestion`)
  — se copia el MISMO `oc.precio_unitario` a cada una de sus OE hijas, como punto de
  partida aproximado; el equipo corrige a mano las que de verdad tenían tarifas
  distintas por emisora.

Es una migración NUEVA y separada (no se edita `4c7dfc420fea`, que ya corrió en varios
ambientes) — mismo criterio que un commit de git: nunca se "amenda" una migración ya
aplicada. Solo toca datos, ningún cambio de esquema.

Alcance: SOLO `precio_unitario_cliente` (lo que pidió el usuario). No se backfillea
`cantidad_spots_bonificables_cliente` (se deja en 0, sin equivalente legado inequívoco
tampoco a nivel de pregunta explícita) — pero para que la OE no quede con una tarifa
capturada y sus totales de venta en $0.00 (inconsistente en pantalla), SÍ se recalculan
`subtotal_venta`/`iva_venta`/`total_venta` con la misma fórmula que usa el servicio
(`spots_facturables_cliente = spots activos de la OE - cantidad_spots_bonificables_cliente`;
`subtotal_venta = spots_facturables_cliente * precio_unitario_cliente`; `iva_venta =
subtotal_venta * 0.16`; `total_venta = subtotal_venta + iva_venta` — misma tasa fija que
`settings.iva_rate` por default, ver `orden_estacion.py`).

Salvaguarda: solo toca OE cuyo `precio_unitario_cliente` siga en 0 (no pisa ninguna que
el equipo ya haya corregido a mano después de `4c7dfc420fea`), y solo cuenta como "spots
activos" los días NO cancelados de `orden_estacion_dia`.

Revision ID: b7d0a002625f
Revises: 22d004eb3f14
Create Date: 2026-12-28 12:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

# identificadores de revisión, usados por Alembic.
revision: str = 'b7d0a002625f'
down_revision: str | None = '22d004eb3f14'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CENTAVOS = Decimal("0.01")
IVA_RATE = Decimal("0.16")


def upgrade() -> None:
    conn = op.get_bind()

    oc_con_precio = conn.execute(
        sa.text(
            "SELECT orden_id, precio_unitario FROM orden_cliente WHERE precio_unitario > 0"
        )
    ).fetchall()

    for orden_id, precio_unitario in oc_con_precio:
        oe_hijas = conn.execute(
            sa.text(
                "SELECT orden_estacion_id, cantidad_spots_bonificables_cliente "
                "FROM orden_estacion "
                "WHERE orden_id = :orden_id AND precio_unitario_cliente = 0"
            ),
            {"orden_id": orden_id},
        ).fetchall()

        for oe_id, spots_bonificables_cliente in oe_hijas:
            spots_activos = conn.execute(
                sa.text(
                    "SELECT COUNT(*) FROM orden_estacion_dia "
                    "WHERE orden_estacion_id = :oe_id AND cancelada = 0"
                ),
                {"oe_id": oe_id},
            ).scalar_one()

            spots_facturables_cliente = spots_activos - spots_bonificables_cliente
            subtotal_venta = (
                Decimal(spots_facturables_cliente) * Decimal(str(precio_unitario))
            ).quantize(CENTAVOS)
            iva_venta = (subtotal_venta * IVA_RATE).quantize(CENTAVOS)
            total_venta = subtotal_venta + iva_venta

            conn.execute(
                sa.text(
                    "UPDATE orden_estacion SET precio_unitario_cliente = :precio, "
                    "subtotal_venta = :subtotal, iva_venta = :iva, total_venta = :total "
                    "WHERE orden_estacion_id = :oe_id"
                ),
                {
                    "precio": precio_unitario,
                    "subtotal": subtotal_venta,
                    "iva": iva_venta,
                    "total": total_venta,
                    "oe_id": oe_id,
                },
            )


def downgrade() -> None:
    # Irreversible a propósito: no hay forma de distinguir, al bajar, qué filas traían
    # el valor original en 0 (server_default de `4c7dfc420fea`) de cuáles el equipo
    # corrigió a mano después de este backfill — downgrade no las regresa a 0.
    pass
