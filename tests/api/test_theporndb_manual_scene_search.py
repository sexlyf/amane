from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest

from amane.api.routes import theporndb_scenes
from amane.enums import SiteName


class FakeAsyncClient:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.post_calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def post(self, *args, **kwargs):
        self.post_calls.append((args, kwargs))
        raise AssertionError("manual candidate search must not call GraphQL")


@pytest.mark.asyncio
async def test_manual_scene_search_uses_rest_candidates_without_graphql(monkeypatch):
    rest_scenes = [
        {
            "id": "rest-scene-1",
            "title": "Example title",
            "date": "2026-12-01",
            "duration": 1800,
            "site": {"name": "Example Studio", "id": 7},
            "performers": [{"performer": {"name": "Performer A"}}],
            "tags": [{"name": "Tag A"}],
            "background": "https://example.com/landscape.jpg",
        },
        {
            "id": "rest-scene-1",
            "title": "Duplicate REST row",
            "date": "2026-12-01",
            "site": {"name": "Example Studio", "id": 7},
        },
        {
            "id": "wrong-date",
            "title": "Example title",
            "date": "2026-11-30",
            "site": {"name": "Example Studio", "id": 7},
        },
    ]
    client = FakeAsyncClient()
    monkeypatch.setattr(theporndb_scenes, "AsyncClient", lambda **kwargs: client)
    fetch_pages = AsyncMock(return_value=rest_scenes)
    monkeypatch.setattr(theporndb_scenes, "_fetch_scene_pages", fetch_pages)

    runtime = SimpleNamespace(
        config=SimpleNamespace(
            hot=SimpleNamespace(
                scraping=SimpleNamespace(site_config={str(SiteName.THEPORNDB): SimpleNamespace(api_token="token")}),
                network=SimpleNamespace(proxy=None),
            )
        )
    )

    class FakeRepo:
        async def get_actor_genders_by_names_or_aliases(self, names):
            assert names == ["Performer A"]
            return {}

    result = await theporndb_scenes._search_manual_scenes(
        theporndb_scenes.SceneSearchRequest(query="Example", date="2026.12.01"),
        cast(Any, runtime),
        cast(Any, FakeRepo()),
    )

    assert fetch_pages.await_count == 1
    assert fetch_pages.await_args is not None
    assert fetch_pages.await_args.args[1] == {
        "orderBy": "most_relevant",
        "q": "Example",
        "date": "2026-12-01",
    }
    assert client.post_calls == []
    assert result["items"] == [
        {
            "id": "rest-scene-1",
            "title": "Example title",
            "date": "2026-12-01",
            "duration": 1800,
            "studio": "Example Studio",
            "performers": [{"name": "Performer A", "gender": "unknown", "official_gender": None}],
            "tags": ["Tag A"],
            "image": "https://example.com/landscape.jpg",
        }
    ]
