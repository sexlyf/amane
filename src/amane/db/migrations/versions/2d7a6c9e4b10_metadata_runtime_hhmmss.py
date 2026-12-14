"""store metadata runtime as HH:MM:SS instead of integer minutes

Revision ID: 2d7a6c9e4b10
Revises: f4c8a2d9e671
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2d7a6c9e4b10"
down_revision: str | None = "f4c8a2d9e671"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # SQLite's INTEGER affinity still accepts text; convert values before rebuilding
    # the column so every existing minute value survives as an exact clock duration.
    op.execute(
        """
        UPDATE metadata
        SET runtime = printf(
            '%02d:%02d:00',
            CAST(runtime / 60 AS INTEGER),
            CAST(runtime % 60 AS INTEGER)
        )
        WHERE runtime IS NOT NULL
        """
    )
    with op.batch_alter_table("metadata", recreate="always") as batch_op:
        batch_op.alter_column(
            "runtime",
            existing_type=sa.Integer(),
            type_=sa.String(),
            existing_nullable=True,
        )


def downgrade() -> None:
    # Keep the same half-up minute rule used by the NFO exporter.
    op.execute(
        """
        UPDATE metadata
        SET runtime = (
            CAST(substr(runtime, 1, instr(runtime, ':') - 1) AS INTEGER) * 60
            + CAST(substr(runtime, instr(runtime, ':') + 1, 2) AS INTEGER)
            + CASE
                WHEN CAST(substr(runtime, -2) AS INTEGER) >= 30 THEN 1
                ELSE 0
              END
        )
        WHERE runtime IS NOT NULL
        """
    )
    with op.batch_alter_table("metadata", recreate="always") as batch_op:
        batch_op.alter_column(
            "runtime",
            existing_type=sa.String(),
            type_=sa.Integer(),
            existing_nullable=True,
        )
