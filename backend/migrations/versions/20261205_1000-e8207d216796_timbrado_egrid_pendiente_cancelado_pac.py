"""timbrado real via EGRID: estado pendiente_cancelado_pac + candado/bitacora de jobs

Timbrado real vía EGRID (petición del usuario, 2026-12-05):
- `factura_cliente.estado_facturacion` gana el valor `pendiente_cancelado_pac`
  (CANCELADA es asíncrona una vez que la factura ya está timbrada — ver
  `docs/arquitectura.md`, ADR "Timbrado real vía EGRID").
- `ultimo_error_timbrado`/`ultimo_error_cancelacion`: el mensaje exacto que EGRID
  regresó la última vez que rechazó un envío/una cancelación, para mostrarlo tal cual.
- `job_lock`/`job_ejecucion`: candado anti-duplicado y bitácora de corridas del
  scheduler de jobs (`app/jobs/`) — mismo criterio de auditoría que pide CLAUDE.md §6
  para cualquier proceso automático.

Revision ID: e8207d216796
Revises: 46c08d0e4213
Create Date: 2026-12-05 10:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mssql

# identificadores de revisión, usados por Alembic.
revision: str = 'e8207d216796'
down_revision: str | None = '46c08d0e4213'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ESTADOS_SIN_PENDIENTE_CANCELADO_PAC = (
    "estado_facturacion IN ('preparada', 'enviada_a_timbrado', 'timbrada', 'entregada', "
    "'cobrada', 'cancelada')"
)
_ESTADOS_CON_PENDIENTE_CANCELADO_PAC = (
    "estado_facturacion IN ('preparada', 'enviada_a_timbrado', 'timbrada', 'entregada', "
    "'pendiente_cancelado_pac', 'cobrada', 'cancelada')"
)


def upgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        with op.batch_alter_table("factura_cliente") as batch_op:
            batch_op.drop_constraint("ck_factura_cliente_estado", type_="check")
            batch_op.create_check_constraint(
                "ck_factura_cliente_estado", _ESTADOS_CON_PENDIENTE_CANCELADO_PAC
            )
            batch_op.add_column(sa.Column("ultimo_error_timbrado", sa.Unicode(length=500), nullable=True))
            batch_op.add_column(sa.Column("ultimo_error_cancelacion", sa.Unicode(length=500), nullable=True))
    else:
        op.drop_constraint("ck_factura_cliente_estado", "factura_cliente", type_="check")
        op.create_check_constraint(
            "ck_factura_cliente_estado", "factura_cliente", _ESTADOS_CON_PENDIENTE_CANCELADO_PAC
        )
        op.add_column(
            "factura_cliente",
            sa.Column("ultimo_error_timbrado", sa.Unicode(length=500), nullable=True),
        )
        op.add_column(
            "factura_cliente",
            sa.Column("ultimo_error_cancelacion", sa.Unicode(length=500), nullable=True),
        )

    op.create_table(
        "job_lock",
        sa.Column("job_nombre", sa.Unicode(length=100), nullable=False),
        sa.Column("tomado_en", sa.DateTime().with_variant(mssql.DATETIME2(), "mssql"), nullable=False),
        sa.Column("vence_en", sa.DateTime().with_variant(mssql.DATETIME2(), "mssql"), nullable=False),
        sa.PrimaryKeyConstraint("job_nombre"),
    )
    op.create_table(
        "job_ejecucion",
        sa.Column("job_ejecucion_id", sa.Uuid(), nullable=False),
        sa.Column("job_nombre", sa.Unicode(length=100), nullable=False),
        sa.Column("inicio", sa.DateTime().with_variant(mssql.DATETIME2(), "mssql"), nullable=False),
        sa.Column("fin", sa.DateTime().with_variant(mssql.DATETIME2(), "mssql"), nullable=True),
        sa.Column("procesados", sa.Integer(), nullable=False),
        sa.Column("fallidos", sa.Integer(), nullable=False),
        sa.Column("error", sa.UnicodeText(), nullable=True),
        sa.PrimaryKeyConstraint("job_ejecucion_id"),
    )
    op.create_index(
        op.f("ix_job_ejecucion_job_nombre"), "job_ejecucion", ["job_nombre"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_job_ejecucion_job_nombre"), table_name="job_ejecucion")
    op.drop_table("job_ejecucion")
    op.drop_table("job_lock")

    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        with op.batch_alter_table("factura_cliente") as batch_op:
            batch_op.drop_column("ultimo_error_cancelacion")
            batch_op.drop_column("ultimo_error_timbrado")
            batch_op.drop_constraint("ck_factura_cliente_estado", type_="check")
            batch_op.create_check_constraint(
                "ck_factura_cliente_estado", _ESTADOS_SIN_PENDIENTE_CANCELADO_PAC
            )
    else:
        op.drop_column("factura_cliente", "ultimo_error_cancelacion")
        op.drop_column("factura_cliente", "ultimo_error_timbrado")
        op.drop_constraint("ck_factura_cliente_estado", "factura_cliente", type_="check")
        op.create_check_constraint(
            "ck_factura_cliente_estado", "factura_cliente", _ESTADOS_SIN_PENDIENTE_CANCELADO_PAC
        )
