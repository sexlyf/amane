import asyncio
from types import SimpleNamespace
from typing import Any, cast

import pytest

from amane.scheduler.western_subscriptions import (
    WesternSubscriptionService,
    _build_scene_search_params,
    _latest_valid_scene_date,
)


def test_build_scene_search_params_matches_theporndb_filter_contract():
    params = _build_scene_search_params(
        date="2017-09-01",
        performer_id=88840,
        performer_name="Mercedes Carrera",
        studio_id=4611,
        studio_slug="evilangel",
        tag_id="70",
        tag_name="Anal",
    )
    assert params == {
        "date": "2017-09-01",
        "date_operation": ">=",
        "orderBy": "most_relevant",
        "performers[88840]": "Mercedes Carrera",
        "performer_and": "0",
        "site": "evilangel",
        "site_id": 4611,
        "tags[70]": "Anal",
        "tag_and": "0",
    }


def test_latest_valid_scene_date_ignores_invalid_dates_and_does_not_depend_on_order():
    assert (
        _latest_valid_scene_date(
            [
                {"date": "2026-12-01"},
                {"date": "not-a-date"},
                {"date": "2026-12-04T00:00:00Z"},
                {"date": ""},
                {"date": "2026.12.03"},
            ]
        )
        == "2026-12-04"
    )
    assert _latest_valid_scene_date([{"date": "invalid"}]) is None


@pytest.mark.asyncio
async def test_western_subscription_tasks_share_one_serial_queue(monkeypatch: pytest.MonkeyPatch):
    class FakeRepo:
        async def list_western_subscription_tasks(self):
            return []

        async def get_western_subscription_task(self, task_id: str):
            return SimpleNamespace(mode="manual", auto_enabled=False)

    service = WesternSubscriptionService(cast(Any, FakeRepo()), cast(Any, SimpleNamespace()))
    active = 0
    maximum = 0
    completed: list[str] = []

    async def fake_execute(task_id: str):
        nonlocal active, maximum
        active += 1
        maximum = max(maximum, active)
        await asyncio.sleep(0.01)
        completed.append(task_id)
        active -= 1

    monkeypatch.setattr(service, "_execute_task", fake_execute)
    await service.start()
    await service.enqueue("task-a", immediate=True)
    await service.enqueue("task-b", immediate=True)
    await service.wait_until_idle()
    await service.stop()

    assert completed == ["task-a", "task-b"]
    assert maximum == 1
