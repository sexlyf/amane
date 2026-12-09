"""标签中文映射全局开关 API 测试。"""

import json
from typing import TYPE_CHECKING

import pytest
from pydantic_ai.messages import ModelMessage, ModelRequest, UserPromptPart

if TYPE_CHECKING:
    from fastapi import FastAPI
    from httpx2 import AsyncClient

    from amane.db.repository import Repository


class TestTagMappingStateHttp:
    @pytest.mark.asyncio(loop_scope="function")
    async def test_state_defaults_to_enabled_and_can_be_toggled(self, client: AsyncClient):
        initial = await client.get("tag-mappings/state")
        assert initial.status_code == 200
        assert initial.json() == {"enabled": True}

        disabled = await client.put("tag-mappings/state", json={"enabled": False})
        assert disabled.status_code == 200
        assert disabled.json() == {"enabled": False}

        current = await client.get("tag-mappings/state")
        assert current.status_code == 200
        assert current.json() == {"enabled": False}

        enabled = await client.put("tag-mappings/state", json={"enabled": True})
        assert enabled.status_code == 200
        assert enabled.json() == {"enabled": True}

    @pytest.mark.asyncio(loop_scope="function")
    async def test_state_update_is_persisted(self, client: AsyncClient, app: FastAPI):
        response = await client.put("tag-mappings/state", json={"enabled": False})
        assert response.status_code == 200

        mapping_path = app.state.runtime.tag_mappings.path
        saved = json.loads(mapping_path.read_text(encoding="utf-8"))
        assert saved["enabled"] is False

    @pytest.mark.asyncio(loop_scope="function")
    async def test_state_rejects_non_boolean_value(self, client: AsyncClient):
        response = await client.put("tag-mappings/state", json={"enabled": "off"})
        assert response.status_code == 422


class TestMappedTagFacetSearch:
    @pytest.mark.asyncio(loop_scope="function")
    async def test_search_group_count_and_filter_use_all_original_tags(
        self, client: AsyncClient, app: FastAPI, repo: Repository
    ) -> None:
        both = await repo.upsert_metadata(number="MAP-001", tags=["AAA", "BBB"])
        await repo.upsert_metadata(number="MAP-002", tags=["AAA"])
        await repo.upsert_metadata(number="MAP-003", tags=["BBB"])
        assert both.id is not None

        mappings = app.state.runtime.tag_mappings
        mappings.upsert("AAA", "CCC")
        mappings.upsert("BBB", "CCC")

        facets = await client.get("facets/tag?search=CCC")
        assert facets.status_code == 200
        body = facets.json()
        assert body["total"] == 1
        assert body["items"][0]["name"] == "CCC"
        assert body["items"][0]["count"] == 3

        representative_id = body["items"][0]["id"]
        filtered = await client.get(f"metadata?tag_id={representative_id}")
        assert filtered.status_code == 200
        assert filtered.json()["total"] == 3
        assert {item["number"] for item in filtered.json()["items"]} == {"MAP-001", "MAP-002", "MAP-003"}


