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
`cantidad_spots_bonificables_cliente` (se deja en 0) — pero para que la OE no quede con
una tarifa capturada y sus totales de venta en $0.00 (inconsistente en pantalla), SÍ se
recalculan `subtotal_venta`/`iva_venta`/`total_venta` con la misma fórmula que usa el
servicio (`spots_facturables_cliente = spots activos de la OE - cantidad_spots_
bonificables_cliente`; `subtotal_venta = spots_facturables_cliente * precio_unitario_
cliente`; `iva_venta = subtotal_venta * 0.16`; `total_venta = subtotal_venta +
iva_venta` — misma tasa fija que `settings.iva_rate` por default).

Salvaguarda: solo toca OE cuyo `precio_unitario_cliente` siga en 0 (no pisa ninguna que
el equipo ya haya corregido a mano después de `4c7dfc420fea`), y solo cuenta como "spots
activos" los días NO cancelados de `orden_estacion_dia`.

ADR (corrige un bug real, descubierto al promover a TEST): la primera versión de esta
migración hacía `conn.execute(SELECT...).fetchall()`/`.scalar_one()` en Python para leer
los datos existentes y decidir el UPDATE fila por fila. Esto revienta con `AttributeError:
'NoneType' object has no attribute 'fetchall'` en el paso de "Generar el SQL de
migraciones pendientes (preview)" del pipeline: ese paso corre `alembic upgrade --sql`
(modo OFFLINE, sin conexión real) para generar el SQL a revisar antes de aplicarlo —
offline, `conn.execute()` de un SELECT no trae filas reales, así que leer resultados en
Python ahí no es viable. Se reescribió como `UPDATE ... FROM ...` puro (JOIN/subconsulta
resuelto por el propio motor), sin ningún `fetchall`/`scalar_one` — el mismo patrón que
el resto de migraciones de este proyecto usa para generar SQL revisable en preview.

Revision ID: b7d0a002625f
Revises: 22d004eb3f14
Create Date: 2026-12-28 12:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# identificadores de revisión, usados por Alembic.
revision: str = 'b7d0a002625f'
down_revision: str | None = '22d004eb3f14'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().dialect.name == 'sqlite':
        # SQLite (3.33+) soporta `UPDATE ... FROM (subconsulta)`, pero no `CROSS APPLY` —
        # el conteo de días activos se resuelve con una subconsulta correlacionada dentro
        # de la subconsulta de origen.
        op.execute(
            """
            UPDATE orden_estacion
            SET
                precio_unitario_cliente = calc.precio_unitario,
                subtotal_venta = (calc.spots_activos - orden_estacion.cantidad_spots_bonificables_cliente)
                    * calc.precio_unitario,
                iva_venta = ROUND(
                    (calc.spots_activos - orden_estacion.cantidad_spots_bonificables_cliente)
                    * calc.precio_unitario * 0.16, 2
                ),
                total_venta = (calc.spots_activos - orden_estacion.cantidad_spots_bonificables_cliente)
                    * calc.precio_unitario
                    + ROUND(
                        (calc.spots_activos - orden_estacion.cantidad_spots_bonificables_cliente)
                        * calc.precio_unitario * 0.16, 2
                    )
            FROM (
                SELECT
                    oe.orden_estacion_id AS orden_estacion_id,
                    oc.precio_unitario AS precio_unitario,
                    (
                        SELECT COUNT(*) FROM orden_estacion_dia d
                        WHERE d.orden_estacion_id = oe.orden_estacion_id AND d.cancelada = 0
                    ) AS spots_activos
                FROM orden_estacion oe
                JOIN orden_cliente oc ON oc.orden_id = oe.orden_id
                WHERE oc.precio_unitario > 0 AND oe.precio_unitario_cliente = 0
            ) AS calc
            WHERE orden_estacion.orden_estacion_id = calc.orden_estacion_id
            """
        )
    else:
        op.execute(
            """
            UPDATE oe
            SET
                precio_unitario_cliente = oc.precio_unitario,
                subtotal_venta = (dias.spots_activos - oe.cantidad_spots_bonificables_cliente)
                    * oc.precio_unitario,
                iva_venta = ROUND(
                    (dias.spots_activos - oe.cantidad_spots_bonificables_cliente)
                    * oc.precio_unitario * 0.16, 2
                ),
                total_venta = (dias.spots_activos - oe.cantidad_spots_bonificables_cliente)
                    * oc.precio_unitario
                    + ROUND(
                        (dias.spots_activos - oe.cantidad_spots_bonificables_cliente)
                        * oc.precio_unitario * 0.16, 2
                    )
            FROM orden_estacion oe
            JOIN orden_cliente oc ON oc.orden_id = oe.orden_id
            CROSS APPLY (
                SELECT COUNT(*) AS spots_activos
                FROM orden_estacion_dia d
                WHERE d.orden_estacion_id = oe.orden_estacion_id AND d.cancelada = 0
            ) AS dias
            WHERE oc.precio_unitario > 0 AND oe.precio_unitario_cliente = 0
            """
        )


def downgrade() -> None:
    # Irreversible a propósito: no hay forma de distinguir, al bajar, qué filas traían
    # el valor original en 0 (server_default de `4c7dfc420fea`) de cuáles el equipo
    # corrigió a mano después de este backfill — downgrade no las regresa a 0.
    pass
