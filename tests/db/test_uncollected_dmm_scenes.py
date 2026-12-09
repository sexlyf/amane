from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from amane.parsing import ContentType

if TYPE_CHECKING:
    from amane.db.repository import Repository


@pytest.mark.asyncio(loop_scope="function")
async def test_dmm_uncollected_skips_numbers_already_in_formal_metadata(repo: Repository) -> None:
    await repo.upsert_metadata(number="ABP-123", content_type=ContentType.CENSORED, actors=[])

    added = await repo.add_uncollected_dmm_scenes(
        [
            {
                "number": "ABP-123",
                "delivery_date": "2026-12-07",
                "performers": ["演员 A"],
                "poster_path": None,
            }
        ]
    )

    assert added[:4] == (0, 0, 0, 1)
    deleted, paths = await repo.prune_collected_uncollected_dmm_scenes()
    assert (deleted, paths) == (0, [])
    items, total = await repo.list_uncollected_dmm_scenes(offset=0, limit=30)
    assert total == 0
    assert items == []


@pytest.mark.asyncio(loop_scope="function")
async def test_dmm_refresh_removes_only_collected_uncollected_record(repo: Repository) -> None:
    await repo.add_uncollected_dmm_scenes(
        [
            {
                "number": "ABP-124",
                "delivery_date": "",
                "performers": [],
                "poster_path": "uncollected-scenes/dmm/posters/dmm.webp",
            }
        ]
    )
    await repo.upsert_metadata(number="ABP-124", content_type=ContentType.CENSORED, actors=[])

    deleted, paths = await repo.prune_collected_uncollected_dmm_scenes()

    assert deleted == 1
    assert paths == ["uncollected-scenes/dmm/posters/dmm.webp"]
    items, total = await repo.list_uncollected_dmm_scenes(offset=0, limit=30)
    assert total == 0
    assert items == []


@pytest.mark.asyncio(loop_scope="function")
async def test_dmm_uncollected_filters_match_any_selected_value(repo: Repository) -> None:
    await repo.add_uncollected_dmm_scenes(
        [
            {"number": "ABP-124", "delivery_date": "", "performers": ["演员 A"], "poster_path": None},
            {"number": "SSIS-125", "delivery_date": "", "performers": ["演员 B"], "poster_path": None},
            {"number": "IPX-126", "delivery_date": "", "performers": ["演员 A"], "poster_path": None},
        ]
    )

    items, total = await repo.list_uncollected_dmm_scenes(
        offset=0,
        limit=30,
        performer=["演员 A", "演员 B"],
        number_prefix=["ABP", "SSIS"],
    )

    assert total == 2
    assert {item.number for item in items} == {"ABP-124", "SSIS-125"}