@pytest.mark.asyncio(loop_scope="function")
async def test_typed_mapping_api_uses_one_export_with_distinct_ownership(
    client: AsyncClient, app: FastAPI, repo: Repository
) -> None:
    await repo.upsert_metadata(
        number="MAP-TYPE-001",
        tags=["Same"],
        studio="Same",
        publisher="Same",
        series_names=["Same"],
    )
    store = app.state.runtime.tag_mappings
    store.upsert("Same", "中文标签", "tag")
    store.upsert("Same", "中文制作商", "maker")
    store.upsert("Same", "中文发行商", "publisher")
    store.upsert("Same", "中文系列", "series")

    for kind, translation in (
        ("tag", "中文标签"),
        ("maker", "中文制作商"),
        ("publisher", "中文发行商"),
        ("series", "中文系列"),
    ):
        response = await client.get(f"tag-mappings?type={kind}&status=mapped")
        assert response.status_code == 200
        item = next(item for item in response.json()["items"] if item["original"] == "Same")
        assert item["type"] == kind
        assert item["translation"] == translation

    exported = await client.get("tag-mappings/export")
    assert exported.status_code == 200
    entries = exported.json()["entries"]
    assert {(item["original"], item["type"], item["translation"]) for item in entries} == {
        ("Same", "tag", "中文标签"),
        ("Same", "maker", "中文制作商"),
        ("Same", "publisher", "中文发行商"),
        ("Same", "series", "中文系列"),
    }

    imported = await client.post(
        "tag-mappings/import",
        json={
            "version": 2,
            "entries": [
                {"original": "Other", "translation": "其他制作商", "type": "maker"},
                {"original": "Other", "translation": "其他系列", "type": "series"},
            ],
        },
    )
    assert imported.status_code == 200
    assert imported.json() == {"imported": 2}

    invalid = await client.post(
        "tag-mappings/import",
        json={"version": 2, "entries": [{"original": "Bad", "translation": "错误", "type": "unknown"}]},
    )
    assert invalid.status_code == 400


@pytest.mark.asyncio(loop_scope="function")
async def test_delete_mapping_reseeds_active_facet_and_preserves_other_types(
    client: AsyncClient, app: FastAPI, repo: Repository
) -> None:
    await repo.upsert_metadata(
        number="MAP-DELETE-ACTIVE",
        tags=["Shared"],
        studio="Shared",
        publisher="Shared",
        series_names=["Shared"],
    )
    store = app.state.runtime.tag_mappings
    store.upsert("Shared", "标签译名", "tag")
    store.upsert("Shared", "制作商译名", "maker")
    store.upsert("Shared", "发行商译名", "publisher")
    store.upsert("Shared", "系列译名", "series")

    # 先完成当前类别同步，确保删除时记录的使用次数已来自真实片库关联.
    initial = await client.get("tag-mappings?type=maker&status=mapped")
    assert initial.status_code == 200
    assert next(item for item in initial.json()["items"] if item["original"] == "Shared")["usage_count"] == 1

    deleted = await client.delete("tag-mappings/Shared?type=maker")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True}

    refreshed = await client.get("tag-mappings?type=maker&status=pending")
    assert refreshed.status_code == 200
    regenerated = next(item for item in refreshed.json()["items"] if item["original"] == "Shared")
    assert regenerated["translation"] is None
    assert regenerated["usage_count"] == 1
    assert regenerated["archived"] is False

    for kind, translation in (
        ("tag", "标签译名"),
        ("publisher", "发行商译名"),
        ("series", "系列译名"),
    ):
        response = await client.get(f"tag-mappings?type={kind}&status=mapped")
        assert response.status_code == 200
        item = next(item for item in response.json()["items"] if item["original"] == "Shared")
        assert item["translation"] == translation


@pytest.mark.asyncio(loop_scope="function")
async def test_delete_zero_usage_mapping_does_not_reseed(client: AsyncClient, app: FastAPI, repo: Repository) -> None:
    await repo.upsert_metadata(number="MAP-DELETE-ZERO", studio="Unused Studio")
    await repo.upsert_metadata(number="MAP-DELETE-ZERO", studio="Active Studio")
    store = app.state.runtime.tag_mappings
    store.upsert("Unused Studio", "待删除译名", "maker")

    initial = await client.get("tag-mappings?type=maker&status=all")
    assert initial.status_code == 200
    unused = next(item for item in initial.json()["items"] if item["original"] == "Unused Studio")
    assert unused["usage_count"] == 0

    deleted = await client.delete("tag-mappings/Unused%20Studio?type=maker")
    assert deleted.status_code == 200

    refreshed = await client.get("tag-mappings?type=maker&status=all")
    assert refreshed.status_code == 200
    assert all(item["original"] != "Unused Studio" for item in refreshed.json()["items"])


