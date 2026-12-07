from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func
from sqlmodel import col, select

from ..models import UncollectedStreamingScene
from .base import RepositoryMixinBase, acquire_write_lock


def _normalize_number(value: str) -> str:
    return value.strip()


def _matches_performer(item: UncollectedStreamingScene, name: str) -> bool:
    needle = name.strip().casefold()
    return not needle or any(
        isinstance(value, str) and value.strip().casefold() == needle
        for value in item.performers or []
    )


class UncollectedStreamingScenesRepoMixin(RepositoryMixinBase):
    """Repository for the isolated 10mu+1pon+paco list; never queries Metadata."""

    async def list_uncollected_streaming_scenes(
        self,
        *,
        offset: int,
        limit: int,
        source: str = "",
        query: str = "",
        performer: str = "",
    ) -> tuple[list[UncollectedStreamingScene], int]:
        conditions = []
        if source:
            conditions.append(col(UncollectedStreamingScene.source) == source)
        if query.strip():
            needle = query.strip().casefold()
            conditions.append(func.lower(col(UncollectedStreamingScene.number)).like(f"{needle}%"))
        async with self._session() as session:
            stmt = select(UncollectedStreamingScene)
            if conditions:
                stmt = stmt.where(*conditions)
            stmt = stmt.order_by(
                col(UncollectedStreamingScene.delivery_date).desc(),
                col(UncollectedStreamingScene.created_at).desc(),
                col(UncollectedStreamingScene.id).asc(),
            )
            if performer.strip():
                candidates = list((await session.exec(stmt)).all())
                matched = [item for item in candidates if _matches_performer(item, performer)]
                return matched[offset : offset + limit], len(matched)
            count_stmt = select(func.count()).select_from(UncollectedStreamingScene)
            if conditions:
                count_stmt = count_stmt.where(*conditions)
            total = int((await session.exec(count_stmt)).one())
            items = list((await session.exec(stmt.offset(offset).limit(limit))).all())
            return items, total

    async def list_uncollected_streaming_facets(self) -> tuple[list[str], list[str]]:
        async with self._session() as session:
            rows = (
                await session.exec(
                    select(UncollectedStreamingScene.performers).distinct()
                )
            ).all()
            sources = (
                await session.exec(select(UncollectedStreamingScene.source).distinct())
            ).all()
        names: dict[str, str] = {}
        for performers in rows:
            for name in performers or []:
                if isinstance(name, str) and name.strip():
                    names.setdefault(name.casefold(), name.strip())
        return sorted(names.values(), key=str.casefold), sorted(
            {str(value) for value in sources if value}, key=str.casefold
        )

    async def list_uncollected_streaming_poster_paths(self) -> dict[tuple[str, str], str | None]:
        async with self._session() as session:
            rows = (
                await session.exec(
                    select(
                        col(UncollectedStreamingScene.source),
                        col(UncollectedStreamingScene.number),
                        col(UncollectedStreamingScene.poster_path),
                    )
                )
            ).all()
        return {(str(source), str(number)): path for source, number, path in rows}

    async def add_uncollected_streaming_scenes(
        self,
        scenes: list[dict[str, Any]],
        *,
        full_update: bool = False,
    ) -> tuple[int, int, int, list[str]]:
        normalized: dict[tuple[str, str], dict[str, Any]] = {}
        for scene in scenes:
            source = str(scene.get("source") or "").strip()
            number = _normalize_number(str(scene.get("number") or ""))
            if source in {"10musume", "1pondo", "pacopacomama"} and number:
                normalized.setdefault(
                    (source, number),
                    {**scene, "source": source, "number": number},
                )
        if not normalized:
            return 0, 0, 0, []

        async with self._session() as session:
            await acquire_write_lock(session)
            added = updated = already_listed = 0
            replaced_paths: list[str] = []
            for (source, number), scene in normalized.items():
                current = (
                    await session.exec(
                        select(UncollectedStreamingScene).where(
                            col(UncollectedStreamingScene.source) == source,
                            col(UncollectedStreamingScene.number) == number,
                        )
                    )
                ).first()
                incoming_path = scene.get("poster_path")
                if current is not None:
                    if full_update:
                        current.delivery_date = str(scene.get("delivery_date") or "")
                        current.performers = list(scene.get("performers") or [])
                        if (
                            current.poster_path
                            and incoming_path
                            and current.poster_path != incoming_path
                        ):
                            replaced_paths.append(current.poster_path)
                        current.poster_path = incoming_path or current.poster_path
                        current.updated_at = datetime.now(UTC)
                        session.add(current)
                        updated += 1
                    else:
                        if current.poster_path is None and incoming_path:
                            current.poster_path = incoming_path
                            current.updated_at = datetime.now(UTC)
                            session.add(current)
                        already_listed += 1
                    continue
                session.add(
                    UncollectedStreamingScene(
                        source=source,
                        number=number,
                        delivery_date=str(scene.get("delivery_date") or ""),
                        performers=list(scene.get("performers") or []),
                        poster_path=incoming_path,
                    )
                )
                added += 1
            await session.commit()
        return added, updated, already_listed, replaced_paths

    async def delete_uncollected_streaming_scene(
        self,
        source: str,
        number: str,
    ) -> tuple[bool, str | None]:
        async with self._session() as session:
            item = (
                await session.exec(
                    select(UncollectedStreamingScene).where(
                        col(UncollectedStreamingScene.source) == source,
                        col(UncollectedStreamingScene.number) == _normalize_number(number),
                    )
                )
            ).first()
            if item is None:
                return False, None
            poster_path = item.poster_path
            await session.delete(item)
            await session.commit()
            return True, poster_path
