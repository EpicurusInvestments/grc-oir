"""version del material en reales

Pendientes 1812 (petición del usuario, 2026-12-21) — "Captura de Reales": columna
nueva `verificacion.orden_estacion_audio_id_real` (nullable, FK a
`orden_estacion_audio`) — qué audio de "Material a Transmitir" de verdad se
transmitió ese día, capturado al avanzar a 2.3. `NULL` = no se capturó explícitamente
(se asume el mismo programado). El front compara este valor contra lo programado
para mostrar "Diferencia en material" — no se persiste ninguna bandera, es derivado.

Revision ID: 974143aea076
Revises: 8dedc455aaeb
Create Date: 2026-12-21 16:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# identificadores de revisión, usados por Alembic.
revision: str = '974143aea076'
down_revision: str | None = '8dedc455aaeb'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        'verificacion',
        sa.Column('orden_estacion_audio_id_real', sa.Uuid(), nullable=True),
    )
    if op.get_bind().dialect.name == 'sqlite':
        with op.batch_alter_table('verificacion') as batch:
            batch.create_foreign_key(
                'fk_verificacion_orden_estacion_audio_real',
                'orden_estacion_audio',
                ['orden_estacion_audio_id_real'], ['orden_estacion_audio_id'],
                ondelete='NO ACTION',
            )
    else:
        op.create_foreign_key(
            'fk_verificacion_orden_estacion_audio_real', 'verificacion', 'orden_estacion_audio',
            ['orden_estacion_audio_id_real'], ['orden_estacion_audio_id'], ondelete='NO ACTION',
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == 'sqlite':
        with op.batch_alter_table('verificacion') as batch:
            batch.drop_constraint(
                'fk_verificacion_orden_estacion_audio_real', type_='foreignkey'
            )
            batch.drop_column('orden_estacion_audio_id_real')
    else:
        op.drop_constraint(
            'fk_verificacion_orden_estacion_audio_real', 'verificacion', type_='foreignkey'
        )
        op.drop_column('verificacion', 'orden_estacion_audio_id_real')
