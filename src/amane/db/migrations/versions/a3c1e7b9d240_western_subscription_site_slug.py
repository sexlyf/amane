"""persist ThePornDB site slug for western subscription queries

Revision ID: a3c1e7b9d240
Revises: c1a7d9e4f260
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3c1e7b9d240"
down_revision: str | Sequence[str] | None = "c1a7d9e4f260"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("western_subscription_tasks", sa.Column("studio_slug", sa.String(length=200), nullable=True))


def downgrade() -> None:
    op.drop_column("western_subscription_tasks", "studio_slug")
