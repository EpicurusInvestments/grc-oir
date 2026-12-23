"""tarifa de cliente por estacion

Feature "Tarifa de Cliente por Estación" (petición del usuario, 2026-12-21): la tarifa
al cliente (precio por spot), sus spots bonificables y los montos derivados
(subtotal/IVA/total) se mueven de `OrdenCliente` (una sola tarifa por toda la orden) a
`OrdenEstacion` (una tarifa propia por cada estación), porque en la práctica cada
emisora negocia un precio distinto con el mismo anunciante. Ver docstrings de
`app/modules/ordenes/orden_cliente.py`/`orden_estacion.py` para el detalle de diseño
(rollup de OrdenCliente, fórmulas, congelamiento de edición).

- `orden_estacion`: nuevas columnas `precio_unitario_cliente`,
  `cantidad_spots_bonificables_cliente`, `subtotal_venta`, `iva_venta`, `total_venta`
  (con sus CHECK, mismo criterio que ya tenían en `orden_cliente`). Se agregan con
  `server_default='0'` para las filas ya existentes — no hay forma honesta de
  reconstruir la tarifa de venta histórica por estación a partir de una sola tarifa de
  orden ya repartida; se deja en 0, consultable/corregible a mano si hiciera falta.
- `orden_cliente`:
  - Se quita `observaciones_predefinidas` (combo sin catálogo real detrás, desapareció
    de la pantalla).
  - `observaciones_libres` se renombra a `notas_facturacion` (cambia de propósito: ya
    no es una nota interna de la orden, es la nota que ve Facturación al preparar el
    CFDI, capturada en el Cierre).
  - El CHECK `total_spots > 0` se relaja a `total_spots >= 0`: ahora es un rollup de
    las OrdenEstacion hijas, y una OC recién creada sin ninguna OE todavía
    legítimamente tiene total_spots=0.

Revision ID: 4c7dfc420fea
Revises: 46c08d0e4213
Create Date: 2026-12-21 12:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# identificadores de revisión, usados por Alembic.
revision: str = '4c7dfc420fea'
down_revision: str | None = '46c08d0e4213'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ── orden_estacion: columnas nuevas (tarifa de VENTA por estación) ───────────
    op.add_column(
        'orden_estacion',
        sa.Column(
            'precio_unitario_cliente', sa.Numeric(12, 2), nullable=False, server_default='0'
        ),
    )
    op.add_column(
        'orden_estacion',
        sa.Column(
            'cantidad_spots_bonificables_cliente',
            sa.Integer(),
            nullable=False,
            server_default='0',
        ),
    )
    op.add_column(
        'orden_estacion',
        sa.Column('subtotal_venta', sa.Numeric(14, 2), nullable=False, server_default='0'),
    )
    op.add_column(
        'orden_estacion',
        sa.Column('iva_venta', sa.Numeric(14, 2), nullable=False, server_default='0'),
    )
    op.add_column(
        'orden_estacion',
        sa.Column('total_venta', sa.Numeric(14, 2), nullable=False, server_default='0'),
    )

    # SQLite no soporta ALTER TABLE ... ADD CONSTRAINT fuera del batch mode (recrea la
    # tabla); SQL Server sí lo soporta directo. Mismo criterio que el resto del proyecto
    # (skill migraciones-sqlserver). Las columnas/CHECK ya existentes de orden_estacion
    # sobreviven a la recreación vía reflection (verificado en migraciones previas).
    if op.get_bind().dialect.name == 'sqlite':
        with op.batch_alter_table('orden_estacion') as batch:
            batch.create_check_constraint(
                'ck_orden_estacion_precio_unitario_cliente', 'precio_unitario_cliente >= 0'
            )
            batch.create_check_constraint(
                'ck_orden_estacion_spots_bonificables_cliente',
                'cantidad_spots_bonificables_cliente >= 0',
            )
            batch.create_check_constraint('ck_orden_estacion_subtotal_venta', 'subtotal_venta >= 0')
            batch.create_check_constraint('ck_orden_estacion_iva_venta', 'iva_venta >= 0')
            batch.create_check_constraint('ck_orden_estacion_total_venta', 'total_venta >= 0')
    else:
        op.create_check_constraint(
            'ck_orden_estacion_precio_unitario_cliente',
            'orden_estacion',
            'precio_unitario_cliente >= 0',
        )
        op.create_check_constraint(
            'ck_orden_estacion_spots_bonificables_cliente',
            'orden_estacion',
            'cantidad_spots_bonificables_cliente >= 0',
        )
        op.create_check_constraint(
            'ck_orden_estacion_subtotal_venta', 'orden_estacion', 'subtotal_venta >= 0'
        )
        op.create_check_constraint(
            'ck_orden_estacion_iva_venta', 'orden_estacion', 'iva_venta >= 0'
        )
        op.create_check_constraint(
            'ck_orden_estacion_total_venta', 'orden_estacion', 'total_venta >= 0'
        )

    # ── orden_cliente: quitar/renombrar observaciones, relajar CHECK de total_spots ──
    if op.get_bind().dialect.name == 'sqlite':
        with op.batch_alter_table('orden_cliente') as batch:
            batch.drop_column('observaciones_predefinidas')
            batch.alter_column(
                'observaciones_libres', new_column_name='notas_facturacion'
            )
            batch.drop_constraint('ck_orden_cliente_total_spots', type_='check')
            batch.create_check_constraint(
                'ck_orden_cliente_total_spots', 'total_spots >= 0'
            )
    else:
        op.drop_column('orden_cliente', 'observaciones_predefinidas')
        op.alter_column(
            'orden_cliente', 'observaciones_libres', new_column_name='notas_facturacion'
        )
        op.drop_constraint('ck_orden_cliente_total_spots', 'orden_cliente', type_='check')
        op.create_check_constraint(
            'ck_orden_cliente_total_spots', 'orden_cliente', 'total_spots >= 0'
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == 'sqlite':
        with op.batch_alter_table('orden_cliente') as batch:
            batch.drop_constraint('ck_orden_cliente_total_spots', type_='check')
            batch.create_check_constraint(
                'ck_orden_cliente_total_spots', 'total_spots > 0'
            )
            batch.alter_column(
                'notas_facturacion', new_column_name='observaciones_libres'
            )
            batch.add_column(sa.Column('observaciones_predefinidas', sa.UnicodeText(), nullable=True))
    else:
        op.drop_constraint('ck_orden_cliente_total_spots', 'orden_cliente', type_='check')
        op.create_check_constraint(
            'ck_orden_cliente_total_spots', 'orden_cliente', 'total_spots > 0'
        )
        op.alter_column(
            'orden_cliente', 'notas_facturacion', new_column_name='observaciones_libres'
        )
        op.add_column(
            'orden_cliente', sa.Column('observaciones_predefinidas', sa.UnicodeText(), nullable=True)
        )

    if op.get_bind().dialect.name == 'sqlite':
        with op.batch_alter_table('orden_estacion') as batch:
            batch.drop_constraint('ck_orden_estacion_total_venta', type_='check')
            batch.drop_constraint('ck_orden_estacion_iva_venta', type_='check')
            batch.drop_constraint('ck_orden_estacion_subtotal_venta', type_='check')
            batch.drop_constraint('ck_orden_estacion_spots_bonificables_cliente', type_='check')
            batch.drop_constraint('ck_orden_estacion_precio_unitario_cliente', type_='check')
    else:
        op.drop_constraint('ck_orden_estacion_total_venta', 'orden_estacion', type_='check')
        op.drop_constraint('ck_orden_estacion_iva_venta', 'orden_estacion', type_='check')
        op.drop_constraint('ck_orden_estacion_subtotal_venta', 'orden_estacion', type_='check')
        op.drop_constraint(
            'ck_orden_estacion_spots_bonificables_cliente', 'orden_estacion', type_='check'
        )
        op.drop_constraint(
            'ck_orden_estacion_precio_unitario_cliente', 'orden_estacion', type_='check'
        )

    op.drop_column('orden_estacion', 'total_venta')
    op.drop_column('orden_estacion', 'iva_venta')
    op.drop_column('orden_estacion', 'subtotal_venta')
    op.drop_column('orden_estacion', 'cantidad_spots_bonificables_cliente')
    op.drop_column('orden_estacion', 'precio_unitario_cliente')
