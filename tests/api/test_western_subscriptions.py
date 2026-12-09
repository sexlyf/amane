import pytest
from httpx2 import AsyncClient

from amane.api.routes.theporndb_scenes import _resolve_exact_site_details
from amane.db.repository import Repository


@pytest.mark.asyncio
async def test_western_subscription_requires_a_search_condition_and_date(client: AsyncClient):
    missing_conditions = await client.post(
        "/western-subscriptions/tasks",
        json={"performer": "", "studio": "", "tag": "", "date": "2026-12-01", "mode": "manual", "interval_hours": None},
    )
    assert missing_conditions.status_code == 422
    detail = missing_conditions.json()["detail"]
    assert isinstance(detail, list)
    assert "至少填写一项" in detail[0]["msg"]

    missing_date = await client.post(
        "/western-subscriptions/tasks",
        json={"performer": "Performer A", "date": "", "mode": "manual", "interval_hours": None},
    )
    assert missing_date.status_code == 422


@pytest.mark.asyncio
async def test_subscription_site_resolver_uses_theporndb_short_name_as_site_slug():
    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self):
            return {
                "data": [{"id": 4611, "name": "Evil Angel", "short_name": "evilangel"}],
                "meta": {"last": 1},
            }

    class FakeClient:
        async def get(self, endpoint, *, params, headers):
            assert endpoint == "https://api.theporndb.net/sites"
            assert params == {"q": "Evil Angel", "per_page": 25, "page": 1}
            assert headers == {"Authorization": "Bearer token"}
            return FakeResponse()

    assert await _resolve_exact_site_details(FakeClient(), "token", "Evil Angel") == (
        4611,
        "evilangel",
        "Evil Angel",
    )


@pytest.mark.asyncio
async def test_western_subscription_accepts_one_condition_and_valid_date(client: AsyncClient):
    response = await client.post(
        "/western-subscriptions/tasks",
        json={
            "performer": " Performer A ",
            "studio": "",
            "tag": "",
            "date": "2026-12-01",
            "mode": "manual",
            "interval_hours": None,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["performer"] == "Performer A"
    assert payload["studio"] == ""
    assert payload["tag"] == ""
    assert payload["date"] == "2026-12-01"
    assert payload["mode"] == "manual"
    assert payload["auto_enabled"] is False


@pytest.mark.asyncio
async def test_deleting_subscription_task_keeps_its_scene_list(client: AsyncClient, repo: Repository):
    created = await client.post(
        "/western-subscriptions/tasks",
        json={"studio": "Example Studio", "date": "2026-12-01", "mode": "manual", "interval_hours": None},
    )
    assert created.status_code == 200
    task_id = created.json()["id"]

    added = await repo.save_western_subscription_scene_batch(
        task_id,
        [
            {
                "theporndb_uuid": "scene-uuid-1",
                "title": "Example Scene",
                "date": "2026-12-02",
                "studio": "Example Studio",
                "performers": [{"name": "Performer A", "official_gender": None}],
                "image_url": None,
            }
        ],
    )
    assert added == 1

    deleted = await client.delete(f"/western-subscriptions/tasks/{task_id}")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True}

    items, total = await repo.list_western_subscription_scenes(offset=0, limit=30)
    assert total == 1
    assert items[0].theporndb_uuid == "scene-uuid-1"
