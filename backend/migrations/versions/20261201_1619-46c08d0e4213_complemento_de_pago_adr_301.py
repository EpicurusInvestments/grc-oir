"""complemento de pago (ADR-301)

Revision ID: 46c08d0e4213
Revises: b6f3d5964f94
Create Date: 2026-12-01 16:19:19.693676
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mssql

# identificadores de revisión, usados por Alembic.
revision: str = '46c08d0e4213'
down_revision: str | None = 'b6f3d5964f94'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Revisado a mano: el autogenerate detectó además deriva preexistente de índices/tablas
# de F0 en la BD de desarrollo local (`_alembic_tmp_constantes_sistema`,
# `log_envio_correo_orden_estacion`, índices de `contrato`/`marca`/`requisicion`) — ya
# documentada como pendiente en `docs/modulos/f2-facturacion/f2-facturacion.md`
# ("Deriva de índices en tablas de F0"), sin relación con este cambio. Se descarta todo
# eso y se deja SOLO la tabla nueva.


def upgrade() -> None:
    op.create_table(
        'complemento_pago',
        sa.Column('complemento_pago_id', sa.Uuid(), nullable=False),
        sa.Column('pago_cliente_id', sa.Uuid(), nullable=False),
        sa.Column('estatus_complemento_pago', sa.Unicode(length=30), nullable=False),
        sa.Column('folio_fiscal_sat', sa.Unicode(length=50), nullable=True),
        sa.Column('fecha_timbrado', sa.Date().with_variant(sa.DATE(), 'mssql'), nullable=True),
        sa.Column('serie_timbrado', sa.Unicode(length=50), nullable=True),
        sa.Column('xml_path', sa.Unicode(length=500), nullable=True),
        sa.Column('pdf_path', sa.Unicode(length=500), nullable=True),
        sa.Column('created_by', sa.Uuid(), nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime().with_variant(mssql.DATETIME2(), 'mssql'),
            nullable=False,
        ),
        sa.Column(
            'updated_at',
            sa.DateTime().with_variant(mssql.DATETIME2(), 'mssql'),
            nullable=True,
        ),
        sa.CheckConstraint(
            "estatus_complemento_pago IN ('preparado', 'enviado_a_timbrado', 'timbrado')",
            name='ck_complemento_pago_estatus',
        ),
        sa.ForeignKeyConstraint(
            ['created_by'], ['usuario.usuario_id'],
            name='fk_complemento_pago_created_by', ondelete='NO ACTION',
        ),
        sa.ForeignKeyConstraint(
            ['pago_cliente_id'], ['pago_cliente.pago_cliente_id'],
            name='fk_complemento_pago_pago_cliente', ondelete='NO ACTION',
        ),
        sa.PrimaryKeyConstraint('complemento_pago_id'),
        sa.UniqueConstraint('pago_cliente_id'),
    )


def downgrade() -> None:
    op.drop_table('complemento_pago')
