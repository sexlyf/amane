"""persist AVEntertainments uncollected DVD scenes

Revision ID: c9d1e4f7a2b8
Revises: b7c4d2e19a70
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9d1e4f7a2b8"
down_revision: str | None = "b7c4d2e19a70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "uncollected_aventertainments_scenes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("number", sa.String(), nullable=False),
        sa.Column("performers", sa.JSON(), nullable=False),
        sa.Column("poster_path", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("number", name="uq_uncollected_aventertainments_scenes_number"),
    )
    op.create_index(
        op.f("ix_uncollected_aventertainments_scenes_number"),
        "uncollected_aventertainments_scenes",
        ["number"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_uncollected_aventertainments_scenes_number"),
        table_name="uncollected_aventertainments_scenes",
    )
    op.drop_table("uncollected_aventertainments_scenes")
