from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, cast

from amane.app.runtime import AppRuntime

import pytest

from amane.api.routes.uncollected_streaming import _fetch_tag_rows


class _FakeWebSocket:
    def __init__(self, *, initial_frames: list[str] | None = None, page_size: int = 24, total: int = 0):
        self.initial_frames = list(initial_frames or [])
        self.page_size = page_size
        self.total = total
        self.sent: list[dict[str, Any]] = []
        self.pending: str | None = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def recv_str(self, timeout: float | None = None) -> str:
        del timeout
        if self.initial_frames:
            return self.initial_frames.pop(0)
        if self.pending is None:
            raise RuntimeError("no pending websocket response")
        result, self.pending = self.pending, None
        return result

    async def send_str(self, raw: str) -> None:
        request = json.loads(raw)
        self.sent.append(request)
        offset = request["Data"]["Offset"]
        end = min(offset + self.page_size, self.total)
        rows = [
            {
                "MovieID": f"123456_{i:02d}" if self.page_size == 25 else f"123456_{i:03d}",
                "SampleExcludeFlag": i == 0,
            }
            for i in range(offset, end)
        ]
        self.pending = json.dumps(
            {
                "AppID": 1,
                "MsgID": 101,
                "Reply": True,
                "RequestID": request["RequestID"],
                "Data": {"NoResult": False, "Rows": rows, "TotalRows": self.total},
            }
        )


class _FakeSession:
    def __init__(self, initial: _FakeWebSocket, dynamic: _FakeWebSocket):
        self.initial = initial
        self.dynamic = dynamic
        self.urls: list[str] = []

    async def ws_connect(self, url: str, **_kwargs):
        self.urls.append(url)
        return self.initial if "/msjs/" in url else self.dynamic


class _FakeWebClient:
    def __init__(self, session: _FakeSession):
        self._session = session
        self.posts: list[str] = []

    def _proxy_for(self, _host: str, *, source: str | None = None):
        del source

    async def acquire(self, _url: str) -> None:
        return None

    async def request(self, method: str, url: str, **_kwargs):
        assert method == "POST"
        self.posts.append(url)
        return SimpleNamespace(status_code=200)


@pytest.mark.asyncio(loop_scope="function")
@pytest.mark.parametrize(
    ("source", "page_size", "total"),
    [("10musume", 25, 51), ("1pondo", 24, 49), ("pacopacomama", 24, 49)],
)
async def test_tag_websocket_handshake_and_totalrows_pagination(source: str, page_size: int, total: int) -> None:
    ws_host = {
        "10musume": "ws.10musume.com",
        "1pondo": "ws.1pondo.tv",
        "pacopacomama": "ws.pacopacomama.com",
    }[source]
    check_url = "https://login.d2pass.com/mercury/check/test-uuid"
    dynamic_url = f"wss://{ws_host}/ws/test-uuid"
    messages = [
        json.dumps({"MsgID": 2255, "Data": {"URL": check_url}}),
        json.dumps({"MsgID": 266, "Data": {"Con": "SWS"}}),
        json.dumps({"MsgID": 467, "Data": {"WS": dynamic_url}}),
    ]
    initial = _FakeWebSocket(initial_frames=["o", "a" + json.dumps(messages)])
    dynamic = _FakeWebSocket(page_size=page_size, total=total)
    session = _FakeSession(initial, dynamic)
    web_client = _FakeWebClient(session)
    runtime = cast(AppRuntime, SimpleNamespace(web_client=web_client))

    rows = await _fetch_tag_rows(runtime, source, "57")

    assert len(rows) == total
    assert rows[0]["SampleExcludeFlag"] is True
    assert len(web_client.posts) == 1
    assert web_client.posts == [check_url]
    assert len(session.urls) == 2
    assert "/msjs/" in session.urls[0]
    assert session.urls[1] == dynamic_url
    requests = dynamic.sent
    assert [item["Data"]["Offset"] for item in requests] == list(range(0, total, page_size))
    assert all(item["Data"]["Limit"] == page_size for item in requests)
    assert all(item["Data"]["UC"] == [57] for item in requests)
    assert all(item["RequestID"] == index + 1 for index, item in enumerate(requests))
    assert all(item["PageID"] == 1 and item["Cache"] is True for item in requests)
