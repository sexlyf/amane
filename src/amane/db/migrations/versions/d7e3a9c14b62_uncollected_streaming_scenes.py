"""persist isolated streaming uncollected scenes

Revision ID: d7e3a9c14b62
Revises: c9d1e4f7a2b8
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d7e3a9c14b62"
down_revision: str | None = "c9d1e4f7a2b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "uncollected_streaming_scenes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("number", sa.String(), nullable=False),
        sa.Column("delivery_date", sa.String(), nullable=False),
        sa.Column("performers", sa.JSON(), nullable=False),
        sa.Column("poster_path", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source",
            "number",
            name="uq_uncollected_streaming_scenes_source_number",
        ),
    )
    op.create_index(
        op.f("ix_uncollected_streaming_scenes_source"),
        "uncollected_streaming_scenes",
        ["source"],
        unique=False,
    )
    op.create_index(
        op.f("ix_uncollected_streaming_scenes_number"),
        "uncollected_streaming_scenes",
        ["number"],
        unique=False,
    )
    op.create_index(
        op.f("ix_uncollected_streaming_scenes_delivery_date"),
        "uncollected_streaming_scenes",
        ["delivery_date"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_uncollected_streaming_scenes_delivery_date"),
        table_name="uncollected_streaming_scenes",
    )
    op.drop_index(
        op.f("ix_uncollected_streaming_scenes_number"),
        table_name="uncollected_streaming_scenes",
    )
    op.drop_index(
        op.f("ix_uncollected_streaming_scenes_source"),
        table_name="uncollected_streaming_scenes",
    )
    op.drop_table("uncollected_streaming_scenes")
