from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from amane.parsing import ContentType

if TYPE_CHECKING:
    from amane.db.repository import Repository


@pytest.mark.asyncio(loop_scope="function")
async def test_aventertainments_uncollected_scene_lifecycle(repo: Repository) -> None:
    added = await repo.add_uncollected_aventertainments_scenes(
        [
            {
                "number": "hey-222",
                "performers": ["天音りん", "臼井さと美"],
                "poster_path": "uncollected-scenes/aventertainments/posters/example.webp",
            }
        ]
    )
    assert added[:4] == (1, 0, 0, 0)

    items, total = await repo.list_uncollected_aventertainments_scenes(
        offset=0,
        limit=30,
        performer="天音りん",
    )
    assert total == 1
    assert items[0].number == "HEY-222"
    assert items[0].performers == ["天音りん", "臼井さと美"]

    repeated = await repo.add_uncollected_aventertainments_scenes(
        [{"number": "HEY-222", "performers": ["天音りん"], "poster_path": None}]
    )
    assert repeated[:4] == (0, 0, 1, 0)

    updated = await repo.add_uncollected_aventertainments_scenes(
        [
            {
                "number": "HEY-222",
                "performers": ["咲乃柑菜"],
                "poster_path": "uncollected-scenes/aventertainments/posters/replaced.webp",
            }
        ],
        full_update=True,
    )
    assert updated[:4] == (0, 1, 1, 0)
    assert updated[4] == ["uncollected-scenes/aventertainments/posters/example.webp"]

    items, total = await repo.list_uncollected_aventertainments_scenes(offset=0, limit=30)
    assert total == 1
    assert items[0].performers == ["咲乃柑菜"]

    deleted, poster_path = await repo.delete_uncollected_aventertainments_scene("hey-222")
    assert deleted is True
    assert poster_path == "uncollected-scenes/aventertainments/posters/replaced.webp"
    assert await repo.list_uncollected_aventertainments_numbers() == set()


@pytest.mark.asyncio(loop_scope="function")
async def test_aventertainments_uncollected_skips_numbers_already_in_formal_metadata(
    repo: Repository,
) -> None:
    await repo.upsert_metadata(number="HEYZO-223", content_type=ContentType.UNCENSORED, actors=[])

    added = await repo.add_uncollected_aventertainments_scenes(
        [{"number": "HEYZO-223", "performers": ["演员 A"], "poster_path": None}]
    )

    assert added[:4] == (0, 0, 0, 1)
    deleted, paths = await repo.prune_collected_uncollected_aventertainments_scenes()
    assert (deleted, paths) == (0, [])
    items, total = await repo.list_uncollected_aventertainments_scenes(offset=0, limit=30)
    assert total == 0
    assert items == []


@pytest.mark.asyncio(loop_scope="function")
async def test_aventertainments_refresh_removes_only_collected_uncollected_record(repo: Repository) -> None:
    await repo.add_uncollected_aventertainments_scenes(
        [
            {
                "number": "HEYZO-224",
                "performers": [],
                "poster_path": "uncollected-scenes/aventertainments/posters/ave.webp",
            }
        ]
    )
    await repo.upsert_metadata(number="HEYZO-224", content_type=ContentType.UNCENSORED, actors=[])

    deleted, paths = await repo.prune_collected_uncollected_aventertainments_scenes()

    assert deleted == 1
    assert paths == ["uncollected-scenes/aventertainments/posters/ave.webp"]
    items, total = await repo.list_uncollected_aventertainments_scenes(offset=0, limit=30)
    assert total == 0
    assert items == []


@pytest.mark.asyncio(loop_scope="function")
async def test_aventertainments_uncollected_filters_match_any_selected_value(
    repo: Repository,
) -> None:
    await repo.add_uncollected_aventertainments_scenes(
        [
            {"number": "HEY-225", "performers": ["演员 A"], "poster_path": None},
            {"number": "ABC-226", "performers": ["演员 B"], "poster_path": None},
            {"number": "XYZ-227", "performers": ["演员 A"], "poster_path": None},
        ]
    )

    items, total = await repo.list_uncollected_aventertainments_scenes(
        offset=0,
        limit=30,
        performer=["演员 A", "演员 B"],
        number_prefix=["HEY", "ABC"],
    )

    assert total == 2
    assert {item.number for item in items} == {"HEY-225", "ABC-226"}
