from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

import pytest
from httpx2 import AsyncClient

from amane.api.routes.theporndb_scenes import (
    SceneSearchFilterRequest,
    SceneSearchRequest,
    _fetch_scene_pages,
    _matches_manual_scene,
    _official_gender,
    _performer_entries,
    _resolve_exact_performer,
    _resolve_exact_site,
    _resolve_exact_tag,
    _scene_cover_image,
    _search_manual_scenes,
    _search_uncollected_scenes,
    _tag_names,
)
from amane.api.routes.uncollected_scenes import _female_performer_facets, _scene_response
from amane.app.runtime import AppRuntime
from amane.db.repos.uncollected_scenes import (
    UncollectedScenesRepoMixin,
    _matches_uncollected_scene_performer,
    _refresh_official_performer_genders,
)
from amane.enums import ActorGender, SiteName


def test_saved_scene_performer_search_requires_exact_case_insensitive_name() -> None:
    item: Any = SimpleNamespace(
        performers=[
            {"name": "Angela White"},
            {"name": "Riley Reid"},
        ]
    )
    assert _matches_uncollected_scene_performer(item, name="ANGELA WHITE")
    assert _matches_uncollected_scene_performer(item, name="Riley Reid")
    assert not _matches_uncollected_scene_performer(item, name="Angela")
    assert not _matches_uncollected_scene_performer(item, name="Unknown")


def test_theporndb_official_gender_is_normalized() -> None:
    assert _official_gender({"extras": {"gender": "Female"}}) == "female"
    assert _official_gender({"extras": {"gender": "TRANSGENDER_FEMALE"}}) == "transgender_female"
    assert _official_gender({"extras": {"gender": "Male"}}) == "male"
    assert _official_gender({"extras": {"gender": "Unknown"}}) == "unknown"
    assert _official_gender({"extras": {"gender": "INTERSEX"}}) == "intersex"
    assert _official_gender({"extras": {"gender": "NON_BINARY"}}) == "non_binary"
    assert _official_gender({"extras": {"gender": "TRANSGENDER_MALE"}}) == "transgender_male"


def test_official_gender_refresh_only_updates_saved_official_values() -> None:
    existing = [
        {"name": "Newly Identified Male", "official_gender": None},
        {"name": "Previously Known Female", "official_gender": "female"},
        {"name": "Still Unknown", "official_gender": None},
    ]
    incoming = [
        {"name": "Newly Identified Male", "official_gender": "male"},
        {"name": "Previously Known Female", "official_gender": None},
        {"name": "Still Unknown", "official_gender": None},
    ]

    refreshed = _refresh_official_performer_genders(existing, incoming)

    assert refreshed == [
        {"name": "Newly Identified Male", "official_gender": "male"},
        {"name": "Previously Known Female", "official_gender": "female"},
        {"name": "Still Unknown", "official_gender": None},
    ]
    # 刷新只影响未收录名单的副本, 不原地修改旧数据对象.
    assert existing[0]["official_gender"] is None


def test_missing_official_gender_is_distinct_from_explicit_unknown() -> None:
    assert _official_gender({"extras": {}}) is None
    assert _official_gender({"extras": {"gender": ""}}) is None
    assert _official_gender({"extras": {"gender": "Non_Binary"}}) == "non_binary"


def test_scene_performers_accept_rest_and_graphql_shapes() -> None:
    scene = {
        "performers": [
            {"name": "Official Name", "extras": {"gender": "Female"}},
            {"as": "Alias Name", "performer": {"name": "Canonical Name", "extras": {}}},
        ]
    }
    assert _performer_entries(scene) == [
        {"name": "Official Name", "official_gender": "female"},
        {"name": "Canonical Name", "official_gender": None},
    ]


