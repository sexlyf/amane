"""scope actor build status by mode

Revision ID: b7a6c9d2e4f1
Revises: 8a7d3c2e1f90
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7a6c9d2e4f1"
down_revision: str | None = "8a7d3c2e1f90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Existing records were only written by the ThePornDB flow; preserve them as Western.
    with op.batch_alter_table("uncollected_scene_actor_builds", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("mode", sa.String(), nullable=False, server_default="western"))
        batch_op.drop_constraint("uq_uncollected_scene_actor_builds_actor_name", type_="unique")
        batch_op.create_unique_constraint(
            "uq_uncollected_scene_actor_builds_mode_actor",
            ["mode", "actor_name"],
        )
        batch_op.create_index("ix_uncollected_scene_actor_builds_mode", ["mode"])

    # Rebuild once more to remove the temporary migration default. SQLite does not
    # support ALTER COLUMN ... DROP DEFAULT, so this must also use batch mode.
    with op.batch_alter_table("uncollected_scene_actor_builds", recreate="always") as batch_op:
        batch_op.alter_column(
            "mode",
            existing_type=sa.String(),
            existing_nullable=False,
            server_default=None,
        )


def downgrade() -> None:
    op.execute(
        """
        DELETE FROM uncollected_scene_actor_builds
        WHERE id NOT IN (
            SELECT MIN(id) FROM uncollected_scene_actor_builds GROUP BY actor_name
        )
        """
    )
    with op.batch_alter_table("uncollected_scene_actor_builds", recreate="always") as batch_op:
        batch_op.drop_index("ix_uncollected_scene_actor_builds_mode")
        batch_op.drop_constraint("uq_uncollected_scene_actor_builds_mode_actor", type_="unique")
        batch_op.drop_column("mode")
        batch_op.create_unique_constraint(
            "uq_uncollected_scene_actor_builds_actor_name",
            ["actor_name"],
        )
