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


@pytest.mark.asyncio
async def test_build_by_unique_performer_name_records_resolved_theporndb_id(monkeypatch):
    from amane.api.routes.theporndb_scenes import SceneSearchFilterRequest, build_uncollected_scenes

    scene = {
        "id": "scene-uuid",
        "title": "Scene",
        "date": "2026-12-11",
        "studio": "Studio",
        "performers": [{"name": "Performer A", "official_gender": "female"}],
        "image": None,
    }
    monkeypatch.setattr(
        theporndb_scenes,
        "_search_uncollected_scenes",
        AsyncMock(return_value={"items": [scene], "_resolved_performer_id": 12345}),
    )
    repo = SimpleNamespace(
        add_uncollected_scenes=AsyncMock(return_value=(1, 0, 0, 0, [])),
        record_uncollected_scene_actor_build=AsyncMock(),
    )
    runtime = SimpleNamespace(resource_store=None)

    result = await build_uncollected_scenes(
        SceneSearchFilterRequest(performer="Performer A"),
        cast(Any, runtime),
        cast(Any, repo),
    )

    assert result["added"] == 1
    repo.record_uncollected_scene_actor_build.assert_awaited_once_with("Performer A", "western", 12345)


@pytest.mark.asyncio
async def test_failed_uncollected_name_search_does_not_record_actor_build(monkeypatch):
    from fastapi import HTTPException

    from amane.api.routes.theporndb_scenes import SceneSearchFilterRequest, build_uncollected_scenes

    search = AsyncMock(side_effect=HTTPException(status_code=422, detail="ambiguous performer"))
    monkeypatch.setattr(theporndb_scenes, "_search_uncollected_scenes", search)
    repo = SimpleNamespace(
        add_uncollected_scenes=AsyncMock(),
        record_uncollected_scene_actor_build=AsyncMock(),
    )

    with pytest.raises(HTTPException):
        await build_uncollected_scenes(
            SceneSearchFilterRequest(performer="Duplicate Name"),
            cast(Any, SimpleNamespace(resource_store=None)),
            cast(Any, repo),
        )

    repo.record_uncollected_scene_actor_build.assert_not_awaited()