def test_manual_scene_matching_uses_only_filled_and_conditions() -> None:
    scene = {
        "title": "A long scene title",
        "date": "2026-12-01",
        "site": {"name": "Exact Studio", "id": 12},
    }
    assert _matches_manual_scene(scene, title="scene title", studio="Exact Studio", studio_id=12, date="2026-12-01")
    assert not _matches_manual_scene(
        scene, title="missing title", studio="Exact Studio", studio_id=12, date="2026-12-01"
    )
    assert not _matches_manual_scene(scene, title="scene title", studio="exact studio", studio_id=12, date="2026-12-01")
    assert not _matches_manual_scene(scene, title="scene title", studio="Exact Studio", studio_id=12, date="2026-12-02")


def test_scene_tags_are_names_only() -> None:
    assert _tag_names({"tags": [{"name": "Anal"}, {"name": "Creampie"}, "Amateur"]}) == [
        "Anal",
        "Creampie",
        "Amateur",
    ]


def test_scene_performer_gender_falls_back_to_outer_relationship() -> None:
    scene = {
        "performers": [
            {
                "as": "Display Alias",
                "gender": "Female",
                "performer": {"name": "Canonical Name", "extras": {}},
            },
            {
                "as": "Another Alias",
                "extras": {"gender": "Male"},
                "performer": {"name": "Another Name", "extras": {}},
            },
        ]
    }
    assert _performer_entries(scene) == [
        {"name": "Canonical Name", "official_gender": "female"},
        {"name": "Another Name", "official_gender": "male"},
    ]


@pytest.mark.asyncio
async def test_scene_search_fetches_all_pages() -> None:
    class FakeResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self.payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return self.payload

    class FakeClient:
        def __init__(self) -> None:
            self.pages: list[int] = []

        async def get(self, _url: str, *, params: dict[str, Any], headers: dict[str, str]) -> FakeResponse:
            page = int(params["page"])
            self.pages.append(page)
            assert params["per_page"] == 25
            batch = (
                [{"id": f"scene-{index}"} for index in range(25)]
                if page == 1
                else [{"id": "scene-25"}, {"id": "scene-26"}]
            )
            return FakeResponse({"data": batch, "meta": {"last_page": 2}})

    client = FakeClient()
    scenes = await _fetch_scene_pages(cast(AsyncClient, client), {"orderBy": "recently_released", "per_page": 50}, {})
    assert client.pages == [1, 2]
    assert len(scenes) == 27
    assert scenes[-1]["id"] == "scene-26"


