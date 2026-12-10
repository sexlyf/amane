from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_
from sqlmodel import col, select

from ...parsing import ContentType
from ..models import Metadata, UncollectedScene, UncollectedSceneActorBuild
from .base import RepositoryMixinBase, acquire_write_lock


def _refresh_official_performer_genders(
    existing: list[dict[str, Any]],
    incoming: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """仅用新抓取到的官方性别更新名单记录; 不使用本地推断值, 也不触碰本地演员档案."""
    incoming_gender = {
        str(entry.get("name") or "").strip().casefold(): entry.get("official_gender")
        for entry in incoming
        if isinstance(entry, dict)
        and isinstance(entry.get("name"), str)
        and entry.get("name", "").strip()
        and entry.get("official_gender") is not None
    }
    refreshed: list[dict[str, Any]] = []
    for entry in existing:
        if not isinstance(entry, dict):
            refreshed.append(entry)
            continue
        official_gender = incoming_gender.get(str(entry.get("name") or "").strip().casefold())
        if official_gender is not None and entry.get("official_gender") != official_gender:
            refreshed.append({**entry, "official_gender": official_gender})
        else:
            refreshed.append(entry)
    return refreshed


def _matches_uncollected_scene_performer(item: UncollectedScene, *, name: str) -> bool:
    normalized_name = name.strip().casefold()
    if not normalized_name:
        return True
    return any(
        isinstance(entry, dict)
        and isinstance(entry.get("name"), str)
        and entry["name"].strip().casefold() == normalized_name
        for entry in (item.performers or [])
    )


class UncollectedScenesRepoMixin(RepositoryMixinBase):
    async def add_uncollected_scene(
        self,
        *,
        theporndb_uuid: str,
        title: str,
        date: str,
        studio: str,
        performers: list[dict[str, str | None]],
        image_url: str | None,
    ) -> tuple[UncollectedScene | None, bool]:
        """按 UUID 幂等登记; 已存在时保留原记录."""
        normalized_uuid = theporndb_uuid.strip().casefold()
        async with self._session() as session:
            await acquire_write_lock(session)
            collected = (
                await session.exec(
                    select(Metadata.id)
                    .where(
                        func.lower(col(Metadata.theporndb_uuid)) == normalized_uuid,
                        col(Metadata.content_type) == ContentType.WESTERN,
                    )
                    .limit(1)
                )
            ).first()
            if collected is not None:
                return None, False
            existing = (
                await session.exec(
                    select(UncollectedScene).where(func.lower(col(UncollectedScene.theporndb_uuid)) == normalized_uuid)
                )
            ).first()
            if existing is not None:
                refreshed_performers = _refresh_official_performer_genders(existing.performers or [], performers)
                if refreshed_performers != (existing.performers or []):
                    existing.performers = refreshed_performers
                    session.add(existing)
                await session.commit()
                return existing, False
            item = UncollectedScene(
                theporndb_uuid=normalized_uuid,
                title=title,
                date=date,
                studio=studio,
                performers=performers,
                image_url=image_url,
            )
            session.add(item)
            await session.commit()
            await session.refresh(item)
            return item, True

    async def add_uncollected_scenes(
        self,
        scenes: list[dict[str, Any]],
        *,
        full_update: bool = False,
    ) -> tuple[int, int, int, int, list[str]]:
        """批量建档; 增量模式完全跳过已存在记录, 完整模式覆盖更新已存在记录."""
        normalized: dict[str, dict[str, Any]] = {}
        for scene in scenes:
            uuid = str(scene.get("theporndb_uuid") or "").strip().casefold()
            if uuid:
                normalized.setdefault(uuid, {**scene, "theporndb_uuid": uuid})
        if not normalized:
            return 0, 0, 0, 0, []

        uuids = list(normalized)
        async with self._session() as session:
            await acquire_write_lock(session)
            existing_rows = await session.exec(
                select(func.lower(col(UncollectedScene.theporndb_uuid))).where(
                    func.lower(col(UncollectedScene.theporndb_uuid)).in_(uuids)
                )
            )
            existing = {str(value) for value in existing_rows.all() if value}
            collected_rows = await session.exec(
                select(func.lower(col(Metadata.theporndb_uuid))).where(
                    func.lower(col(Metadata.theporndb_uuid)).in_(uuids),
                    col(Metadata.content_type) == ContentType.WESTERN,
                )
            )
            collected = {str(value) for value in collected_rows.all() if value}

            added = 0
            updated = 0
            already_listed = 0
            already_collected = 0
            replaced_image_urls: list[str] = []
            for uuid, scene in normalized.items():
                if uuid in collected:
                    already_collected += 1
                    continue
                if uuid in existing:
                    already_listed += 1
                    if full_update:
                        existing_item = (
                            await session.exec(
                                select(UncollectedScene).where(func.lower(col(UncollectedScene.theporndb_uuid)) == uuid)
                            )
                        ).first()
                        if existing_item is not None:
                            incoming_image_url = scene.get("image_url")
                            if existing_item.image_url != incoming_image_url and existing_item.image_url:
                                replaced_image_urls.append(existing_item.image_url)
                            existing_item.title = str(scene.get("title") or "")
                            existing_item.date = str(scene.get("date") or "")
                            existing_item.studio = str(scene.get("studio") or "")
                            existing_item.performers = scene.get("performers") or []
                            existing_item.image_url = incoming_image_url
                            session.add(existing_item)
                            updated += 1
                else:
                    session.add(
                        UncollectedScene(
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
            return added, updated, already_listed, already_collected, replaced_image_urls

    async def record_uncollected_scene_actor_build(
        self,
        actor_name: str,
        mode: str,
        theporndb_performer_id: int | None = None,
    ) -> None:
        normalized_name = actor_name.strip()
        if mode == "western":
            if theporndb_performer_id is None or theporndb_performer_id <= 0:
                return
            identity_key = f"theporndb:{theporndb_performer_id}"
        else:
            if not normalized_name:
                return
            identity_key = f"name:{normalized_name}
        async with self._session() as session:
            await acquire_write_lock(session)
            existing = (
                await session.exec(
                    select(UncollectedSceneActorBuild.id)
                    .where(
                        col(UncollectedSceneActorBuild.mode) == mode,
                        col(UncollectedSceneActorBuild.identity_key) == identity_key,
                    )
                    .limit(1)
                )
            ).first()
            if existing is None:
                session.add(
                    UncollectedSceneActorBuild(
                        mode=mode,
                        actor_name=normalized_name,
                        identity_key=identity_key,
                    )
                )
                await session.commit()

    async def has_uncollected_scene_actor_build(
        self,
        actor_name: str = "",
        mode: str = "western",
        theporndb_performer_id: int | None = None,
    ) -> bool:
        normalized_name = actor_name.strip()
        if mode == "western":
            if theporndb_performer_id is None or theporndb_performer_id <= 0:
                return False
            identity_key = f"theporndb:{theporndb_performer_id}"
        else:
            if not normalized_name:
                return False
            identity_key = f"name:{normalized_name.casefold()}"
        async with self._session() as session:
            result = await session.exec(
                select(UncollectedSceneActorBuild.id)
                .where(
                    col(UncollectedSceneActorBuild.mode) == mode,
                    col(UncollectedSceneActorBuild.identity_key) == identity_key,
                )
                .limit(1)
            )
            return result.first() is not None

    async def list_uncollected_scenes(
        self,
        *,
        offset: int,
        limit: int,
        query: str | None = None,
        performer: str | list[str] | None = None,
        studio: str | list[str] | None = None,
        performer_name: str | None = None,
        studio_name: str | None = None,
    ) -> tuple[list[UncollectedScene], int]:
        raw_performers = [performer] if isinstance(performer, str) else performer or []
        raw_studios = [studio] if isinstance(studio, str) else studio or []
        performers = [name.strip() for name in raw_performers if name.strip()]
        studios = [name.strip().casefold() for name in raw_studios if name.strip()]
        conditions = []
        if query:
            pattern = f"%{query.strip()}%"
            conditions.append(
                or_(
                    col(UncollectedScene.title).ilike(pattern),
                    col(UncollectedScene.theporndb_uuid).ilike(pattern),
                )
            )
        if studios:
            conditions.append(func.lower(col(UncollectedScene.studio)).in_(studios))
        if studio_name and studio_name.strip():
            conditions.append(func.lower(col(UncollectedScene.studio)) == studio_name.strip().casefold())
        async with self._session() as session:
            stmt = select(UncollectedScene)
            if conditions:
                stmt = stmt.where(*conditions)
            stmt = stmt.order_by(col(UncollectedScene.created_at).desc(), col(UncollectedScene.id).asc())
            if performers or (performer_name and performer_name.strip()):
                # 同一筛选字段多选时按 OR 匹配; 独立的精确检索条件仍与筛选条件按 AND 组合.
                candidates = list((await session.exec(stmt)).all())
                matched = [
                    item
                    for item in candidates
                    if (
                        not performers
                        or any(_matches_uncollected_scene_performer(item, name=name) for name in performers)
                    )
                    and (
                        not performer_name
                        or not performer_name.strip()
                        or _matches_uncollected_scene_performer(item, name=performer_name)
                    )
                ]
                return matched[offset : offset + limit], len(matched)

            count_stmt = select(func.count()).select_from(UncollectedScene)
            if conditions:
                count_stmt = count_stmt.where(*conditions)
            total = int((await session.exec(count_stmt)).one())
            items = list((await session.exec(stmt.offset(offset).limit(limit))).all())
            return items, total

    async def list_uncollected_scene_facets(self) -> tuple[list[str], list[str]]:
        """返回未收录名单中实际出现的演员展示名与制作商原名."""
        async with self._session() as session:
            rows = (await session.exec(select(UncollectedScene))).all()
        studios: dict[str, str] = {}
        performers: dict[str, str] = {}
        for item in rows:
            studio = item.studio
            entries = item.performers
            if isinstance(studio, str) and studio.strip():
                studios.setdefault(studio.casefold(), studio.strip())
            for entry in entries or []:
                if isinstance(entry, dict):
                    name = entry.get("name")
                    if isinstance(name, str) and name.strip():
                        performers.setdefault(name.casefold(), name.strip())
        return sorted(performers.values(), key=str.casefold), sorted(studios.values(), key=str.casefold)

    async def list_uncollected_scene_image_urls(self) -> list[str]:
        """返回当前未收录档案仍引用的原始封面 URL。"""
        async with self._session() as session:
            result = await session.exec(
                select(UncollectedScene.image_url).where(col(UncollectedScene.image_url).is_not(None))
            )
            return [url for url in result.all() if isinstance(url, str) and url]

    async def delete_uncollected_scene(self, theporndb_uuid: str) -> tuple[bool, str | None]:
        normalized_uuid = theporndb_uuid.strip().casefold()
        async with self._session() as session:
            item = (
                await session.exec(
                    select(UncollectedScene).where(func.lower(col(UncollectedScene.theporndb_uuid)) == normalized_uuid)
                )
            ).first()
            if item is None:
                return False, None
            image_url = item.image_url
            await session.delete(item)
            await session.commit()
            return True, image_url

    async def prune_collected_uncollected_scene(self, theporndb_uuid: str) -> str | None:
        normalized_uuid = theporndb_uuid.strip().casefold()
        async with self._session() as session:
            await acquire_write_lock(session)
            collected = (
                await session.exec(
                    select(Metadata.id)
                    .where(
                        func.lower(col(Metadata.theporndb_uuid)) == normalized_uuid,
                        col(Metadata.content_type) == ContentType.WESTERN,
                    )
                    .limit(1)
                )
            ).first()
            if collected is None:
                return None
            item = (
                await session.exec(
                    select(UncollectedScene).where(func.lower(col(UncollectedScene.theporndb_uuid)) == normalized_uuid)
                )
            ).first()
            if item is None:
                return None
            image_url = item.image_url
            await session.delete(item)
            await session.commit()
            return image_url

    async def prune_collected_uncollected_scenes(self) -> tuple[int, list[str]]:
        async with self._session() as session:
            await acquire_write_lock(session)
            collected_rows = await session.exec(
                select(func.lower(col(Metadata.theporndb_uuid))).where(
                    col(Metadata.theporndb_uuid).is_not(None),
                    col(Metadata.content_type) == ContentType.WESTERN,
                )
            )
            collected = {str(value) for value in collected_rows.all() if value}
            if not collected:
                return 0, []
            items = list(
                (
                    await session.exec(
                        select(UncollectedScene).where(func.lower(col(UncollectedScene.theporndb_uuid)).in_(collected))
                    )
                ).all()
            )
            image_urls = [item.image_url for item in items if item.image_url]
            for item in items:
                await session.delete(item)
            await session.commit()
            return len(items), image_urls
