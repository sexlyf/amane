"""merge score normalization and uncollected-scene actor migration heads

Revision ID: 4a8c2d1e7f90
Revises: e23ae9ca4a36, 8a7d3c2e1f90
Create Date: 2026-12-01

评分量表迁移与未收录作品演员建档迁移来自两条独立分支.
此合并迁移只汇合版本图, 不执行数据或结构变更.
"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "4a8c2d1e7f90"
down_revision: str | Sequence[str] | None = ("e23ae9ca4a36", "8a7d3c2e1f90")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
