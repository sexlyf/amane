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

    assert await repo.has_uncollected_scene_actor_build("Same Display Name", "dmm")
    assert await repo.has_uncollected_scene_actor_build("Same Display Name", "heyzo")
    assert not await repo.has_uncollected_scene_actor_build("Same Display Name", "western")
    assert not await repo.has_uncollected_scene_actor_build("Different Display Name", "dmm")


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
        columns = {column["name"] for column in inspect(conn).get_columns("uncollected_scene_actor_builds")}
        assert {"mode", "actor_name"} <= columns
        assert (
            conn.execute(
                text("SELECT mode FROM uncollected_scene_actor_builds WHERE actor_name = 'Legacy Actor'")
            ).scalar_one()
            == "western"
        )

        conn.execute(
            text(
                "INSERT INTO uncollected_scene_actor_builds (mode, actor_name, created_at) "
                "VALUES ('dmm', 'Legacy Actor', CURRENT_TIMESTAMP)"
            )
        )
        with pytest.raises(IntegrityError):
            conn.execute(
                text(
                    "INSERT INTO uncollected_scene_actor_builds (mode, actor_name, created_at) "
                    "VALUES ('dmm', 'Legacy Actor', CURRENT_TIMESTAMP)"
                )
            )

    engine.dispose()
