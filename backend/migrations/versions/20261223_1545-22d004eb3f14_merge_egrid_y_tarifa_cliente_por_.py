"""merge egrid y tarifa cliente por estacion

Revision ID: 22d004eb3f14
Revises: af5d29555f0d, 974143aea076
Create Date: 2026-12-23 15:45:13.430493
"""
from __future__ import annotations

from collections.abc import Sequence

# identificadores de revisión, usados por Alembic.
revision: str = '22d004eb3f14'
down_revision: str | None = ('af5d29555f0d', '974143aea076')
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
