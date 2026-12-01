"""pago_cliente factura_egreso indice unico filtrado SQL Server

Bug real encontrado en vivo (no en pytest): `uq_pago_cliente_factura_egreso` se creó
como un UNIQUE constraint liso sobre una columna NULLABLE. SQL Server trata NULL como
un valor más para efectos de un UNIQUE constraint, así que solo admite UN NULL en toda
la columna — el segundo pago normal (`factura_egreso_id IS NULL`, el 99% de los pagos,
que NO son el pago sintético de una Nota de Crédito) ya rompía con "Violation of
UNIQUE KEY constraint" (2627). SQLite sí permite varios NULLs en una columna UNIQUE,
por eso los 41+ pruebas con pytest pasaban sin detectarlo.

Fix: reemplazar el UNIQUE de columna por un índice único FILTRADO
(`WHERE factura_egreso_id IS NOT NULL`) — dentro de los pagos sintéticos de NC sigue
exigiendo unicidad (una NC nunca se aplica dos veces), pero deja de contar los NULLs.

Revision ID: b6f3d5964f94
Revises: 662d28ca5580
Create Date: 2026-11-30 18:41:39.108281
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# identificadores de revisión, usados por Alembic.
revision: str = 'b6f3d5964f94'
down_revision: str | None = '662d28ca5580'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    dialect = op.get_bind().dialect.name

    if dialect == "sqlite":
        with op.batch_alter_table("pago_cliente") as batch_op:
            batch_op.drop_constraint("uq_pago_cliente_factura_egreso", type_="unique")
    else:
        op.drop_constraint(
            "uq_pago_cliente_factura_egreso", "pago_cliente", type_="unique"
        )

    op.create_index(
        "uq_pago_cliente_factura_egreso",
        "pago_cliente",
        ["factura_egreso_id"],
        unique=True,
        mssql_where=sa.text("factura_egreso_id IS NOT NULL"),
        sqlite_where=sa.text("factura_egreso_id IS NOT NULL"),
    )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name

    op.drop_index("uq_pago_cliente_factura_egreso", "pago_cliente")

    if dialect == "sqlite":
        with op.batch_alter_table("pago_cliente") as batch_op:
            batch_op.create_unique_constraint(
                "uq_pago_cliente_factura_egreso", ["factura_egreso_id"]
            )
    else:
        op.create_unique_constraint(
            "uq_pago_cliente_factura_egreso", "pago_cliente", ["factura_egreso_id"]
        )