@pytest.mark.asyncio(loop_scope="function")
async def test_batch_delete_is_scoped_to_mapping_type(client: AsyncClient, app: FastAPI) -> None:
    store = app.state.runtime.tag_mappings
    store.upsert("Same", "标签译名", "tag")
    store.upsert("Same", "制作商译名", "maker")
    store.upsert("Same", "系列译名", "series")

    response = await client.request(
        "DELETE",
        "tag-mappings/batch",
        json={"originals": ["Same", "Missing"], "type": "maker"},
    )
    assert response.status_code == 200
    assert response.json() == {"deleted": 1}

    for kind, expected in (("tag", "标签译名"), ("series", "系列译名")):
        listed = await client.get(f"tag-mappings?type={kind}&status=mapped")
        assert next(item for item in listed.json()["items"] if item["original"] == "Same")["translation"] == expected


@pytest.mark.asyncio(loop_scope="function")
async def test_merchant_mappings_apply_to_facet_display_metadata_and_filters(
    client: AsyncClient, app: FastAPI, repo: Repository
) -> None:
    first = await repo.upsert_metadata(
        number="MERCHANT-MAP-001",
        studio="Studio A",
        publisher="Publisher A",
        series_names=["Series A"],
    )
    second = await repo.upsert_metadata(
        number="MERCHANT-MAP-002",
        studio="Studio B",
        publisher="Publisher B",
        series_names=["Series B"],
    )
    assert first.id is not None and second.id is not None

    store = app.state.runtime.tag_mappings
    store.upsert("Studio A", "中文制作商", "maker")
    store.upsert("Studio B", "中文制作商", "maker")
    store.upsert("Publisher A", "中文发行商", "publisher")
    store.upsert("Publisher B", "中文发行商", "publisher")
    store.upsert("Series A", "中文系列", "series")
    store.upsert("Series B", "中文系列", "series")

    for kind, display in (
        ("studio", "中文制作商"),
        ("publisher", "中文发行商"),
        ("series", "中文系列"),
    ):
        facets = await client.get(f"facets/{kind}?search={display}")
        assert facets.status_code == 200
        assert facets.json()["total"] == 1
        assert facets.json()["items"][0]["name"] == display
        assert facets.json()["items"][0]["count"] == 2
        representative_id = facets.json()["items"][0]["id"]
        filtered = await client.get(f"metadata?{kind}_id={representative_id}")
        assert filtered.status_code == 200
        assert {item["number"] for item in filtered.json()["items"]} == {
            "MERCHANT-MAP-001",
            "MERCHANT-MAP-002",
        }

    detail = await client.get(f"metadata/{first.id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["metadata"]["studio"] == "中文制作商"
    assert body["metadata"]["publisher"] == "中文发行商"
    assert body["metadata"]["series"] == "中文系列"
    assert body["metadata"]["series_names"] == ["中文系列"]
    assert body["studio_id"] is not None
    assert body["publisher_id"] is not None
    assert body["series_id"] is not None
    assert body["series_ids"] == {"中文系列": body["series_id"]}


@pytest.mark.parametrize("mapping_type", ["tag", "maker", "publisher", "series"])
@pytest.mark.asyncio(loop_scope="function")
async def test_mapping_suggestions_use_the_shared_llm_text_request_and_client(
    mapping_type: str, client: AsyncClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib

    route = importlib.import_module("amane.api.routes.tag_mappings")
    runtime = app.state.runtime
    runtime.config.hot.llm.api_key = "test-key"
    runtime.config.hot.llm.model = "test-model"

    expected_client = runtime.llm_http_client
    expected_scheduler = runtime.llm_scheduler
    model_sentinel = object()
    calls: list[tuple[object, list[ModelMessage]]] = []

    def build_model(*args, **kwargs):
        assert kwargs["http_client"] is expected_client
        return model_sentinel

    async def run_model_text_request(model, messages, *, scheduler, timeout=None):
        assert scheduler is expected_scheduler
        assert timeout is None
        calls.append((model, messages))
        return '{"Original": "中文译名"}'

    monkeypatch.setattr(route, "build_model", build_model)
    monkeypatch.setattr(route, "run_model_text_request", run_model_text_request)

    response = await client.post(
        "tag-mappings/suggest",
        json={"originals": ["Original"], "type": mapping_type},
    )

    assert response.status_code == 200
    assert response.json() == {"suggestions": {"Original": "中文译名"}}
    assert len(calls) == 1
    assert calls[0][0] is model_sentinel


@pytest.mark.parametrize(
    ("mapping_type", "subject"),
    [
        ("tag", "影片标签"),
        ("maker", "制作商"),
        ("publisher", "发行商"),
        ("series", "系列"),
    ],
)
@pytest.mark.asyncio(loop_scope="function")
async def test_mapping_suggestions_retry_once_when_model_output_cannot_be_matched(
    mapping_type: str,
    subject: str,
    client: AsyncClient,
    app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib

    route = importlib.import_module("amane.api.routes.tag_mappings")
    runtime = app.state.runtime
    runtime.config.hot.llm.api_key = "test-key"
    runtime.config.hot.llm.model = "test-model"

    expected_client = runtime.llm_http_client
    expected_scheduler = runtime.llm_scheduler
    model_sentinel = object()
    calls: list[tuple[object, list[object]]] = []

    def build_model(*args, **kwargs):
        assert kwargs["http_client"] is expected_client
        return model_sentinel

    async def run_model_text_request(model, messages, *, scheduler, timeout=None):
        assert model is model_sentinel
        assert scheduler is expected_scheduler
        calls.append((model, messages))
        if len(calls) == 1:
            return '{"JSON": "{\\"结果\\": \\"鱼网\\"}"}'
        return '{"Fishnet": "渔网袜"}'

    monkeypatch.setattr(route, "build_model", build_model)
    monkeypatch.setattr(route, "run_model_text_request", run_model_text_request)

    response = await client.post(
        "tag-mappings/suggest",
        json={"originals": ["Fishnet"], "type": mapping_type},
    )

    assert response.status_code == 200
    assert response.json() == {"suggestions": {"Fishnet": "渔网袜"}}
    assert len(calls) == 2
    first_message = calls[0][1][0]
    retry_message = calls[1][1][0]
    assert isinstance(first_message, ModelRequest)
    assert isinstance(retry_message, ModelRequest)
    first_part = first_message.parts[1]
    retry_part = retry_message.parts[1]
    assert isinstance(first_part, UserPromptPart)
    assert isinstance(retry_part, UserPromptPart)
    assert isinstance(first_part.content, str)
    assert isinstance(retry_part.content, str)
    first_prompt = first_part.content
    retry_prompt = retry_part.content
    assert subject in first_prompt
    assert "Fishnet" in first_prompt
    assert "上一次输出未通过校验" in retry_prompt
    assert "Fishnet" in retry_prompt


@pytest.mark.asyncio(loop_scope="function")
async def test_mapping_suggestions_still_reject_unmatched_output_after_one_retry(
    client: AsyncClient,
    app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib

    route = importlib.import_module("amane.api.routes.tag_mappings")
    runtime = app.state.runtime
    runtime.config.hot.llm.api_key = "test-key"
    runtime.config.hot.llm.model = "test-model"
    calls = 0

    def build_model(*args, **kwargs):
        return object()

    async def run_model_text_request(model, messages, *, scheduler, timeout=None):
        nonlocal calls
        calls += 1
        return '{"JSON": "{\\"结果\\": \\"鱼网\\"}"}'

    monkeypatch.setattr(route, "build_model", build_model)
    monkeypatch.setattr(route, "run_model_text_request", run_model_text_request)

    response = await client.post(
        "tag-mappings/suggest",
        json={"originals": ["Fishnet"], "type": "tag"},
    )

    assert response.status_code == 502
    assert "没有与本次请求原文匹配" in response.json()["detail"]
    assert calls == 2
