"""remove Agent sessions and detach saved queries

Revision ID: a6f3c9d21b80
Revises: 9b7e1d4a6c20
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a6f3c9d21b80"
down_revision: str | None = "9b7e1d4a6c20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Non-persisted rows were temporary Agent-session artifacts, not user-saved presets.
    op.execute(sa.text("DELETE FROM saved_queries WHERE persisted = 0"))

    # Saved Query is now a standalone feature and no longer references Agent sessions.
    with op.batch_alter_table(
        "saved_queries",
        naming_convention={
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        },
    ) as batch_op:
        batch_op.drop_constraint("fk_saved_queries_session_id_agent_sessions", type_="foreignkey")
        batch_op.drop_index("ix_saved_queries_session_id")
        batch_op.drop_index("ix_saved_queries_persisted")
        batch_op.drop_column("session_id")
        batch_op.drop_column("persisted")

    op.drop_index(op.f("ix_agent_sessions_status"), table_name="agent_sessions")
    op.drop_table("agent_sessions")


def downgrade() -> None:
    op.create_table(
        "agent_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_agent_sessions_status"), "agent_sessions", ["status"], unique=False)

    with op.batch_alter_table("saved_queries") as batch_op:
        batch_op.add_column(sa.Column("session_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("persisted", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch_op.create_foreign_key(
            "fk_saved_queries_session_id_agent_sessions",
            "agent_sessions",
            ["session_id"],
            ["id"],
        )
        batch_op.create_index("ix_saved_queries_session_id", ["session_id"], unique=False)
        batch_op.create_index("ix_saved_queries_persisted", ["persisted"], unique=False)

    # SQLite 需要 batch rebuild 才能恢复原列的「无 server default」定义.
    with op.batch_alter_table("saved_queries") as batch_op:
        batch_op.alter_column("persisted", existing_type=sa.Boolean(), server_default=None)
