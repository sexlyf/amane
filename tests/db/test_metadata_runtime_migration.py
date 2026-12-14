"""Migration: convert metadata and cached source runtimes from minutes to HH:MM:SS."""

import json
from pathlib import Path

from alembic import command
from sqlalchemy import create_engine, inspect, text

from tests.helpers import alembic_config


def _assert_metadata_indexes(conn) -> None:
    rows = conn.execute(
        text("SELECT name, sql FROM sqlite_master WHERE type = 'index' AND tbl_name = 'metadata'")
    ).all()
    indexes = {name: sql or "" for name, sql in rows}
    assert "ix_metadata_number_lookup" in indexes
    assert "COLLATE NOCASE" in indexes["ix_metadata_number_lookup"]
    assert "ix_metadata_number_non_western" in indexes
    assert "content_type != 'WESTERN'" in indexes["ix_metadata_number_non_western"]
    assert "ix_metadata_western_theporndb_uuid" in indexes
    assert "lower(theporndb_uuid)" in indexes["ix_metadata_western_theporndb_uuid"]
    assert "ix_metadata_updated_at_id" in indexes
    assert "updated_at DESC" in indexes["ix_metadata_updated_at_id"]


def test_metadata_runtime_and_raw_snapshots_migrate_to_clock_format(tmp_path: Path) -> None:
    cfg = alembic_config(tmp_path / "runtime.db")
    command.upgrade(cfg, "f4c8a2d9e671")
    url = cfg.get_main_option("sqlalchemy.url")
    assert url is not None
    engine = create_engine(url)

    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO metadata (number, runtime, raw, created_at, updated_at) "
                "VALUES (:number, :runtime, :raw, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {
                "number": "RUNTIME-95",
                "runtime": 95,
                "raw": json.dumps(
                    {
                        "javdb": {"runtime": 95},
                        "theporndb": {"runtime": 0},
                        "empty": {"title": "No runtime"},
                    }
                ),
            },
        )

    command.upgrade(cfg, "head")

    with engine.connect() as conn:
        columns = {column["name"]: column for column in inspect(conn).get_columns("metadata")}
        assert "VARCHAR" in str(columns["runtime"]["type"]).upper()
        runtime, raw = conn.execute(text("SELECT runtime, raw FROM metadata WHERE number = 'RUNTIME-95'")).one()
        _assert_metadata_indexes(conn)
    assert runtime == "01:35:00"
    raw_data = json.loads(raw) if isinstance(raw, str) else raw
    assert raw_data["javdb"]["runtime"] == "01:35:00"
    assert raw_data["theporndb"]["runtime"] is None
    assert raw_data["empty"]["title"] == "No runtime"
    engine.dispose()


def test_metadata_runtime_downgrade_uses_half_up_rounding(tmp_path: Path) -> None:
    cfg = alembic_config(tmp_path / "runtime-downgrade.db")
    command.upgrade(cfg, "head")
    url = cfg.get_main_option("sqlalchemy.url")
    assert url is not None
    engine = create_engine(url)

    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO metadata (number, runtime, raw, created_at, updated_at) "
                "VALUES (:number, :runtime, :raw, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {
                "number": "RUNTIME-DOWNGRADE",
                "runtime": "01:35:30",
                "raw": json.dumps({"javdb": {"runtime": "01:35:30"}}),
            },
        )

    command.downgrade(cfg, "f4c8a2d9e671")

    with engine.connect() as conn:
        runtime, raw = conn.execute(text("SELECT runtime, raw FROM metadata WHERE number = 'RUNTIME-DOWNGRADE'")).one()
        _assert_metadata_indexes(conn)
    assert runtime == 96
    raw_data = json.loads(raw) if isinstance(raw, str) else raw
    assert raw_data["javdb"]["runtime"] == 96
    engine.dispose()
