from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from tests.helpers import alembic_config

if TYPE_CHECKING:
    from amane.db.repository import Repository


@pytest.mark.asyncio(loop_scope="function")
async def test_actor_build_status_is_independent_per_mode(repo: Repository) -> None:
    await repo.record_uncollected_scene_actor_build("Same Display Name", "dmm")
    await repo.record_uncollected_scene_actor_build("Same Display Name", "heyzo")
    await repo.record_uncollected_scene_actor_build("Same Display Name", "western", 101)
    await repo.record_uncollected_scene_actor_build("Same Display Name", "western", 102)

    assert await repo.has_uncollected_scene_actor_build("Same Display Name", "dmm")
    assert await repo.has_uncollected_scene_actor_build("Same Display Name", "heyzo")
    assert await repo.has_uncollected_scene_actor_build("", "western", 101)
    assert await repo.has_uncollected_scene_actor_build("", "western", 102)
    assert not await repo.has_uncollected_scene_actor_build("Same Display Name", "western")
    assert not await repo.has_uncollected_scene_actor_build("Different Display Name", "dmm")
    assert not await repo.has_uncollected_scene_actor_build("same display name", "dmm")


@pytest.fixture
def alembic_cfg(tmp_path: Path) -> Config:
    return alembic_config(tmp_path / "actor-build-status.db")


def test_actor_build_status_migration_preserves_legacy_western_rows(alembic_cfg: Config) -> None:
    command.upgrade(alembic_cfg, "8a7d3c2e1f90")

    url = alembic_cfg.get_main_option("sqlalchemy.url")
    assert url is not None
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO uncollected_scene_actor_builds (actor_name, created_at) "
                "VALUES ('Legacy Actor', CURRENT_TIMESTAMP)"
            )
        )

    command.upgrade(alembic_cfg, "head")

    with engine.begin() as conn:
        inspector = inspect(conn)
        columns = inspector.get_columns("uncollected_scene_actor_builds")
        assert {"mode", "actor_name", "identity_key"} <= {column["name"] for column in columns}
        mode_column = next(column for column in columns if column["name"] == "mode")
        assert mode_column["default"] is None

        unique_constraints = inspector.get_unique_constraints("uncollected_scene_actor_builds")
        assert any(
            constraint["name"] == "uq_uncollected_scene_actor_builds_mode_identity"
            and constraint["column_names"] == ["mode", "identity_key"]
            for constraint in unique_constraints
        )
        indexes = {index["name"] for index in inspector.get_indexes("uncollected_scene_actor_builds")}
        assert "ix_uncollected_scene_actor_builds_mode" in indexes
        assert "ix_uncollected_scene_actor_builds_identity_key" in indexes

        assert (
            conn.execute(
                text("SELECT mode FROM uncollected_scene_actor_builds WHERE actor_name = 'Legacy Actor'")
            ).scalar_one()
            == "western"
        )

        conn.execute(
            text(
                "INSERT INTO uncollected_scene_actor_builds (mode, actor_name, identity_key, created_at) "
                "VALUES ('dmm', 'Legacy Actor', 'name:Legacy Actor', CURRENT_TIMESTAMP)"
            )
        )
        with pytest.raises(IntegrityError):
            conn.execute(
                text(
                    "INSERT INTO uncollected_scene_actor_builds (mode, actor_name, identity_key, created_at) "
                    "VALUES ('dmm', 'Legacy Actor', 'name:Legacy Actor', CURRENT_TIMESTAMP)"
                )
            )

    engine.dispose()


def test_actor_build_status_migration_uses_numeric_ids_and_deduplicates(alembic_cfg: Config) -> None:
    command.upgrade(alembic_cfg, "a3c1e7b9d240")

    url = alembic_cfg.get_main_option("sqlalchemy.url")
    assert url is not None
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO actors (name, gender, provider_ids, created_at, updated_at)
                VALUES
                    ('Numeric Actor A', 'UNKNOWN', '{"theporndb":"12345"}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
                    ('Numeric Actor B', 'UNKNOWN', '{"theporndb":"12345"}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
                    ('UUID Actor', 'UNKNOWN', '{"theporndb":"550e8400-e29b-41d4-a716-446655440000"}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO uncollected_scene_actor_builds (mode, actor_name, created_at)
                VALUES
                    ('western', 'Numeric Actor A', CURRENT_TIMESTAMP),
                    ('western', 'Numeric Actor B', CURRENT_TIMESTAMP),
                    ('dmm', 'Numeric Actor A', CURRENT_TIMESTAMP),
                    ('western', 'UUID Actor', CURRENT_TIMESTAMP),
                    ('western', 'Actor Without Profile', CURRENT_TIMESTAMP)
                """
            )
        )

    command.upgrade(alembic_cfg, "head")

    with engine.begin() as conn:
        rows = conn.execute(
            text(
                """
                SELECT actor_name, identity_key
                FROM uncollected_scene_actor_builds
                WHERE mode = 'western'
                ORDER BY id
                """
            )
        ).all()
        assert rows == [
            ("Numeric Actor A", "theporndb:12345"),
            ("UUID Actor", "name:UUID Actor"),
            ("Actor Without Profile", "name:Actor Without Profile"),
        ]

        assert (
            conn.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM uncollected_scene_actor_builds
                    WHERE mode = 'western' AND identity_key = 'theporndb:12345'
                    """
                )
            ).scalar_one()
            == 1
        )
        assert (
            conn.execute(
                text(
                    """
                    SELECT identity_key
                    FROM uncollected_scene_actor_builds
                    WHERE mode = 'dmm' AND actor_name = 'Numeric Actor A'
                    """
                )
            ).scalar_one()
            == 'name:Numeric Actor A'
        )

        with pytest.raises(IntegrityError):
            with conn.begin_nested():
                conn.execute(
                    text(
                        """
                        INSERT INTO uncollected_scene_actor_builds
                            (mode, actor_name, identity_key, created_at)
                        VALUES ('western', 'Another Alias', 'theporndb:12345', CURRENT_TIMESTAMP)
                        """
                    )
                )

    engine.dispose()

