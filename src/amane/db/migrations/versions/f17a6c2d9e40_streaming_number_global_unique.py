"""deduplicate streaming uncollected scenes globally by number

Revision ID: f17a6c2d9e40
Revises: d7e3a9c14b62
Create Date: 2026-12-07
"""

import json
from collections import OrderedDict
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f17a6c2d9e40"
down_revision: str | None = "d7e3a9c14b62"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    connection = op.get_bind()
    rows = (
        connection.execute(
            sa.text(
                "SELECT id, number, delivery_date, performers, poster_path "
                "FROM uncollected_streaming_scenes "
                "ORDER BY CASE WHEN poster_path IS NULL OR poster_path = '' THEN 1 ELSE 0 END, id"
            )
        )
        .mappings()
        .all()
    )

    grouped: OrderedDict[str, list] = OrderedDict()
    for row in rows:
        grouped.setdefault(str(row["number"]), []).append(row)

    for duplicates in grouped.values():
        if len(duplicates) < 2:
            continue
        keeper = duplicates[0]
        performers: list[str] = []
        for row in duplicates:
            raw = row["performers"]
            try:
                values = json.loads(raw) if isinstance(raw, str) else raw
            except TypeError, ValueError:
                values = []
            if isinstance(values, list):
                for name in values:
                    if isinstance(name, str) and name.strip() and name not in performers:
                        performers.append(name)
        delivery_date = next((str(row["delivery_date"]) for row in duplicates if row["delivery_date"]), "")
        connection.execute(
            sa.text(
                "UPDATE uncollected_streaming_scenes "
                "SET performers = :performers, delivery_date = :delivery_date "
                "WHERE id = :id"
            ),
            {
                "performers": json.dumps(performers, ensure_ascii=False),
                "delivery_date": delivery_date,
                "id": keeper["id"],
            },
        )
        duplicate_ids = [int(row["id"]) for row in duplicates[1:]]
        connection.execute(
            sa.text("DELETE FROM uncollected_streaming_scenes WHERE id IN :ids").bindparams(
                sa.bindparam("ids", expanding=True)
            ),
            {"ids": duplicate_ids},
        )

    with op.batch_alter_table("uncollected_streaming_scenes") as batch_op:
        batch_op.drop_constraint(
            "uq_uncollected_streaming_scenes_source_number",
            type_="unique",
        )
        batch_op.create_unique_constraint(
            "uq_uncollected_streaming_scenes_number",
            ["number"],
        )


def downgrade() -> None:
    # The former source+number key cannot be restored if two source rows shared a number.
    with op.batch_alter_table("uncollected_streaming_scenes") as batch_op:
        batch_op.drop_constraint("uq_uncollected_streaming_scenes_number", type_="unique")
        batch_op.create_unique_constraint(
            "uq_uncollected_streaming_scenes_source_number",
            ["source", "number"],
        )
