from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from amane.parsing import ContentType

if TYPE_CHECKING:
    from amane.db.repository import Repository


@pytest.mark.asyncio(loop_scope="function")
async def test_streaming_uncollected_skips_numbers_already_in_formal_metadata(
    repo: Repository,
) -> None:
    await repo.upsert_metadata(number="123456_01", content_type=ContentType.UNCENSORED, actors=[])

    added = await repo.add_uncollected_streaming_scenes(
        [
            {
                "source": "10musume",
                "number": "123456_01",
                "delivery_date": "2026-12-07",
                "performers": ["演员 A"],
                "poster_path": None,
            }
        ]
    )

    assert added[:4] == (0, 0, 0, 1)
    items, total = await repo.list_uncollected_streaming_scenes(offset=0, limit=30)
    assert total == 0
    assert items == []


@pytest.mark.asyncio(loop_scope="function")
async def test_streaming_uncollected_number_is_global_across_sources(repo: Repository) -> None:
    added = await repo.add_uncollected_streaming_scenes(
        [
            {
                "source": "1pondo",
                "number": "123456_001",
                "delivery_date": "2026-12-07",
                "performers": ["演员 A"],
                "poster_path": None,
            },
            {
                "source": "pacopacomama",
                "number": "123456_001",
                "delivery_date": "2026-12-06",
                "performers": ["演员 B"],
                "poster_path": None,
            },
        ]
    )

    assert added[:4] == (1, 0, 0, 0)
    items, total = await repo.list_uncollected_streaming_scenes(offset=0, limit=30)
    assert total == 1
    assert items[0].number == "123456_001"
    assert items[0].source == "1pondo"


@pytest.mark.asyncio(loop_scope="function")
async def test_streaming_refresh_removes_collected_record_across_sources(repo: Repository) -> None:
    await repo.add_uncollected_streaming_scenes(
        [
            {
                "source": "pacopacomama",
                "number": "123456_002",
                "delivery_date": "",
                "performers": [],
                "poster_path": "uncollected-scenes/streaming/pacopacomama/posters/paco.webp",
            }
        ]
    )
    await repo.upsert_metadata(number="123456_002", content_type=ContentType.UNCENSORED, actors=[])

    deleted, paths = await repo.prune_collected_uncollected_streaming_scenes()

    assert deleted == 1
    assert paths == ["uncollected-scenes/streaming/pacopacomama/posters/paco.webp"]
    items, total = await repo.list_uncollected_streaming_scenes(offset=0, limit=30)
    assert total == 0
    assert items == []


@pytest.mark.asyncio(loop_scope="function")
async def test_streaming_uncollected_filters_match_any_selected_value(repo: Repository) -> None:
    await repo.add_uncollected_streaming_scenes(
        [
            {
                "source": "10musume",
                "number": "123456_03",
                "delivery_date": "",
                "performers": ["演员 A"],
                "poster_path": None,
            },
            {
                "source": "caribbeancom",
                "number": "123456-005",
                "delivery_date": "",
                "performers": ["演员 B"],
                "poster_path": None,
            },
            {
                "source": "1pondo",
                "number": "123456_004",
                "delivery_date": "",
                "performers": ["演员 A"],
                "poster_path": None,
            },
        ]
    )

    items, total = await repo.list_uncollected_streaming_scenes(
        offset=0,
        limit=30,
        source=["10musume", "caribbeancom"],
        performer=["演员 A", "演员 B"],
    )

    assert total == 2
    assert {item.source for item in items} == {"10musume", "caribbeancom"}


@pytest.mark.asyncio(loop_scope="function")
async def test_heyzo_uncollected_legacy_number_is_upgraded_to_four_digits(repo: Repository) -> None:
    await repo.add_uncollected_streaming_scenes(
        [
            {
                "source": "heyzo",
                "number": "HEYZO-39",
                "delivery_date": "2026-12-07",
                "performers": ["演员 A"],
                "poster_path": None,
            }
        ]
    )

    result = await repo.add_uncollected_streaming_scenes(
        [
            {
                "source": "heyzo",
                "number": "HEYZO-0039",
                "delivery_date": "2026-12-08",
                "performers": ["演员 B"],
                "poster_path": "uncollected-scenes/streaming/heyzo/posters/updated.webp",
            }
        ]
    )

    assert result[:4] == (0, 0, 1, 0)
    items, total = await repo.list_uncollected_streaming_scenes(
        offset=0,
        limit=30,
        source="heyzo",
    )
    assert total == 1
    assert items[0].number == "HEYZO-0039"
    assert items[0].poster_path == "uncollected-scenes/streaming/heyzo/posters/updated.webp"
