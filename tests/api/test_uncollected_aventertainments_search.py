from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from amane.api.routes.uncollected_aventertainments import (
    AventertainmentsBuildRequest,
    _search_aventertainments,
)


@pytest.mark.asyncio
async def test_aventertainments_search_rejects_mixed_actor_and_tag() -> None:
    request = AventertainmentsBuildRequest(performer="椎名みゆ", tag="中文标签")

    with pytest.raises(HTTPException) as error:
        await _search_aventertainments(request, SimpleNamespace())

    assert error.value.status_code == 422
    assert error.value.detail == "无码DVD模式下禁止演员和TAG混合检索，请选择任一一个建档。"


@pytest.mark.asyncio
async def test_aventertainments_actor_search_uses_actor_name_directly(monkeypatch) -> None:
    captured: list[dict[str, str]] = []

    async def fake_fetch(runtime, params):
        captured.append(params)
        return {"HEY-222": {"number": "HEY-222", "performers": ["椎名みゆ"], "poster_url": None}}

    monkeypatch.setattr(
        "amane.api.routes.uncollected_aventertainments._fetch_result_pages",
        fake_fetch,
    )
    results = await _search_aventertainments(
        AventertainmentsBuildRequest(performer="椎名みゆ"),
        SimpleNamespace(),
    )

    assert captured == [
        {"_path": "/dvd/idoldetail", "lang": "2", "cat": "29", "idol": "椎名みゆ"}
    ]
    assert list(results) == ["HEY-222"]
