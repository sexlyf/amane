from typing import Any, cast

import pytest

from amane.api.routes.uncollected_dmm_scenes import (
    _delivery_date,
    _graphql_query,
    _number_from_dmm_id,
    _tag_expression,
)


def test_dmm_content_id_is_normalized_to_standard_number() -> None:
    assert _number_from_dmm_id("jufe00590") == "JUFE-590"
    assert _number_from_dmm_id("mism00095") == "MISM-095"
    assert _number_from_dmm_id("abc00123") == "ABC-123"
    assert _number_from_dmm_id("abc12345") == "ABC-12345"
    assert _number_from_dmm_id("invalid") is None


def test_delivery_start_at_is_saved_as_date_only() -> None:
    assert _delivery_date("2025-10-31T00:00:50+09:00") == "2025-10-31"
    assert _delivery_date("2025-05-06T00:00:00.000Z") == "2025-05-06"
    assert _delivery_date("2022-05-05") == "2022-05-05"
    assert _delivery_date("not-a-date") == ""


def test_dmm_tag_expression_preserves_and_or_groups() -> None:
    assert _tag_expression("制服 学生,泳装") == [["制服", "学生"], ["泳装"]]
    assert _tag_expression("制服，学生") == [["制服"], ["学生"]]


def test_dmm_graphql_query_uses_actor_and_sorted_or_genre_ids() -> None:
    payload = _graphql_query(120, "1068671", ["5005", "4025"])
    query = payload["query"]
    assert "offset: 120" in query
    assert 'actressIds: { ids: [{ id: "1068671" }], op: AND }' in query
    assert 'genreIds: { ids: [{ id: "4025" }, { id: "5005" }], op: OR }' in query
    assert "packageImage { mediumUrl }" in query
    assert "largeUrl" not in query


@pytest.mark.asyncio(loop_scope="function")
async def test_dmm_build_incremental_reuses_existing_poster_without_downloading(monkeypatch, tmp_path) -> None:
    from types import SimpleNamespace

    from amane.api.routes.uncollected_dmm_scenes import (
        DmmBuildRequest,
        build_dmm_uncollected_scenes,
    )

    poster_path = "uncollected-scenes/dmm/posters/existing.jpg"
    poster_file = tmp_path / poster_path
    poster_file.parent.mkdir(parents=True)
    poster_file.write_bytes(b"existing DMM poster")
    saved_scenes: list[dict] = []

    async def fake_search(request, runtime, store):
        assert request.performer == "演员甲"
        return {
            "ABP-123": {
                "number": "ABP-123",
                "delivery_date": "2026-12-01",
                "performers": ["演员甲"],
                "poster_url": "https://images.example/dmm-new.jpg",
            }
        }

    class FakeWebClient:
        async def download(self, *_args, **_kwargs):
            pytest.fail("DMM 增量建档不应重新下载已有海报")

    class FakeRepo:
        async def list_uncollected_dmm_numbers(self):
            return {"ABP-123"}

        async def list_collected_dmm_numbers(self, numbers):
            assert numbers == ["ABP-123"]
            return set()

        async def list_uncollected_dmm_scenes(self, **kwargs):
            return ([SimpleNamespace(number="ABP-123", poster_path=poster_path)], 1)

        async def record_uncollected_scene_actor_build(self, actor_name, mode):
            return None

        async def add_uncollected_dmm_scenes(self, scenes, *, full_update):
            saved_scenes.extend(scenes)
            assert full_update is False
            return 0, 0, 1, 0, []

    monkeypatch.setattr(
        "amane.api.routes.uncollected_dmm_scenes._search_dmm_scenes",
        fake_search,
    )
    runtime = SimpleNamespace(
        config=SimpleNamespace(cold=SimpleNamespace(data_dir=tmp_path)),
        web_client=FakeWebClient(),
    )

    result = await build_dmm_uncollected_scenes(
        DmmBuildRequest(performer="演员甲", build_mode="incremental"),
        cast(Any, runtime),
        cast(Any, FakeRepo()),
    )

    assert result == {
        "matched": 1,
        "added": 0,
        "updated": 0,
        "already_in_list": 1,
        "already_collected": 0,
        "unavailable": 0,
        "build_mode": "incremental",
    }
    assert saved_scenes[0]["poster_path"] == poster_path
    assert poster_file.is_file()
    assert poster_file.read_bytes() == b"existing DMM poster"


@pytest.mark.asyncio(loop_scope="function")
async def test_dmm_build_full_update_replaces_poster_and_cleans_old_file(monkeypatch, tmp_path) -> None:
    from pathlib import Path
    from types import SimpleNamespace

    from amane.api.routes.uncollected_dmm_scenes import (
        DmmBuildRequest,
        build_dmm_uncollected_scenes,
    )

    old_path = "uncollected-scenes/dmm/posters/old-poster.jpg"
    old_file = tmp_path / old_path
    old_file.parent.mkdir(parents=True)
    old_file.write_bytes(b"old DMM poster")
    saved_scenes: list[dict] = []
    downloaded_urls: list[str] = []

    async def fake_search(request, runtime, store):
        assert request.performer == "演员乙"
        return {
            "ABP-124": {
                "number": "ABP-124",
                "delivery_date": "2026-12-02",
                "performers": ["演员乙"],
                "poster_url": "https://images.example/dmm-replacement.jpg",
            }
        }

    class FakeWebClient:
        async def download(self, url: str, destination: Path, **_kwargs) -> bool:
            downloaded_urls.append(url)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"new DMM poster")
            return True

    class FakeRepo:
        async def list_uncollected_dmm_numbers(self):
            return {"ABP-124"}

        async def list_collected_dmm_numbers(self, numbers):
            assert numbers == ["ABP-124"]
            return set()

        async def list_uncollected_dmm_scenes(self, **kwargs):
            return ([SimpleNamespace(number="ABP-124", poster_path=old_path)], 1)

        async def record_uncollected_scene_actor_build(self, actor_name, mode):
            return None

        async def add_uncollected_dmm_scenes(self, scenes, *, full_update):
            saved_scenes.extend(scenes)
            assert full_update is True
            return 0, 1, 1, 0, [old_path]

    monkeypatch.setattr(
        "amane.api.routes.uncollected_dmm_scenes._search_dmm_scenes",
        fake_search,
    )
    runtime = SimpleNamespace(
        config=SimpleNamespace(cold=SimpleNamespace(data_dir=tmp_path)),
        web_client=FakeWebClient(),
    )

    result = await build_dmm_uncollected_scenes(
        DmmBuildRequest(performer="演员乙", build_mode="full"),
        cast(Any, runtime),
        cast(Any, FakeRepo()),
    )

    new_path = saved_scenes[0]["poster_path"]
    new_file = tmp_path / new_path
    assert result == {
        "matched": 1,
        "added": 0,
        "updated": 1,
        "already_in_list": 1,
        "already_collected": 0,
        "unavailable": 0,
        "build_mode": "full",
    }
    assert downloaded_urls == ["https://images.example/dmm-replacement.jpg"]
    assert new_path != old_path
    assert new_file.is_file()
    assert new_file.read_bytes() == b"new DMM poster"
    assert not old_file.exists()
