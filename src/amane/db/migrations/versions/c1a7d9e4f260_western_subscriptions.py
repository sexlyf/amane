"""add independent western subscription tasks and scene list

Revision ID: c1a7d9e4f260
Revises: e3b9a71c5d20
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c1a7d9e4f260"
down_revision: str | Sequence[str] | None = "e3b9a71c5d20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "western_subscription_tasks",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("performer", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("performer_id", sa.Integer(), nullable=True),
        sa.Column("studio", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("studio_id", sa.Integer(), nullable=True),
        sa.Column("tag", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("tag_id", sa.String(length=100), nullable=True),
        sa.Column("date", sa.String(), nullable=False),
        sa.Column("mode", sa.String(length=10), nullable=False, server_default="auto"),
        sa.Column("interval_hours", sa.Integer(), nullable=True),
        sa.Column("auto_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_success_at", sa.DateTime(), nullable=True),
        sa.Column("last_added_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_western_subscription_tasks_date", "western_subscription_tasks", ["date"])
    op.create_index("ix_western_subscription_tasks_mode", "western_subscription_tasks", ["mode"])
    op.create_index("ix_western_subscription_tasks_auto_enabled", "western_subscription_tasks", ["auto_enabled"])
    op.create_index("ix_western_subscription_tasks_last_success_at", "western_subscription_tasks", ["last_success_at"])

    op.create_table(
        "western_subscription_scenes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("task_id", sa.String(), nullable=False),
        sa.Column("theporndb_uuid", sa.String(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("date", sa.String(), nullable=False),
        sa.Column("studio", sa.String(), nullable=False),
        sa.Column("performers", sa.JSON(), nullable=False),
        sa.Column("image_url", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("task_id", "theporndb_uuid", name="uq_western_subscription_scenes_task_uuid"),
    )
    op.create_index("ix_western_subscription_scenes_task_id", "western_subscription_scenes", ["task_id"])
    op.create_index("ix_western_subscription_scenes_date", "western_subscription_scenes", ["date"])
    op.create_index("ix_western_subscription_scenes_studio", "western_subscription_scenes", ["studio"])
    op.create_index(
        "ix_western_subscription_scenes_uuid",
        "western_subscription_scenes",
        [sa.text("lower(theporndb_uuid)")],
    )


def downgrade() -> None:
    op.drop_index("ix_western_subscription_scenes_uuid", table_name="western_subscription_scenes")
    op.drop_index("ix_western_subscription_scenes_studio", table_name="western_subscription_scenes")
    op.drop_index("ix_western_subscription_scenes_date", table_name="western_subscription_scenes")
    op.drop_index("ix_western_subscription_scenes_task_id", table_name="western_subscription_scenes")
    op.drop_table("western_subscription_scenes")
    op.drop_index("ix_western_subscription_tasks_last_success_at", table_name="western_subscription_tasks")
    op.drop_index("ix_western_subscription_tasks_auto_enabled", table_name="western_subscription_tasks")
    op.drop_index("ix_western_subscription_tasks_mode", table_name="western_subscription_tasks")
    op.drop_index("ix_western_subscription_tasks_date", table_name="western_subscription_tasks")
    op.drop_table("western_subscription_tasks")
