"""cierre: documentos adicionales y check por conducto de agencia

Pendientes 1812 (petición del usuario, 2026-12-21) — "Cambios en el Cierre de la
orden":

- Tabla nueva `orden_cliente_documento`: documentos adicionales (cualquier formato
  salvo ejecutables/scripts) subidos en el Cierre, lista plana sin concepto de
  "default" ni orden (mismo criterio que `orden_estacion_evidencia`).
- `orden_cliente.facturacion_por_conducto_agencia` (BOOLEAN, default False): checkbox
  capturado en el Cierre — Facturación lo lee para agregar la nota "Por conducto de
  <agencia>" en `observaciones_adicionales` de la FacturaCliente.

Revision ID: 8dedc455aaeb
Revises: 4c7dfc420fea
Create Date: 2026-12-21 15:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mssql

# identificadores de revisión, usados por Alembic.
revision: str = '8dedc455aaeb'
down_revision: str | None = '4c7dfc420fea'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        'orden_cliente',
        sa.Column(
            'facturacion_por_conducto_agencia',
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )

    op.create_table(
        'orden_cliente_documento',
        sa.Column('orden_cliente_documento_id', sa.Uuid(), nullable=False),
        sa.Column('orden_id', sa.Uuid(), nullable=False),
        sa.Column('ref', sa.Unicode(length=500), nullable=False),
        sa.Column('nombre_archivo', sa.Unicode(length=150), nullable=False),
        sa.Column(
            'created_at', sa.DateTime().with_variant(mssql.DATETIME2(), 'mssql'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ['orden_id'], ['orden_cliente.orden_id'],
            name='fk_orden_cliente_documento_orden_cliente', ondelete='NO ACTION',
        ),
        sa.PrimaryKeyConstraint('orden_cliente_documento_id'),
    )
    op.create_index(
        'ix_orden_cliente_documento_orden_id',
        'orden_cliente_documento',
        ['orden_id'],
    )


def downgrade() -> None:
    op.drop_index(
        'ix_orden_cliente_documento_orden_id',
        table_name='orden_cliente_documento',
    )
    op.drop_table('orden_cliente_documento')

    if op.get_bind().dialect.name == 'sqlite':
        with op.batch_alter_table('orden_cliente') as batch:
            batch.drop_column('facturacion_por_conducto_agencia')
    else:
        op.drop_column('orden_cliente', 'facturacion_por_conducto_agencia')
