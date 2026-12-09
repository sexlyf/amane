from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from amane.db.repository import Repository


@pytest.mark.asyncio(loop_scope="function")
async def test_western_uncollected_filters_match_any_selected_value(repo: Repository) -> None:
    scenes = [
        ("uuid-a", "Studio A", "演员 A"),
        ("uuid-b", "Studio B", "演员 B"),
        ("uuid-c", "Studio C", "演员 A"),
    ]
    for uuid, studio, performer in scenes:
        await repo.add_uncollected_scene(
            theporndb_uuid=uuid,
            title="",
            date="",
            studio=studio,
            performers=[{"name": performer, "official_gender": None}],
            image_url=None,
        )

    items, total = await repo.list_uncollected_scenes(
        offset=0,
        limit=30,
        performer=["演员 A", "演员 B"],
        studio=["Studio A", "Studio B"],
    )

    assert total == 2
    assert {item.theporndb_uuid for item in items} == {"uuid-a", "uuid-b"}
