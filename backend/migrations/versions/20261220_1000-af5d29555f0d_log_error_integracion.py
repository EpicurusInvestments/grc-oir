"""bitacora de errores de integracion externa (log_error_integracion)

Bitácora de errores de integración (petición del usuario, 2026-12-20): una fila por
cada error real reportado por una integración externa (hoy: EGRID), ya sea detectado
por una acción interactiva del usuario (botón Timbrar/Cancelar) o por un job del
scheduler. Solo persistencia por ahora, SIN pantalla (igual que `job_ejecucion`): se
consulta directo en base de datos.

Revision ID: af5d29555f0d
Revises: bf9295914a07
Create Date: 2026-12-20 10:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mssql

# identificadores de revisión, usados por Alembic.
revision: str = 'af5d29555f0d'
down_revision: str | None = 'bf9295914a07'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "log_error_integracion",
        sa.Column("log_error_integracion_id", sa.Uuid(), nullable=False),
        sa.Column("sistema", sa.Unicode(length=50), nullable=False),
        sa.Column("operacion", sa.Unicode(length=50), nullable=False),
        sa.Column("entidad_tipo", sa.Unicode(length=50), nullable=False),
        sa.Column("entidad_id", sa.Uuid(), nullable=True),
        sa.Column("documento", sa.Unicode(length=50), nullable=True),
        sa.Column("mensaje", sa.Unicode(length=500), nullable=False),
        sa.Column("detalle_tecnico", sa.UnicodeText(), nullable=True),
        sa.Column("origen", sa.Unicode(length=20), nullable=False),
        sa.Column("job_nombre", sa.Unicode(length=100), nullable=True),
        sa.Column("usuario_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime().with_variant(mssql.DATETIME2(), "mssql"), nullable=False
        ),
        sa.CheckConstraint(
            "origen IN ('interactivo', 'job')", name="ck_log_error_integracion_origen"
        ),
        sa.ForeignKeyConstraint(
            ["usuario_id"],
            ["usuario.usuario_id"],
            name="fk_log_error_integracion_usuario",
            ondelete="NO ACTION",
        ),
        sa.PrimaryKeyConstraint("log_error_integracion_id"),
    )
    op.create_index(
        op.f("ix_log_error_integracion_entidad"),
        "log_error_integracion",
        ["entidad_tipo", "entidad_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_log_error_integracion_entidad"), table_name="log_error_integracion"
    )
    op.drop_table("log_error_integracion")
