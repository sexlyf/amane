"""move WESTERN stable identities onto metadata records

Revision ID: 9b7e1d4a6c20
Revises: 4a8c2d1e7f90
Create Date: 2026-12-04
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9b7e1d4a6c20"
down_revision: str | None = "4a8c2d1e7f90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _append_unique(values: list[str], candidate: object) -> None:
    if not isinstance(candidate, str):
        return
    value = candidate.strip()
    if value and value.casefold() not in {item.casefold() for item in values}:
        values.append(value)


def upgrade() -> None:
    op.add_column(
        "metadata",
        sa.Column("oshashes", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )
    op.add_column(
        "metadata",
        sa.Column("file_115_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )

    connection = op.get_bind()
    metadata_rows = connection.execute(sa.text("SELECT id FROM metadata WHERE content_type = 'WESTERN'")).all()
    for (metadata_id,) in metadata_rows:
        oshashes: list[str] = []
        file_115_ids: list[str] = []

        # 先迁移原通用身份表；OSHASH 不限数量，115ID 按确认时间保留最近两个。
        identity_rows = connection.execute(
            sa.text(
                "SELECT identity_type, identity_value FROM media_identities "
                "WHERE metadata_id = :metadata_id "
                "ORDER BY updated_at ASC, id ASC"
            ),
            {"metadata_id": metadata_id},
        ).all()
        for identity_type, identity_value in identity_rows:
            if identity_type == "LOCAL_OSHASH":
                _append_unique(oshashes, identity_value)
            elif identity_type == "115_FILE_ID":
                _append_unique(file_115_ids, identity_value)

        # 旧 OSHASH 也可能只存在于文件行；将其提升到 Metadata，之后删除文件行不再丢身份。
        file_rows = connection.execute(
            sa.text(
                "SELECT oshash FROM media_files WHERE metadata_id = :metadata_id "
                "AND oshash IS NOT NULL ORDER BY id ASC"
            ),
            {"metadata_id": metadata_id},
        ).all()
        for (oshash,) in file_rows:
            _append_unique(oshashes, oshash)

        file_115_ids = file_115_ids[-2:]
        connection.execute(
            sa.text(
                "UPDATE metadata SET oshashes = :oshashes, file_115_ids = :file_115_ids "
                "WHERE id = :metadata_id"
            ),
            {
                "metadata_id": metadata_id,
                "oshashes": json.dumps(oshashes, ensure_ascii=False),
                "file_115_ids": json.dumps(file_115_ids, ensure_ascii=False),
            },
        )

    # 新代码只从 Metadata 字段读写身份；旧通用身份表不再保留。
    op.drop_index("ix_media_identities_metadata_id", table_name="media_identities")
    op.drop_index("ix_media_identities_type_value", table_name="media_identities")
    op.drop_table("media_identities")


def downgrade() -> None:
    op.create_table(
        "media_identities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("metadata_id", sa.Integer(), sa.ForeignKey("metadata.id", ondelete="CASCADE"), nullable=False),
        sa.Column("identity_type", sa.String(), nullable=False),
        sa.Column("identity_value", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_media_identities_type_value",
        "media_identities",
        ["identity_type", sa.text("lower(identity_value)")],
    )
    op.create_index("ix_media_identities_metadata_id", "media_identities", ["metadata_id"])
    connection = op.get_bind()
    metadata_rows = connection.execute(
        sa.text("SELECT id, oshashes, file_115_ids FROM metadata")
    ).all()
    for metadata_id, raw_oshashes, raw_115_ids in metadata_rows:
        for identity_type, raw_values in (
            ("LOCAL_OSHASH", raw_oshashes),
            ("115_FILE_ID", raw_115_ids),
        ):
            try:
                values = json.loads(raw_values) if isinstance(raw_values, str) else (raw_values or [])
            except (TypeError, ValueError):
                values = []
            for value in values if isinstance(values, list) else []:
                if isinstance(value, str) and value.strip():
                    connection.execute(
                        sa.text(
                            "INSERT INTO media_identities "
                            "(metadata_id, identity_type, identity_value, created_at, updated_at) "
                            "VALUES (:metadata_id, :identity_type, :identity_value, "
                            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                        ),
                        {
                            "metadata_id": metadata_id,
                            "identity_type": identity_type,
                            "identity_value": value,
                        },
                    )
    op.drop_column("metadata", "file_115_ids")
    op.drop_column("metadata", "oshashes")
