"""Migration: remove Agent sessions and make Saved Queries independent."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from tests.helpers import alembic_config


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    return alembic_config(tmp_path / "remove-agent-sessions.db")


def test_saved_queries_survive_without_agent_session_dependency(cfg: Config) -> None:
    command.upgrade(cfg, "9b7e1d4a6c20")
    url = cfg.get_main_option("sqlalchemy.url")
    assert url is not None
    engine = create_engine(url)

    with engine.begin() as conn:
        session_id = conn.execute(
            text(
                "INSERT INTO agent_sessions (title, status, created_at, updated_at) "
                "VALUES ('legacy', 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        ).lastrowid
        assert session_id is not None

        conn.execute(
            text(
                "INSERT INTO saved_queries "
                "(name, description, sql, entity, session_id, persisted, created_at, updated_at) "
                "VALUES "
                "('temporary', '', 'SELECT 1', 'data', :session_id, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP), "
                "('saved', 'keep me', 'SELECT 2', 'data', NULL, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"session_id": session_id},
        )

    command.upgrade(cfg, "head")

    with engine.begin() as conn:
        inspector = inspect(conn)
        assert "agent_sessions" not in inspector.get_table_names()
        columns = {column["name"] for column in inspector.get_columns("saved_queries")}
        assert "session_id" not in columns
        assert "persisted" not in columns
        rows = conn.execute(
            text("SELECT name, description FROM saved_queries ORDER BY name")
        ).all()
        assert rows == [("saved", "keep me")]
        assert inspector.get_foreign_keys("saved_queries") == []

    command.downgrade(cfg, "9b7e1d4a6c20")
    with engine.begin() as conn:
        inspector = inspect(conn)
        assert "agent_sessions" in inspector.get_table_names()
        columns = {column["name"]: column for column in inspector.get_columns("saved_queries")}
        assert columns["persisted"]["nullable"] is False
        assert columns["persisted"]["default"] is None
        rows = conn.execute(
            text("SELECT name, persisted, session_id FROM saved_queries ORDER BY name")
        ).all()
        assert rows == [("saved", 1, None)]

    engine.dispose()
