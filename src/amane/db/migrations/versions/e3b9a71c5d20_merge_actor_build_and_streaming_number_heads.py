"""merge actor build status and streaming number migration heads

Revision ID: e3b9a71c5d20
Revises: b7a6c9d2e4f1, f17a6c2d9e40
Create Date: 2026-12-09
"""

from collections.abc import Sequence

revision: str = "e3b9a71c5d20"
down_revision: str | Sequence[str] | None = ("b7a6c9d2e4f1", "f17a6c2d9e40")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
