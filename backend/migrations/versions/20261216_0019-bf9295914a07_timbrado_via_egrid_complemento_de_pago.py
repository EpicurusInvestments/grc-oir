"""timbrado via egrid complemento de pago

Petición del usuario (2026-12-16): extiende el timbrado real vía EGRID (ADR-302) al
Complemento de Pago — mismo check por documento que ya tiene `FacturaCliente`
(`facturado_en_sistema_externo`), pero aquí SÍ como columna nueva: no existe en
`ComplementoPago` ningún campo previo con significado compatible que reusar
(`PagoCliente.pagado_en_sistema_externo` ya significa otra cosa).

Se agregan `timbrado_via_egrid` (BIT NOT NULL DEFAULT 1 — mismo criterio que
`5181c6477347`: no cambia el comportamiento de los complementos que ya están en
`preparado`/`enviado_a_timbrado` hoy) y `ultimo_error_timbrado` (NVARCHAR(500) NULL,
mismo criterio que `FacturaCliente.ultimo_error_timbrado`).

Revision ID: bf9295914a07
Revises: 74caf29590ab
Create Date: 2026-12-16 00:19:57.235521
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# identificadores de revisión, usados por Alembic.
revision: str = 'bf9295914a07'
down_revision: str | None = '74caf29590ab'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "complemento_pago",
        sa.Column("timbrado_via_egrid", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "complemento_pago",
        sa.Column("ultimo_error_timbrado", sa.Unicode(length=500), nullable=True),
    )


def _drop_default_constraint_mssql(tabla: str, columna: str) -> None:
    """Ver `74caf29590ab`: `server_default` en SQL Server crea un DEFAULT CONSTRAINT
    con nombre autogenerado que hay que soltar antes del `DROP COLUMN`."""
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


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("complemento_pago") as batch_op:
            batch_op.drop_column("ultimo_error_timbrado")
            batch_op.drop_column("timbrado_via_egrid")
    else:
        op.drop_column("complemento_pago", "ultimo_error_timbrado")
        _drop_default_constraint_mssql("complemento_pago", "timbrado_via_egrid")
        op.drop_column("complemento_pago", "timbrado_via_egrid")