@pytest.mark.asyncio
async def test_manual_search_uses_filtered_rest_scene_details_without_graphql(monkeypatch) -> None:
    from amane.api.routes import theporndb_scenes

    candidates = [
        {
            "id": "matched",
            "title": "Wanted title",
            "site": {"name": "Studio X"},
        },
        {"id": "rest-mismatch", "title": "Other title"},
    ]
    captured: dict[str, Any] = {}

    class FakeAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

    async def fetch_pages(_client, params, _headers):
        captured["params"] = params
        return candidates

    async def format_results(scenes, _repo):
        captured["scenes"] = scenes
        return {"items": [{"id": scene["id"], "studio": scene.get("site", {}).get("name", "")} for scene in scenes]}

    monkeypatch.setattr(theporndb_scenes, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(theporndb_scenes, "_fetch_scene_pages", fetch_pages)
    monkeypatch.setattr(theporndb_scenes, "_format_scene_results", format_results)

    runtime = cast(
        AppRuntime,
        SimpleNamespace(
            config=SimpleNamespace(
                hot=SimpleNamespace(
                    scraping=SimpleNamespace(
                        site_config={str(SiteName.THEPORNDB): SimpleNamespace(api_token="test-token")}
                    ),
                    network=SimpleNamespace(proxy=None),
                )
            )
        ),
    )
    result = await _search_manual_scenes(SceneSearchRequest(query="Wanted title"), runtime, cast(Any, object()))

    assert result == {
        "items": [
            {"id": "matched", "studio": "Studio X"},
        ]
    }
    assert captured["params"] == {"orderBy": "most_relevant", "q": "Wanted title"}
    assert [scene["id"] for scene in captured["scenes"]] == ["matched"]


@pytest.mark.asyncio
async def test_exact_site_resolution_searches_all_pages() -> None:
    class FakeResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self.payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return self.payload

    class FakeClient:
        def __init__(self) -> None:
            self.requests: list[dict[str, Any]] = []

        async def get(self, _url: str, *, params: dict[str, Any], headers: dict[str, str]) -> FakeResponse:
            self.requests.append(params)
            if params["page"] == 1:
                return FakeResponse(
                    {
                        "data": [{"id": index, "name": f"Other {index}"} for index in range(25)],
                        "meta": {"last": 2},
                    }
                )
            return FakeResponse(
                {
                    "data": [{"id": 9876, "name": "Gonzo.com.21.10.26"}],
                    "meta": {"last": 2},
                }
            )

    client = FakeClient()
    site_id = await _resolve_exact_site(
        cast(AsyncClient, client),
        "test-token",
        "Gonzo.com.21.10.26",
    )

    assert site_id == 9876
    assert [request["page"] for request in client.requests] == [1, 2]
    assert all(request["per_page"] == 25 for request in client.requests)


@pytest.mark.asyncio
async def test_exact_performer_resolution_uses_id_and_official_alias() -> None:
    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {
                "data": [
                    {"_id": 42, "name": "Canonical Performer", "aliases": ["Display Alias"]},
                    {"_id": 43, "name": "Display Alias Extended", "aliases": []},
                ],
                "meta": {"last_page": 1},
            }

    class FakeClient:
        async def get(self, url: str, *, params: dict[str, Any], headers: dict[str, str]) -> FakeResponse:
            assert url == "https://api.theporndb.net/performers"
            assert params == {"q": "Display Alias", "per_page": 25, "page": 1}
            assert headers == {"Authorization": "Bearer test-token"}
            return FakeResponse()

    result = await _resolve_exact_performer(cast(AsyncClient, FakeClient()), "test-token", "Display Alias")

    assert result == ("42", "Canonical Performer")


@pytest.mark.asyncio
async def test_exact_performer_resolution_rejects_ambiguous_identity() -> None:
    from fastapi import HTTPException

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {
                "data": [
                    {"_id": 42, "name": "Same Name", "aliases": []},
                    {"_id": 43, "name": "Same Name", "aliases": []},
                ],
                "meta": {"last_page": 1},
            }

    class FakeClient:
        async def get(self, _url: str, *, params: dict[str, Any], headers: dict[str, str]) -> FakeResponse:
            return FakeResponse()

    with pytest.raises(HTTPException) as exc_info:
        await _resolve_exact_performer(cast(AsyncClient, FakeClient()), "test-token", "Same Name")

    assert exc_info.value.status_code == 422


@pytest.mark.asyncio
async def test_uncollected_search_uses_saved_theporndb_actor_uuid_without_numeric_validation(monkeypatch) -> None:
    from amane.api.routes import theporndb_scenes

    actor_uuid = "4899610b-d4af-4dfc-bd82-1d2e698d86c7"
    captured: dict[str, Any] = {}

    class FakeAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self):
            return None

        async def __aexit__(self, *_args: Any) -> None:
            return None

    class FakeRepo:
        async def get_actors_by_names(self, names: list[str]):
            assert names == ["Local Actor"]
            return [SimpleNamespace(provider_ids={"theporndb": actor_uuid})]

    async def resolve_site(_client, _token: str, _name: str):
        return None

    async def resolve_tag(_client, _token: str, _name: str):
        return None

    async def fetch_pages(_client, params, _headers):
        captured["params"] = params
        return [{"id": "scene-1"}]

    async def format_results(scenes, _repo):
        captured["scenes"] = scenes
        return {"items": [{"id": scene["id"]} for scene in scenes]}

    monkeypatch.setattr(theporndb_scenes, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(theporndb_scenes, "_resolve_exact_site", resolve_site)
    monkeypatch.setattr(theporndb_scenes, "_resolve_exact_tag", resolve_tag)
    monkeypatch.setattr(theporndb_scenes, "_fetch_scene_pages", fetch_pages)
    monkeypatch.setattr(theporndb_scenes, "_format_scene_results", format_results)

    runtime = cast(
        AppRuntime,
        SimpleNamespace(
            config=SimpleNamespace(
                hot=SimpleNamespace(
                    scraping=SimpleNamespace(
                        site_config={str(SiteName.THEPORNDB): SimpleNamespace(api_token="test-token")}
                    ),
                    network=SimpleNamespace(proxy=None),
                )
            )
        ),
    )
    req = SceneSearchFilterRequest(performer="Local Actor", record_actor_name="Local Actor")

    result = await _search_uncollected_scenes(req, runtime, cast(Any, FakeRepo()))

    assert result == {"items": [{"id": "scene-1"}]}
    assert captured["params"] == {
        "orderBy": "most_relevant",
        f"performers[{actor_uuid}]": "Local Actor",
        "performer_and": "0",
    }


@pytest.mark.asyncio
async def test_uncollected_search_trusts_official_filters_and_overrides_studio(monkeypatch) -> None:
    from amane.api.routes import theporndb_scenes

    captured: dict[str, Any] = {}

    class FakeAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self):
            return None

        async def __aexit__(self, *_args: Any) -> None:
            return None

    async def resolve_performer(_client, _token: str, _name: str):
        return 42, "Canonical Performer"

    async def resolve_site(_client, _token: str, _name: str):
        return 12

    async def resolve_tag(_client, _token: str, _name: str):
        return {"77": "Exact Tag"}

    async def fetch_pages(_client, params, _headers):
        captured["params"] = params
        return [
            {
                "id": "matched",
                "performers": [{"name": "Canonical Performer"}],
                "site": {"name": "Studio X", "id": 12},
                "tags": [{"name": "Exact Tag"}],
                "image": "https://img.example/matched.jpg",
            },
            {
                "id": "mismatch",
                "performers": [{"name": "Different Performer"}],
                "site": {"name": "Different Studio", "id": 99},
                "tags": [{"name": "Different Tag"}],
                "image": "https://img.example/mismatch.jpg",
            },
        ]

    async def format_results(scenes, _repo):
        captured["scenes"] = scenes
        return {"items": [{"id": scene["id"]} for scene in scenes]}

    monkeypatch.setattr(theporndb_scenes, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(theporndb_scenes, "_resolve_exact_performer", resolve_performer)
    monkeypatch.setattr(theporndb_scenes, "_resolve_exact_site", resolve_site)
    monkeypatch.setattr(theporndb_scenes, "_resolve_exact_tag", resolve_tag)
    monkeypatch.setattr(theporndb_scenes, "_fetch_scene_pages", fetch_pages)
    monkeypatch.setattr(theporndb_scenes, "_format_scene_results", format_results)

    runtime = cast(
        AppRuntime,
        SimpleNamespace(
            config=SimpleNamespace(
                hot=SimpleNamespace(
                    scraping=SimpleNamespace(
                        site_config={str(SiteName.THEPORNDB): SimpleNamespace(api_token="test-token")}
                    ),
                    network=SimpleNamespace(proxy=None),
                )
            )
        ),
    )
    req = SceneSearchFilterRequest(performer="Display Alias", studio="Studio X", tag="Exact Tag")

    result = await _search_uncollected_scenes(req, runtime, cast(Any, object()))

    assert result == {
        "items": [
            {"id": "matched", "studio": "Studio X"},
            {"id": "mismatch", "studio": "Studio X"},
        ]
    }
    assert captured["params"] == {
        "orderBy": "most_relevant",
        "performers[42]": "Canonical Performer",
        "performer_and": "0",
        "site_id": 12,
        "tags[77]": "Exact Tag",
        "tag_and": "0",
    }
    assert "q" not in captured["params"]
    assert [scene["id"] for scene in captured["scenes"]] == ["matched", "mismatch"]


@pytest.mark.asyncio
async def test_exact_tag_resolution_searches_all_pages() -> None:
    class FakeResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self.payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return self.payload

    class FakeClient:
        def __init__(self) -> None:
            self.requests: list[dict[str, Any]] = []

        async def get(self, _url: str, *, params: dict[str, Any], headers: dict[str, str]) -> FakeResponse:
            self.requests.append(params)
            if params["page"] == 1:
                return FakeResponse(
                    {
                        "data": [{"id": index, "name": f"Other {index}"} for index in range(25)],
                        "meta": {"last": 2},
                    }
                )
            return FakeResponse(
                {
                    "data": [{"id": "tag-uuid", "name": "Exact Tag"}],
                    "meta": {"last": 2},
                }
            )

    client = FakeClient()
    result = await _resolve_exact_tag(cast(AsyncClient, client), "test-token", "Exact Tag")

    assert result == {"tag-uuid": "Exact Tag"}
    assert [request["page"] for request in client.requests] == [1, 2]
    assert all(request["per_page"] == 25 for request in client.requests)


@pytest.mark.asyncio
async def test_saved_scene_gender_uses_local_profile_then_unknown() -> None:
    item = SimpleNamespace(
        id=1,
        theporndb_uuid="scene-uuid",
        title="Scene",
        date="2026-01-01",
        studio="Studio",
        performers=[
            {"name": "Official Female", "official_gender": "female"},
            {"name": "Official Male", "official_gender": "male"},
            {"name": "Local Male", "official_gender": None},
            {"name": "No Profile", "official_gender": None},
            {"name": "Official Unknown", "official_gender": "unknown"},
        ],
        image_url=None,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    response = await _scene_response(
        item,
        {
            "Official Female": (101, ActorGender.MALE),
            "Official Male": (102, ActorGender.FEMALE),
            "Local Male": (103, ActorGender.MALE),
            "Official Unknown": (104, ActorGender.FEMALE),
        },
    )
    assert [performer.gender for performer in response.performers] == [
        "male",
        "female",
        "male",
        "unknown",
        "female",
    ]
    assert [performer.actor_id for performer in response.performers] == [101, 102, 103, None, 104]


def test_uncollected_performer_facets_only_include_female_profiles() -> None:
    names = ["Female", "Trans Woman", "Male", "Unknown", "No Profile"]
    profiles = {
        "Female": (1, ActorGender.FEMALE),
        "Trans Woman": (2, ActorGender.TRANSGENDER_FEMALE),
        "Male": (3, ActorGender.MALE),
        "Unknown": (4, ActorGender.UNKNOWN),
    }

    assert _female_performer_facets(names, profiles) == ["Female", "Trans Woman"]


def test_scene_cover_prefers_rest_cover_fields_then_falls_back_to_graphql_images() -> None:
    assert (
        _scene_cover_image(
            {
                "image": "https://cdn-image.example/proxy.jpg",
                "images": [{"url": "https://images.example.com/original.jpg"}],
            }
        )
        == "https://cdn-image.example/proxy.jpg"
    )
    assert (
        _scene_cover_image(
            {
                "image": "https://studio.example/rest-image.jpg",
                "poster": "https://thumb.theporndb.net/poster.jpg",
                "posters": {
                    "full": "https://cdn.theporndb.net/posters-full.jpg",
                    "large": "https://cdn.theporndb.net/posters-large.jpg",
                },
                "background": {
                    "full": "https://cdn.theporndb.net/background-full.jpg",
                    "large": "https://cdn.theporndb.net/background-large.jpg",
                },
            }
        )
        == "https://cdn.theporndb.net/background-full.jpg"
    )
    assert (
        _scene_cover_image(
            {
                "image": "https://studio.example/rest-image.jpg",
                "back_image": "https://cdn.theporndb.net/backdrop.jpg",
                "poster": "https://thumb.theporndb.net/poster.jpg",
            }
        )
        == "https://cdn.theporndb.net/backdrop.jpg"
    )
    assert (
        _scene_cover_image({"poster_image": "https://images.example.com/landscape.jpg"})
        == "https://images.example.com/landscape.jpg"
    )
    assert (
        _scene_cover_image({"image": "https://images.example.com/rest-image.jpg"})
        == "https://images.example.com/rest-image.jpg"
    )
    assert _scene_cover_image({"poster": "https://thumb.theporndb.net/portrait.jpg"}) is None
    assert _scene_cover_image({"posters": {"full": "https://thumb.theporndb.net/portrait.jpg"}}) is None


@pytest.mark.asyncio
async def test_actor_build_status_is_recorded_independently_of_scene_batch() -> None:
    class FakeResult:
        def first(self) -> None:
            return None

    class FakeSession:
        def __init__(self) -> None:
            self.added: list[Any] = []
            self.committed = False

        async def __aenter__(self) -> FakeSession:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def connection(self) -> FakeSession:
            return self

        async def exec_driver_sql(self, _statement: str) -> None:
            return None

        async def exec(self, _statement: Any) -> FakeResult:
            return FakeResult()

        def add(self, instance: Any) -> None:
            self.added.append(instance)

        async def commit(self) -> None:
            self.committed = True

    class TestRepo(UncollectedScenesRepoMixin):
        def __init__(self, session: FakeSession) -> None:
            self.session = session

        def _session(self) -> Any:
            return self.session

    session = FakeSession()
    repo = TestRepo(session)

    await repo.record_uncollected_scene_actor_build("  Actor Name  ", "western")

    assert session.committed
    assert len(session.added) == 1
    assert session.added[0].actor_name == "Actor Name"
    assert session.added[0].mode == "western"


@pytest.mark.asyncio
async def test_empty_scene_batch_does_not_write_actor_build_status() -> None:
    class TestRepo(UncollectedScenesRepoMixin):
        def _session(self) -> Any:
            raise AssertionError("empty scene batches must not open a database session")

    repo = TestRepo()
    assert await repo.add_uncollected_scenes([]) == (0, 0, 0, 0, [])


@pytest.mark.asyncio
async def test_incremental_actor_build_skips_existing_scene_even_when_image_differs() -> None:
    existing_item = SimpleNamespace(
        theporndb_uuid="scene-1",
        title="Old title",
        date="2020-01-01",
        studio="Old studio",
        performers=[{"name": "Old performer", "official_gender": None}],
        image_url="https://img.example/old.jpg",
    )

    class FakeResult:
        def __init__(self, values: list[Any]) -> None:
            self.values = values

        def all(self) -> list[Any]:
            return self.values

        def first(self) -> Any:
            return self.values[0] if self.values else None

    class FakeSession:
        def __init__(self) -> None:
            self.exec_calls = 0
            self.added: list[Any] = []

        async def __aenter__(self) -> FakeSession:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def connection(self) -> FakeSession:
            return self

        async def exec_driver_sql(self, _statement: str) -> None:
            return None

        async def exec(self, _statement: Any) -> FakeResult:
            self.exec_calls += 1
            return FakeResult(["scene-1"] if self.exec_calls == 1 else [])

        def add(self, instance: Any) -> None:
            self.added.append(instance)

        async def commit(self) -> None:
            return None

    class TestRepo(UncollectedScenesRepoMixin):
        def __init__(self, session: FakeSession) -> None:
            self.session = session

        def _session(self) -> Any:
            return self.session

    session = FakeSession()
    repo = TestRepo(session)
    result = await repo.add_uncollected_scenes(
        [
            {
                "theporndb_uuid": "scene-1",
                "title": "New title",
                "date": "2026-12-04",
                "studio": "New studio",
                "performers": [{"name": "New performer", "official_gender": "female"}],
                "image_url": "https://img.example/new.jpg",
            }
        ]
    )

    assert result == (0, 0, 1, 0, [])
    assert session.exec_calls == 2
    assert session.added == []
    assert existing_item.title == "Old title"
    assert existing_item.image_url == "https://img.example/old.jpg"


@pytest.mark.asyncio
async def test_full_actor_build_overwrites_existing_scene_fields_and_image() -> None:
    existing_item = SimpleNamespace(
        theporndb_uuid="scene-1",
        title="Old title",
        date="2020-01-01",
        studio="Old studio",
        performers=[{"name": "Old performer", "official_gender": None}],
        image_url="https://img.example/old.jpg",
    )

    class FakeResult:
        def __init__(self, values: list[Any]) -> None:
            self.values = values

        def all(self) -> list[Any]:
            return self.values

        def first(self) -> Any:
            return self.values[0] if self.values else None

    class FakeSession:
        def __init__(self) -> None:
            self.exec_calls = 0
            self.added: list[Any] = []

        async def __aenter__(self) -> FakeSession:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def connection(self) -> FakeSession:
            return self

        async def exec_driver_sql(self, _statement: str) -> None:
            return None

        async def exec(self, _statement: Any) -> FakeResult:
            self.exec_calls += 1
            if self.exec_calls == 1:
                return FakeResult(["scene-1"])
            if self.exec_calls == 2:
                return FakeResult([])
            return FakeResult([existing_item])

        def add(self, instance: Any) -> None:
            self.added.append(instance)

        async def commit(self) -> None:
            return None

    class TestRepo(UncollectedScenesRepoMixin):
        def __init__(self, session: FakeSession) -> None:
            self.session = session

        def _session(self) -> Any:
            return self.session

    session = FakeSession()
    repo = TestRepo(session)
    result = await repo.add_uncollected_scenes(
        [
            {
                "theporndb_uuid": "scene-1",
                "title": "New title",
                "date": "2026-12-04",
                "studio": "New studio",
                "performers": [{"name": "New performer", "official_gender": "female"}],
                "image_url": "https://img.example/new.jpg",
            }
        ],
        full_update=True,
    )

    assert result == (0, 1, 1, 0, ["https://img.example/old.jpg"])
    assert existing_item.title == "New title"
    assert existing_item.date == "2026-12-04"
    assert existing_item.studio == "New studio"
    assert existing_item.performers == [{"name": "New performer", "official_gender": "female"}]
    assert existing_item.image_url == "https://img.example/new.jpg"
    assert session.added == [existing_item]


@pytest.mark.asyncio
async def test_full_actor_build_skips_scene_uuid_already_in_local_metadata() -> None:
    existing_item = SimpleNamespace(
        theporndb_uuid="scene-1",
        title="Old title",
        date="2020-01-01",
        studio="Old studio",
        performers=[{"name": "Old performer", "official_gender": None}],
        image_url="https://img.example/old.jpg",
    )

    class FakeResult:
        def __init__(self, values: list[Any]) -> None:
            self.values = values

        def all(self) -> list[Any]:
            return self.values

    class FakeSession:
        def __init__(self) -> None:
            self.exec_calls = 0
            self.added: list[Any] = []

        async def __aenter__(self) -> FakeSession:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def connection(self) -> FakeSession:
            return self

        async def exec_driver_sql(self, _statement: str) -> None:
            return None

        async def exec(self, _statement: Any) -> FakeResult:
            self.exec_calls += 1
            if self.exec_calls == 1:
                return FakeResult(["scene-1"])
            return FakeResult(["scene-1"])

        def add(self, instance: Any) -> None:
            self.added.append(instance)

        async def commit(self) -> None:
            return None

    class TestRepo(UncollectedScenesRepoMixin):
        def __init__(self, session: FakeSession) -> None:
            self.session = session

        def _session(self) -> Any:
            return self.session

    session = FakeSession()
    repo = TestRepo(session)
    result = await repo.add_uncollected_scenes(
        [
            {
                "theporndb_uuid": "scene-1",
                "title": "New title",
                "date": "2026-12-05",
                "studio": "New studio",
                "performers": [{"name": "New performer", "official_gender": "female"}],
                "image_url": "https://img.example/new.jpg",
            }
        ],
        full_update=True,
    )

    assert result == (0, 0, 0, 1, [])
    assert session.exec_calls == 2
    assert session.added == []
    assert existing_item.title == "Old title"
    assert existing_item.image_url == "https://img.example/old.jpg"
