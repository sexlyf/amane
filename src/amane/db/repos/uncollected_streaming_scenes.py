from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func
from sqlmodel import col, select

from ...parsing import ContentType
from ..models import Metadata, UncollectedStreamingScene
from .base import RepositoryMixinBase, acquire_write_lock


def _normalize_number(value: str) -> str:
    return value.strip()


def _matches_performer(item: UncollectedStreamingScene, name: str) -> bool:
    needle = name.strip().casefold()
    return not needle or any(
        isinstance(value, str) and value.strip().casefold() == needle for value in item.performers or []
    )


class UncollectedStreamingScenesRepoMixin(RepositoryMixinBase):
    """Repository for the isolated 10mu+1pon+paco list; formal Metadata is read-only."""

    async def list_uncollected_streaming_scenes(
        self,
        *,
        offset: int,
        limit: int,
        source: str | Sequence[str] | None = None,
        query: str = "",
        performer: str | list[str] | None = None,
    ) -> tuple[list[UncollectedStreamingScene], int]:
        raw_sources = [source] if isinstance(source, str) else source or []
        raw_performers = [performer] if isinstance(performer, str) else performer or []
        sources = [value.strip() for value in raw_sources if value.strip()]
        performers = [value.strip() for value in raw_performers if value.strip()]
        conditions = []
        if sources:
            conditions.append(col(UncollectedStreamingScene.source).in_(sources))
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
            if performers:
                candidates = list((await session.exec(stmt)).all())
                matched = [item for item in candidates if any(_matches_performer(item, name) for name in performers)]
                return matched[offset : offset + limit], len(matched)
            count_stmt = select(func.count()).select_from(UncollectedStreamingScene)
            if conditions:
                count_stmt = count_stmt.where(*conditions)
            total = int((await session.exec(count_stmt)).one())
            items = list((await session.exec(stmt.offset(offset).limit(limit))).all())
            return items, total

    async def list_uncollected_streaming_facets(self) -> tuple[list[str], list[str]]:
        async with self._session() as session:
            rows = (await session.exec(select(UncollectedStreamingScene.performers).distinct())).all()
            sources = (await session.exec(select(UncollectedStreamingScene.source).distinct())).all()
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

    async def list_collected_streaming_numbers(self, numbers: list[str]) -> set[str]:
        normalized = {number.strip().upper() for number in numbers if number.strip()}
        if not normalized:
            return set()
        async with self._session() as session:
            rows = await session.exec(
                select(func.upper(col(Metadata.number))).where(
                    func.upper(col(Metadata.number)).in_(normalized),
                    col(Metadata.content_type) != ContentType.WESTERN,
                )
            )
            return {str(value) for value in rows.all() if value}

    async def add_uncollected_streaming_scenes(
        self,
        scenes: list[dict[str, Any]],
        *,
        full_update: bool = False,
    ) -> tuple[int, int, int, int, list[str]]:
        normalized: dict[str, dict[str, Any]] = {}
        for scene in scenes:
            source = str(scene.get("source") or "").strip()
            number = _normalize_number(str(scene.get("number") or ""))
            expected = (
                r"HEYZO-[0-9]+"
                if source == "heyzo"
                else r"[0-9]{6}-[0-9]{3}"
                if source == "caribbeancom"
                else r"[0-9]{6}_[0-9]{2}"
                if source == "10musume"
                else r"[0-9]{6}_[0-9]{3}"
            )
            if source in {"10musume", "1pondo", "pacopacomama", "caribbeancom", "heyzo"} and re.fullmatch(
                expected, number, re.IGNORECASE
            ):
                normalized.setdefault(number, {**scene, "source": source, "number": number})
        if not normalized:
            return 0, 0, 0, 0, []

        async with self._session() as session:
            await acquire_write_lock(session)
            formal_rows = await session.exec(
                select(func.upper(col(Metadata.number))).where(
                    func.upper(col(Metadata.number)).in_([number.upper() for number in normalized]),
                    col(Metadata.content_type) != ContentType.WESTERN,
                )
            )
            collected = {str(value) for value in formal_rows.all() if value}
            added = updated = already_listed = already_collected = 0
            replaced_paths: list[str] = []
            for number, scene in normalized.items():
                if number.upper() in collected:
                    already_collected += 1
                    continue
                source = str(scene["source"])
                current = (
                    await session.exec(
                        select(UncollectedStreamingScene).where(
                            col(UncollectedStreamingScene.number) == number,
                        )
                    )
                ).first()
                legacy_heyzo_number = (
                    f"HEYZO-{int(number.removeprefix('HEYZO-'))}"
                    if source == "heyzo" and number.startswith("HEYZO-")
                    else None
                )
                if current is None and legacy_heyzo_number and legacy_heyzo_number != number:
                    current = (
                        await session.exec(
                            select(UncollectedStreamingScene).where(
                                col(UncollectedStreamingScene.source) == source,
                                col(UncollectedStreamingScene.number) == legacy_heyzo_number,
                            )
                        )
                    ).first()
                incoming_path = scene.get("poster_path")
                if current is not None:
                    legacy_number = current.number != number
                    if legacy_number:
                        current.number = number
                        current.source = source
                        if current.poster_path and incoming_path and current.poster_path != incoming_path:
                            replaced_paths.append(current.poster_path)
                        if incoming_path:
                            current.poster_path = incoming_path
                        current.updated_at = datetime.now(UTC)
                        session.add(current)
                    already_listed += 1
                    if full_update:
                        current.source = source
                        current.delivery_date = str(scene.get("delivery_date") or "")
                        current.performers = list(scene.get("performers") or [])
                        if current.poster_path and incoming_path and current.poster_path != incoming_path:
                            replaced_paths.append(current.poster_path)
                        current.poster_path = incoming_path or current.poster_path
                        current.updated_at = datetime.now(UTC)
                        session.add(current)
                        updated += 1
                    else:
                        if current.poster_path is None and incoming_path:
                            current.source = source
                            current.poster_path = incoming_path
                            current.updated_at = datetime.now(UTC)
                            session.add(current)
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
        return added, updated, already_listed, already_collected, replaced_paths

    async def prune_collected_uncollected_streaming_scenes(self) -> tuple[int, list[str]]:
        async with self._session() as session:
            await acquire_write_lock(session)
            formal_numbers = (
                await session.exec(
                    select(func.upper(col(Metadata.number))).where(col(Metadata.content_type) != ContentType.WESTERN)
                )
            ).all()
            collected = {str(value) for value in formal_numbers if value}
            if not collected:
                return 0, []
            items = list(
                (
                    await session.exec(
                        select(UncollectedStreamingScene).where(
                            func.upper(col(UncollectedStreamingScene.number)).in_(collected)
                        )
                    )
                ).all()
            )
            paths = [item.poster_path for item in items if item.poster_path]
            for item in items:
                await session.delete(item)
            await session.commit()
            return len(items), paths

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
