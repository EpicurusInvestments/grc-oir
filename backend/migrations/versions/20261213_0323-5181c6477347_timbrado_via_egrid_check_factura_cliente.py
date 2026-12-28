"""timbrado via egrid check factura cliente

Petición del usuario (2026-12-13): reintroducir el flujo manual de timbrado al lado
del automático vía EGRID (ADR-302) — un check por factura (`timbrado_via_egrid`)
decide cuál de los dos se usa; ver `docs/arquitectura.md`.

Default `True`: no cambia el comportamiento de las facturas que YA están en
`preparada`/`enviada_a_timbrado` hoy — EGRID era el único flujo posible desde el
2026-12-05, así que todo lo existente se backfillea como si ya hubiera elegido EGRID.

Revision ID: 5181c6477347
Revises: e8207d216796
Create Date: 2026-12-13 03:23:01.974811
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# identificadores de revisión, usados por Alembic.
revision: str = '5181c6477347'
down_revision: str | None = 'e8207d216796'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "factura_cliente",
        sa.Column("timbrado_via_egrid", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        with op.batch_alter_table("factura_cliente") as batch_op:
            batch_op.drop_column("timbrado_via_egrid")
    else:
        op.drop_column("factura_cliente", "timbrado_via_egrid")
