from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from amane.db.repository import Repository


@pytest.mark.asyncio(loop_scope="function")
async def test_dmm_uncollected_data_does_not_intersect_formal_metadata(repo: Repository) -> None:
    await repo.upsert_metadata(number="ABP-123", actors=[])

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

    assert added[:4] == (1, 0, 0, 0)
    deleted, paths = await repo.prune_collected_uncollected_dmm_scenes()
    assert (deleted, paths) == (0, [])
    items, total = await repo.list_uncollected_dmm_scenes(offset=0, limit=30)
    assert total == 1
    assert items[0].number == "ABP-123"
