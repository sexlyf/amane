"""use ThePornDB numeric actor IDs for western build status

Revision ID: f4c8a2d9e671
Revises: e3b9a71c5d20
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f4c8a2d9e671"
down_revision: str | None = "e3b9a71c5d20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("uncollected_scene_actor_builds", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("identity_key", sa.String(), nullable=True))

    op.execute(
        "UPDATE uncollected_scene_actor_builds "
        "SET identity_key = 'name:' || actor_name"
    )
    # Preserve old Western build marks only when the local actor has a numeric
    # ThePornDB ID. UUID-shaped legacy values are deliberately not promoted.
    op.execute(
        """
        UPDATE uncollected_scene_actor_builds
        SET identity_key = 'theporndb:' || (
            SELECT json_extract(actors.provider_ids, '$.theporndb')
            FROM actors
            WHERE actors.name = uncollected_scene_actor_builds.actor_name
        )
        WHERE mode = 'western'
          AND EXISTS (
              SELECT 1
              FROM actors
              WHERE actors.name = uncollected_scene_actor_builds.actor_name
                AND CAST(json_extract(actors.provider_ids, '$.theporndb') AS TEXT) <> ''
                AND CAST(json_extract(actors.provider_ids, '$.theporndb') AS TEXT) NOT GLOB '*[^0-9]*'
          )
        """
    )
    op.execute(
        """
        DELETE FROM uncollected_scene_actor_builds
        WHERE id NOT IN (
            SELECT MIN(id)
            FROM uncollected_scene_actor_builds
            GROUP BY mode, identity_key
        )
        """
    )

    with op.batch_alter_table("uncollected_scene_actor_builds", recreate="always") as batch_op:
        batch_op.alter_column("identity_key", existing_type=sa.String(), nullable=False)
        batch_op.drop_constraint("uq_uncollected_scene_actor_builds_mode_actor", type_="unique")
        batch_op.create_unique_constraint(
            "uq_uncollected_scene_actor_builds_mode_identity",
            ["mode", "identity_key"],
        )
        batch_op.create_index("ix_uncollected_scene_actor_builds_identity_key", ["identity_key"])


def downgrade() -> None:
    op.execute(
        """
        DELETE FROM uncollected_scene_actor_builds
        WHERE id NOT IN (
            SELECT MIN(id)
            FROM uncollected_scene_actor_builds
            GROUP BY mode, actor_name
        )
        """
    )
    with op.batch_alter_table("uncollected_scene_actor_builds", recreate="always") as batch_op:
        batch_op.drop_index("ix_uncollected_scene_actor_builds_identity_key")
        batch_op.drop_constraint("uq_uncollected_scene_actor_builds_mode_identity", type_="unique")
        batch_op.drop_column("identity_key")
        batch_op.create_unique_constraint(
            "uq_uncollected_scene_actor_builds_mode_actor",
            ["mode", "actor_name"],
        )
