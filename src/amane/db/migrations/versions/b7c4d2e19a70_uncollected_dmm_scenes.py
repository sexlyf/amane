"""persist DMM uncollected AV scenes separately

Revision ID: b7c4d2e19a70
Revises: a6f3c9d21b80
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7c4d2e19a70"
down_revision: str | None = "a6f3c9d21b80"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "uncollected_dmm_scenes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("number", sa.String(), nullable=False),
        sa.Column("delivery_date", sa.String(), nullable=False),
        sa.Column("performers", sa.JSON(), nullable=False),
        sa.Column("poster_path", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("number", name="uq_uncollected_dmm_scenes_number"),
    )
    op.create_index(op.f("ix_uncollected_dmm_scenes_number"), "uncollected_dmm_scenes", ["number"], unique=False)
    op.create_index(
        op.f("ix_uncollected_dmm_scenes_delivery_date"),
        "uncollected_dmm_scenes",
        ["delivery_date"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_uncollected_dmm_scenes_delivery_date"), table_name="uncollected_dmm_scenes")
    op.drop_index(op.f("ix_uncollected_dmm_scenes_number"), table_name="uncollected_dmm_scenes")
    op.drop_table("uncollected_dmm_scenes")
