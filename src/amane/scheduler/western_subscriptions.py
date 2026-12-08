from __future__ import annotations

import asyncio
from collections import deque
from datetime import UTC, date as Date, datetime, timedelta
from typing import TYPE_CHECKING, Any

import structlog
from httpx2 import AsyncClient, Timeout

from ..enums import SiteName

if TYPE_CHECKING:
    from ..config import ConfigManager
    from ..db.repository import Repository

logger = structlog.get_logger()

_QUEUE_CHECK_INTERVAL = 30.0
_QUEUE_STOP_TIMEOUT = 120.0


def _build_scene_search_params(
    *,
    date: str,
    performer_id: int | None,
    performer_name: str,
    studio_id: int | None,
    studio_slug: str,
    tag_id: str | None,
    tag_name: str,
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "date": date,
        "date_operation": ">=",
        "orderBy": "most_relevant",
    }
    if performer_id is not None:
        params[f"performers[{performer_id}]"] = performer_name
        params["performer_and"] = "0"
    if studio_id is not None:
        params["site"] = studio_slug
        params["site_id"] = studio_id
    if tag_id is not None:
        params[f"tags[{tag_id}]"] = tag_name
        params["tag_and"] = "0"
    return params


def _latest_valid_scene_date(scenes: list[dict[str, Any]]) -> str | None:
    latest: Date | None = None
    for scene in scenes:
        value = scene.get("date")
        if not isinstance(value, str):
            continue
        normalized = value.strip().split("T", 1)[0].replace(".", "-").replace("/", "-")
        try:
            parsed = Date.fromisoformat(normalized)
        except ValueError:
            continue
        if parsed.isoformat() != normalized:
            continue
        if latest is None or parsed > latest:
            latest = parsed
    return latest.isoformat() if latest is not None else None


