from typing import Any

import pytest
from fastapi import HTTPException

from amane.api.routes.theporndb_scenes import _API_PAGE_SIZE, _fetch_api_pages


class FakeResponse:
    def __init__(self, payload: dict[str, Any]):
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return self.payload


class FakeClient:
    def __init__(self, payloads: list[dict[str, Any]]):
        self.payloads = payloads
        self.calls: list[dict[str, Any]] = []

    async def get(self, endpoint: str, *, params: dict[str, Any], headers: dict[str, str]) -> FakeResponse:
        self.calls.append(params)
        index = len(self.calls) - 1
        if index >= len(self.payloads):
            raise AssertionError("pagination requested beyond the declared last page")
        return FakeResponse(self.payloads[index])


@pytest.mark.asyncio
async def test_fetch_api_pages_uses_meta_last_as_inclusive_boundary():
    client = FakeClient(
        [
            {"data": [{"id": index} for index in range(_API_PAGE_SIZE)], "meta": {"last": 2}},
            {"data": [{"id": "last"}], "meta": {"last": 2}},
        ]
    )

    items = await _fetch_api_pages(client, "https://example.test/scenes", {}, {}, error_detail="invalid")

    assert len(items) == _API_PAGE_SIZE + 1
    assert [call["page"] for call in client.calls] == [1, 2]
    assert all(call["per_page"] == _API_PAGE_SIZE for call in client.calls)


@pytest.mark.asyncio
async def test_fetch_api_pages_rejects_full_page_without_pagination_boundary():
    client = FakeClient([{"data": [{"id": index} for index in range(_API_PAGE_SIZE)]}])

    with pytest.raises(HTTPException) as exc_info:
        await _fetch_api_pages(client, "https://example.test/scenes", {}, {}, error_detail="invalid")

    assert exc_info.value.status_code == 502
    assert len(client.calls) == 1


@pytest.mark.asyncio
async def test_fetch_api_pages_rejects_invalid_meta_last():
    client = FakeClient([{"data": [], "meta": {"last": 0}}])

    with pytest.raises(HTTPException) as exc_info:
        await _fetch_api_pages(client, "https://example.test/scenes", {}, {}, error_detail="invalid")

    assert exc_info.value.status_code == 502
    assert len(client.calls) == 1
