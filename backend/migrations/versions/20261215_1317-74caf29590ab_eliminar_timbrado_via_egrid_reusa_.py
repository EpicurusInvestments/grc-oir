"""eliminar timbrado via egrid reusa facturado en sistema externo

Petición del usuario (2026-12-15): el control automático/manual de timbrado vía EGRID
("Timbrar vía EGRID (automático)", migración `5181c6477347`) se reubica al detalle de
la factura reusando `FacturaCliente.facturado_en_sistema_externo` (ya existente,
ADR-248) en vez de mantener una columna aparte — "no crear campos nuevos, usar el que
ya existe". Semántica INVERTIDA respecto a `timbrado_via_egrid`: apagado (default,
`facturado_en_sistema_externo = False`) → automático vía EGRID; prendido → manual.

Se elimina la columna `timbrado_via_egrid` por completo.

`timbrado_via_egrid` se creó con `server_default=sa.true()` (migración `5181c6477347`):
en SQL Server eso genera un DEFAULT CONSTRAINT con nombre autogenerado que bloquea el
`DROP COLUMN` si no se suelta antes (mismo caso que `d5e6f7a8b9c0_f2_facturado_en_
sistema_externo.py` — reutiliza el mismo helper `_drop_default_constraint_mssql`).

Revision ID: 74caf29590ab
Revises: 5181c6477347
Create Date: 2026-12-15 13:17:46.439321
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# identificadores de revisión, usados por Alembic.
revision: str = '74caf29590ab'
down_revision: str | None = '5181c6477347'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _drop_default_constraint_mssql(tabla: str, columna: str) -> None:
    """Ver docstring del módulo: `server_default` en SQL Server crea un DEFAULT
    CONSTRAINT con nombre autogenerado que hay que soltar antes del `DROP COLUMN`."""
    op.execute(
        f"""
        DECLARE @constraint_name NVARCHAR(200)
        SELECT @constraint_name = dc.name
        FROM sys.default_constraints dc
        JOIN sys.columns c
            ON c.default_object_id = dc.object_id AND c.object_id = dc.parent_object_id
        WHERE dc.parent_object_id = OBJECT_ID('{tabla}') AND c.name = '{columna}'
        IF @constraint_name IS NOT NULL
            EXEC('ALTER TABLE {tabla} DROP CONSTRAINT ' + @constraint_name)
        """
    )


def upgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        with op.batch_alter_table("factura_cliente") as batch_op:
            batch_op.drop_column("timbrado_via_egrid")
    else:
        _drop_default_constraint_mssql("factura_cliente", "timbrado_via_egrid")
        op.drop_column("factura_cliente", "timbrado_via_egrid")


def downgrade() -> None:
    op.add_column(
        "factura_cliente",
        sa.Column("timbrado_via_egrid", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
