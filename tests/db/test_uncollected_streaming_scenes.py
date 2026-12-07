from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from amane.db.repository import Repository


@pytest.mark.asyncio(loop_scope="function")
async def test_streaming_uncollected_data_does_not_intersect_formal_metadata(
    repo: Repository,
) -> None:
    await repo.upsert_metadata(number="123456_01", actors=[])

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

    assert added[:3] == (1, 0, 0)
    items, total = await repo.list_uncollected_streaming_scenes(offset=0, limit=30)
    assert total == 1
    assert items[0].source == "10musume"
    assert items[0].number == "123456_01"
    assert items[0].delivery_date == "2026-12-07"
