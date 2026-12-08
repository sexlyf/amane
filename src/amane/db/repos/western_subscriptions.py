from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func
from sqlmodel import col, select

from ...parsing import ContentType
from ..models import Metadata, WesternSubscriptionScene, WesternSubscriptionTask
from .base import RepositoryMixinBase, acquire_write_lock, chunks


def _matches_subscription_performer(item: WesternSubscriptionScene, name: str) -> bool:
    normalized = name.strip().casefold()
    if not normalized:
        return True
    return any(
        isinstance(entry, dict)
        and isinstance(entry.get("name"), str)
        and entry["name"].strip().casefold() == normalized
        for entry in (item.performers or [])
    )


class WesternSubscriptionsRepoMixin(RepositoryMixinBase):
    async def create_western_subscription_task(
        self,
        *,
        performer: str,
        studio: str,
        tag: str,
        date: str,
        mode: str,
        interval_hours: int | None,
    ) -> WesternSubscriptionTask:
        task = WesternSubscriptionTask(
            performer=performer,
            studio=studio,
            tag=tag,
            date=date,
            mode=mode,
            interval_hours=interval_hours,
            auto_enabled=mode == "auto",
        )
        async with self._session() as session:
            session.add(task)
            await session.commit()
            await session.refresh(task)
            return task

    async def get_western_subscription_task(self, task_id: str) -> WesternSubscriptionTask | None:
        async with self._session() as session:
            return await session.get(WesternSubscriptionTask, task_id)

    async def list_western_subscription_tasks(self) -> list[tuple[WesternSubscriptionTask, int]]:
        async with self._session() as session:
            tasks = list(
                (
                    await session.exec(
                        select(WesternSubscriptionTask).order_by(
                            col(WesternSubscriptionTask.created_at).desc(),
                            col(WesternSubscriptionTask.id).asc(),
                        )
                    )
                ).all()
            )
            count_rows = (
                await session.exec(
                    select(WesternSubscriptionScene.task_id, func.count())
                    .group_by(col(WesternSubscriptionScene.task_id))
                )
            ).all()
        counts = {str(task_id): int(count) for task_id, count in count_rows}
        return [(task, counts.get(task.id, 0)) for task in tasks]

    async def update_western_subscription_task(
        self,
        task_id: str,
        *,
        performer: str,
        studio: str,
        tag: str,
        date: str,
        mode: str,
        interval_hours: int | None,
    ) -> WesternSubscriptionTask | None:
        async with self._session() as session:
            await acquire_write_lock(session)
            task = await session.get(WesternSubscriptionTask, task_id)
            if task is None:
                return None
            if task.performer != performer:
                task.performer_id = None
            if task.studio != studio:
                task.studio_id = None
                task.studio_slug = None
            if task.tag != tag:
                task.tag_id = None
            was_auto = task.mode == "auto"
            task.performer = performer
            task.studio = studio
            task.tag = tag
            task.date = date
            task.mode = mode
            task.interval_hours = interval_hours
            if mode == "manual":
                task.auto_enabled = False
            elif not was_auto:
                task.auto_enabled = True
            task.error = None
            task.updated_at = datetime.now(UTC)
            session.add(task)
            await session.commit()
            await session.refresh(task)
            return task

    async def set_western_subscription_auto(
        self, task_id: str, enabled: bool
    ) -> WesternSubscriptionTask | None:
        async with self._session() as session:
            await acquire_write_lock(session)
            task = await session.get(WesternSubscriptionTask, task_id)
            if task is None:
                return None
            if task.mode != "auto":
                return task
            task.auto_enabled = enabled
            task.updated_at = datetime.now(UTC)
            session.add(task)
            await session.commit()
            await session.refresh(task)
            return task

    async def delete_western_subscription_task(self, task_id: str) -> bool:
        """仅删除任务配置; 订阅作品保留为独立历史名单."""
        async with self._session() as session:
            await acquire_write_lock(session)
            task = await session.get(WesternSubscriptionTask, task_id)
            if task is None:
                return False
            await session.delete(task)
            await session.commit()
            return True

    async def set_western_subscription_resolved_ids(
        self,
        task_id: str,
        *,
        performer_id: int | None,
        performer_name: str,
        studio_id: int | None,
        studio_name: str,
        studio_slug: str | None,
        tag_id: str | None,
        tag_name: str,
    ) -> bool:
        async with self._session() as session:
            await acquire_write_lock(session)
            task = await session.get(WesternSubscriptionTask, task_id)
            if task is None:
                return False
            task.performer_id = performer_id
            if performer_name:
                task.performer = performer_name
            task.studio_id = studio_id
            if studio_name:
                task.studio = studio_name
            task.studio_slug = studio_slug
            task.tag_id = tag_id
            if tag_name:
                task.tag = tag_name
            task.updated_at = datetime.now(UTC)
            session.add(task)
            await session.commit()
            return True

    async def set_western_subscription_task_result(
        self,
        task_id: str,
        *,
        date: str,
        added_count: int,
        completed_at: datetime,
    ) -> bool:
        async with self._session() as session:
            await acquire_write_lock(session)
            task = await session.get(WesternSubscriptionTask, task_id)
            if task is None:
                return False
            task.date = date
            task.last_added_count = added_count
            task.last_success_at = completed_at
            task.error = None
            task.updated_at = completed_at
            session.add(task)
            await session.commit()
            return True

    async def set_western_subscription_task_error(self, task_id: str, error: str) -> bool:
        async with self._session() as session:
            await acquire_write_lock(session)
            task = await session.get(WesternSubscriptionTask, task_id)
            if task is None:
                return False
            task.error = error
            task.mode = "manual"
            task.auto_enabled = False
            task.updated_at = datetime.now(UTC)
            session.add(task)
            await session.commit()
            return True

    async def save_western_subscription_scene_batch(
        self, task_id: str, scenes: list[dict[str, Any]]
    ) -> int:
        """按任务 + ThePornDB UUID 去重, 并在写入前排除正式欧美片库作品."""
        normalized: dict[str, dict[str, Any]] = {}
        for scene in scenes:
            uuid = str(scene.get("theporndb_uuid") or "").strip().casefold()
            if uuid:
                normalized.setdefault(uuid, {**scene, "theporndb_uuid": uuid})
        if not normalized:
            return 0

        uuids = list(normalized)
        added = 0
        async with self._session() as session:
            await acquire_write_lock(session)
            task = await session.get(WesternSubscriptionTask, task_id)
            if task is None:
                return 0
            existing: set[str] = set()
            collected: set[str] = set()
            for batch in chunks(uuids):
                rows = await session.exec(
                    select(func.lower(col(WesternSubscriptionScene.theporndb_uuid))).where(
                        col(WesternSubscriptionScene.task_id) == task_id,
                        func.lower(col(WesternSubscriptionScene.theporndb_uuid)).in_(batch),
                    )
                )
                existing.update(str(value) for value in rows.all() if value)
                collected_rows = await session.exec(
                    select(func.lower(col(Metadata.theporndb_uuid))).where(
                        func.lower(col(Metadata.theporndb_uuid)).in_(batch),
                        col(Metadata.content_type) == ContentType.WESTERN,
                    )
                )
                collected.update(str(value) for value in collected_rows.all() if value)

            for uuid, scene in normalized.items():
                if uuid in existing or uuid in collected:
                    continue
                session.add(
                    WesternSubscriptionScene(
                        task_id=task_id,
                        theporndb_uuid=uuid,
                        title=str(scene.get("title") or ""),
                        date=str(scene.get("date") or ""),
                        studio=str(scene.get("studio") or ""),
                        performers=scene.get("performers") or [],
                        image_url=scene.get("image_url"),
                    )
                )
                added += 1
            await session.commit()
        return added

    async def list_western_subscription_scenes(
        self,
        *,
        offset: int,
        limit: int,
        performer: str | list[str] | None = None,
        studio: str | list[str] | None = None,
        performer_name: str | None = None,
        studio_name: str | None = None,
    ) -> tuple[list[WesternSubscriptionScene], int]:
        raw_performers = [performer] if isinstance(performer, str) else performer or []
        raw_studios = [studio] if isinstance(studio, str) else studio or []
        performers = [name.strip() for name in raw_performers if name.strip()]
        studios = [name.strip().casefold() for name in raw_studios if name.strip()]
        conditions = []
        if studios:
            conditions.append(func.lower(col(WesternSubscriptionScene.studio)).in_(studios))
        if studio_name and studio_name.strip():
            conditions.append(func.lower(col(WesternSubscriptionScene.studio)) == studio_name.strip().casefold())
        async with self._session() as session:
            stmt = select(WesternSubscriptionScene)
            if conditions:
                stmt = stmt.where(*conditions)
            stmt = stmt.order_by(
                col(WesternSubscriptionScene.created_at).desc(),
                col(WesternSubscriptionScene.id).asc(),
            )
            candidates = list((await session.exec(stmt)).all())
        if performers:
            candidates = [
                item for item in candidates
                if any(_matches_subscription_performer(item, name) for name in performers)
            ]
        if performer_name and performer_name.strip():
            candidates = [
                item for item in candidates
                if _matches_subscription_performer(item, performer_name)
            ]
        return candidates[offset : offset + limit], len(candidates)

    async def list_western_subscription_scene_facets(self) -> tuple[list[str], list[str]]:
        async with self._session() as session:
            rows = (await session.exec(select(WesternSubscriptionScene))).all()
        studios: dict[str, str] = {}
        performers: dict[str, str] = {}
        for item in rows:
            if item.studio.strip():
                studios.setdefault(item.studio.casefold(), item.studio.strip())
            for entry in item.performers or []:
                name = entry.get("name") if isinstance(entry, dict) else None
                if isinstance(name, str) and name.strip():
                    performers.setdefault(name.casefold(), name.strip())
        return sorted(performers.values(), key=str.casefold), sorted(studios.values(), key=str.casefold)

    async def delete_western_subscription_scenes(self, theporndb_uuid: str) -> tuple[int, list[str]]:
        """相同 UUID 若来自多个任务, 名单页按 UUID 移除时一并移除这些副本."""
        normalized_uuid = theporndb_uuid.strip().casefold()
        async with self._session() as session:
            await acquire_write_lock(session)
            items = list(
                (
                    await session.exec(
                        select(WesternSubscriptionScene).where(
                            func.lower(col(WesternSubscriptionScene.theporndb_uuid)) == normalized_uuid
                        )
                    )
                ).all()
            )
            image_urls = [item.image_url for item in items if item.image_url]
            for item in items:
                await session.delete(item)
            await session.commit()
        return len(items), image_urls

    async def prune_collected_western_subscription_scenes(self) -> tuple[int, list[str]]:
        """仅按正式 WESTERN Metadata UUID 清理订阅名单, 不查询其它未收录名单."""
        async with self._session() as session:
            await acquire_write_lock(session)
            collected_rows = await session.exec(
                select(func.lower(col(Metadata.theporndb_uuid))).where(
                    Metadata.theporndb_uuid.is_not(None),
                    col(Metadata.content_type) == ContentType.WESTERN,
                )
            )
            collected = {str(value) for value in collected_rows.all() if value}
            if not collected:
                return 0, []
            items = []
            for batch in chunks(list(collected)):
                rows = await session.exec(
                    select(WesternSubscriptionScene).where(
                        func.lower(col(WesternSubscriptionScene.theporndb_uuid)).in_(batch)
                    )
                )
                items.extend(rows.all())
            image_urls = [item.image_url for item in items if item.image_url]
            for item in items:
                await session.delete(item)
            await session.commit()
        return len(items), image_urls