class WesternSubscriptionService:
    """欧美订阅专用 FIFO 队列; 手动与自动执行共用单 worker, 全局不并发."""

    def __init__(self, repo: Repository, config: ConfigManager):
        self._repo = repo
        self._config = config
        self._queue: deque[tuple[str, bool]] = deque()
        self._queued_ids: set[str] = set()
        self._pending_ids: set[str] = set()
        self._statuses: dict[str, str] = {}
        self._lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self._stop_signal = asyncio.Event()
        self._idle = asyncio.Event()
        self._idle.set()
        self._running = False
        self._worker_task: asyncio.Task[None] | None = None
        self._scheduler_task: asyncio.Task[None] | None = None

    def get_status(self, task_id: str) -> str:
        return self._statuses.get(task_id, "idle")

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._stop_signal.clear()
        self._worker_task = asyncio.create_task(self._worker_loop(), name="western-subscription-worker")
        try:
            await self._schedule_due_tasks()
        except Exception:
            logger.exception("western subscription startup scheduling failed")
        self._scheduler_task = asyncio.create_task(self._scheduler_loop(), name="western-subscription-scheduler")
        logger.info("western subscription service started")

    async def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self._stop_signal.set()
        self._wake.set()
        if self._scheduler_task is not None:
            await self._scheduler_task
            self._scheduler_task = None
        if self._worker_task is not None:
            try:
                await asyncio.wait_for(self._worker_task, timeout=_QUEUE_STOP_TIMEOUT)
            except TimeoutError:
                logger.warning("western subscription worker did not drain before shutdown")
                self._worker_task.cancel()
                try:
                    await self._worker_task
                except asyncio.CancelledError:
                    pass
            self._worker_task = None
        logger.info("western subscription service stopped")

    async def enqueue(
        self,
        task_id: str,
        *,
        immediate: bool = False,
        force: bool | None = None,
    ) -> bool:
        task = await self._repo.get_western_subscription_task(task_id)
        if task is None:
            return False
        force_run = immediate if force is None else force
        if not force_run and (task.mode != "auto" or not task.auto_enabled):
            return False
        async with self._lock:
            if task_id in self._pending_ids:
                return False
            self._queue.append((task_id, force_run))
            self._queued_ids.add(task_id)
            self._pending_ids.add(task_id)
            self._statuses[task_id] = "queued"
            self._idle.clear()
            self._wake.set()
            return True

    async def cancel_task(self, task_id: str) -> None:
        async with self._lock:
            if task_id in self._queued_ids:
                self._queue = deque(item for item in self._queue if item[0] != task_id)
                self._queued_ids.discard(task_id)
                self._pending_ids.discard(task_id)
            if task_id not in self._pending_ids:
                self._statuses[task_id] = "idle"
            if not self._pending_ids:
                self._idle.set()
            if not self._queue:
                self._wake.clear()

    async def set_enabled(self, task_id: str, enabled: bool) -> None:
        if not enabled:
            await self.cancel_task(task_id)
        else:
            await self._schedule_due_tasks()

    async def task_updated(self, task) -> None:
        if task.mode != "auto" or not task.auto_enabled:
            await self.cancel_task(task.id)
        else:
            if task.id not in self._pending_ids:
                self._statuses[task.id] = "idle"
            await self._schedule_due_tasks()

    async def wait_until_idle(self, timeout: float = 10.0) -> None:
        await asyncio.wait_for(self._idle.wait(), timeout=timeout)

    async def _scheduler_loop(self) -> None:
        while self._running:
            try:
                await self._schedule_due_tasks()
            except Exception:
                logger.exception("western subscription scheduler tick failed")
            try:
                await asyncio.wait_for(self._stop_signal.wait(), timeout=_QUEUE_CHECK_INTERVAL)
            except TimeoutError:
                pass

    async def _schedule_due_tasks(self) -> None:
        now = datetime.now(UTC)
        rows = await self._repo.list_western_subscription_tasks()
        for task, _total_count in rows:
            if task.mode != "auto" or not task.auto_enabled:
                continue
            last_success = task.last_success_at
            if last_success is None:
                due = True
            else:
                if last_success.tzinfo is None:
                    last_success = last_success.replace(tzinfo=UTC)
                due = now >= last_success + timedelta(hours=task.interval_hours or 24)
            if due:
                await self.enqueue(task.id, immediate=False, force=False)

    async def _worker_loop(self) -> None:
        while True:
            await self._wake.wait()
            async with self._lock:
                if not self._queue:
                    self._wake.clear()
                    if not self._running:
                        return
                    continue
                task_id, force_run = self._queue.popleft()
                self._queued_ids.discard(task_id)
                self._statuses[task_id] = "running"
            failed = False
            try:
                task = await self._repo.get_western_subscription_task(task_id)
                if task is None:
                    continue
                if not force_run and (task.mode != "auto" or not task.auto_enabled):
                    self._statuses[task_id] = "idle"
                    continue
                await self._execute_task(task_id)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                failed = True
                detail = getattr(exc, "detail", None)
                reason = str(detail if detail is not None else exc).strip() or exc.__class__.__name__
                try:
                    await self._repo.set_western_subscription_task_error(task_id, reason)
                except Exception:
                    logger.exception("failed to persist western subscription error", task_id=task_id)
                logger.exception("western subscription task failed", task_id=task_id, error=reason)
            finally:
                async with self._lock:
                    self._pending_ids.discard(task_id)
                    self._statuses[task_id] = "failed" if failed else "idle"
                    if not self._pending_ids:
                        self._idle.set()
                    if not self._queue:
                        self._wake.clear()
                        if not self._running:
                            self._wake.set()
                    else:
                        self._wake.set()

    async def _execute_task(self, task_id: str) -> None:
        # Lazy import avoids a routes -> deps -> AppRuntime -> scheduler import cycle.
        from ..api.routes.theporndb_scenes import (
            _fetch_scene_pages,
            _performer_entries,
            _resolve_exact_performer,
            _resolve_exact_site_details,
            _resolve_exact_tag,
            _scene_cover_image,
            _scene_studio_name,
        )

        task = await self._repo.get_western_subscription_task(task_id)
        if task is None:
            return
        cfg = self._config.hot.scraping.site_config.get(str(SiteName.THEPORNDB))
        token = cfg.api_token if cfg else None
        if not token:
            raise RuntimeError("未配置 ThePornDB API Token")

        performer_id = task.performer_id
        performer_name = task.performer
        studio_id = task.studio_id
        studio_slug = task.studio_slug or ""
        studio_name = task.studio
        tag_id = task.tag_id
        tag_name = task.tag

        async with AsyncClient(
            proxy=self._config.hot.network.proxy,
            timeout=Timeout(30),
            follow_redirects=True,
        ) as client:
            if performer_name and performer_id is None:
                resolved = await _resolve_exact_performer(client, token, performer_name)
                if resolved is None:
                    raise RuntimeError(f"ThePornDB 中未找到完全匹配的演员：{performer_name}")
                performer_id, performer_name = resolved

            if studio_name and (studio_id is None or not studio_slug):
                resolved_site = await _resolve_exact_site_details(client, token, studio_name)
                if resolved_site is None:
                    raise RuntimeError(f"ThePornDB 中未找到完全匹配的制作商：{studio_name}")
                studio_id, studio_slug, studio_name = resolved_site

            if tag_name and tag_id is None:
                resolved_tag = await _resolve_exact_tag(client, token, tag_name)
                if resolved_tag is None:
                    raise RuntimeError(f"ThePornDB 中未找到完全匹配的 TAG：{tag_name}")
                tag_id, tag_name = next(iter(resolved_tag.items()))

            await self._repo.set_western_subscription_resolved_ids(
                task_id,
                performer_id=performer_id,
                performer_name=performer_name,
                studio_id=studio_id,
                studio_name=studio_name,
                studio_slug=studio_slug or None,
                tag_id=tag_id,
                tag_name=tag_name,
            )
            params = _build_scene_search_params(
                date=task.date,
                performer_id=performer_id,
                performer_name=performer_name,
                studio_id=studio_id,
                studio_slug=studio_slug,
                tag_id=tag_id,
                tag_name=tag_name,
            )
            candidates = await _fetch_scene_pages(client, params, {"Authorization": f"Bearer {token}"})

        scenes_by_uuid: dict[str, dict[str, Any]] = {}
        for scene in candidates:
            raw_uuid = scene.get("id")
            if raw_uuid is None or not str(raw_uuid).strip():
                continue
            uuid = str(raw_uuid).strip().casefold()
            raw_date = scene.get("date")
            normalized_date = (
                raw_date.strip().split("T", 1)[0].replace(".", "-").replace("/", "-")
                if isinstance(raw_date, str)
                else ""
            )
            scenes_by_uuid.setdefault(
                uuid,
                {
                    "theporndb_uuid": uuid,
                    "title": str(scene.get("title") or ""),
                    "date": normalized_date or str(raw_date or ""),
                    "studio": _scene_studio_name(scene) or studio_name,
                    "performers": _performer_entries(scene),
                    "image_url": _scene_cover_image(scene),
                },
            )

        scene_rows = list(scenes_by_uuid.values())
        added_count = await self._repo.save_western_subscription_scene_batch(task_id, scene_rows)
        completed_at = datetime.now(UTC)
        next_date = _latest_valid_scene_date(candidates) or task.date
        await self._repo.set_western_subscription_task_result(
            task_id,
            date=next_date,
            added_count=added_count,
            completed_at=completed_at,
        )
        logger.info(
            "western subscription task completed",
            task_id=task_id,
            added=added_count,
            total_fetched=len(scene_rows),
            next_date=next_date,
        )
