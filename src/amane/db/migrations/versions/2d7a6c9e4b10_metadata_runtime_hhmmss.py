"""store metadata runtime as HH:MM:SS instead of integer minutes

Revision ID: 2d7a6c9e4b10
Revises: f4c8a2d9e671
Create Date: 2026-12-14
"""

import json
import math
import re
from collections.abc import Callable, Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2d7a6c9e4b10"
down_revision: str | None = "f4c8a2d9e671"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CLOCK_RE = re.compile(r"^(?P<hours>\d+):(?P<minutes>\d{1,2}):(?P<seconds>\d{1,2})$")


def _minutes_to_clock(value: object) -> object:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if _CLOCK_RE.fullmatch(stripped):
            return stripped
        try:
            value = float(stripped)
        except ValueError:
            return value
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        return value
    total_seconds = math.floor(value * 60 + 0.5)
    if total_seconds <= 0:
        return None
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def _clock_to_minutes(value: object) -> object:
    if not isinstance(value, str):
        return value
    match = _CLOCK_RE.fullmatch(value.strip())
    if match is None:
        return value
    hours = int(match.group("hours"))
    minutes = int(match.group("minutes"))
    seconds = int(match.group("seconds"))
    if minutes > 59 or seconds > 59:
        return value
    total_seconds = hours * 3600 + minutes * 60 + seconds
    return (total_seconds + 30) // 60 if total_seconds > 0 else None


def _convert_raw_runtimes(connection: sa.Connection, converter: Callable[[object], object]) -> None:
    """Keep per-source raw snapshots in the same runtime unit as Metadata."""
    rows = connection.execute(sa.text("SELECT id, raw FROM metadata WHERE raw IS NOT NULL")).all()
    for row in rows:
        raw_value = row.raw
        try:
            raw = json.loads(raw_value) if isinstance(raw_value, str) else raw_value
        except TypeError, ValueError:
            continue
        if not isinstance(raw, dict):
            continue
        changed = False
        for source_data in raw.values():
            if isinstance(source_data, dict) and "runtime" in source_data:
                converted = converter(source_data["runtime"])
                if converted != source_data["runtime"]:
                    source_data["runtime"] = converted
                    changed = True
        if changed:
            connection.execute(
                sa.text("UPDATE metadata SET raw = :raw WHERE id = :id"),
                {"raw": json.dumps(raw, ensure_ascii=False), "id": row.id},
            )


def _restore_metadata_indexes() -> None:
    """SQLite batch table recreation can alter or drop expression and partial indexes."""
    for name in (
        "ix_metadata_number_lookup",
        "ix_metadata_number_non_western",
        "ix_metadata_western_theporndb_uuid",
        "ix_metadata_updated_at_id",
    ):
        op.execute(sa.text(f"DROP INDEX IF EXISTS {name}"))
    op.execute(sa.text("CREATE INDEX ix_metadata_number_lookup ON metadata (number COLLATE NOCASE)"))
    op.execute(
        sa.text(
            "CREATE UNIQUE INDEX ix_metadata_number_non_western "
            "ON metadata (number COLLATE NOCASE) WHERE content_type != 'WESTERN'"
        )
    )
    op.execute(
        sa.text(
            "CREATE UNIQUE INDEX ix_metadata_western_theporndb_uuid "
            "ON metadata (lower(theporndb_uuid)) "
            "WHERE content_type = 'WESTERN' AND theporndb_uuid IS NOT NULL"
        )
    )
    op.execute(sa.text("CREATE INDEX ix_metadata_updated_at_id ON metadata (updated_at DESC, id)"))


def upgrade() -> None:
    connection = op.get_bind()
    # Convert the primary field and every per-source snapshot before changing the
    # column type. Raw snapshots are JSON and must follow the same unit contract.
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
    _convert_raw_runtimes(connection, _minutes_to_clock)
    with op.batch_alter_table("metadata", recreate="always") as batch_op:
        batch_op.alter_column(
            "runtime",
            existing_type=sa.Integer(),
            type_=sa.String(),
            existing_nullable=True,
        )
    _restore_metadata_indexes()


def downgrade() -> None:
    connection = op.get_bind()
    _convert_raw_runtimes(connection, _clock_to_minutes)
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
    _restore_metadata_indexes()
