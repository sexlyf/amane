from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_
from sqlmodel import col, select

from ...parsing import ContentType
from ..models import Metadata, UncollectedDmmScene
from .base import RepositoryMixinBase, acquire_write_lock


def _normalize_dmm_number(value: str) -> str:
    normalized = value.strip().upper()
    match = re.fullmatch(r"([0-9]*[A-Z]+)-(\d+)", normalized)
    if match is None:
        return normalized
    prefix, digits = match.groups()
    return f"{prefix}-{digits.zfill(3)}"


def _dmm_number_variants(numbers: list[str]) -> set[str]:
    variants: set[str] = set()
    for number in numbers:
        normalized = _normalize_dmm_number(number)
        variants.add(normalized)
        match = re.fullmatch(r"([0-9]*[A-Z]+)-(\d+)", normalized)
        if match is not None:
            prefix, digits = match.groups()
            variants.add(f"{prefix}-{int(digits)}")
    return variants


def _matches_performer(item: UncollectedDmmScene, name: str) -> bool:
    needle = name.strip().casefold()
    if not needle:
        return True
    return any(isinstance(value, str) and value.strip().casefold() == needle for value in item.performers or [])


class UncollectedDmmScenesRepoMixin(RepositoryMixinBase):
    async def list_uncollected_dmm_scenes(
        self,
        *,
        offset: int,
        limit: int,
        query: str = "",
        performer: str | list[str] | None = None,
        number_prefix: str | list[str] | None = None,
    ) -> tuple[list[UncollectedDmmScene], int]:
        raw_performers = [performer] if isinstance(performer, str) else performer or []
        raw_prefixes = [number_prefix] if isinstance(number_prefix, str) else number_prefix or []
        performers = [value.strip() for value in raw_performers if value.strip()]
        number_prefixes = [value.strip().upper() for value in raw_prefixes if value.strip()]
        conditions = []
        if query.strip():
            normalized_query = query.strip().upper()
            number_column = func.upper(col(UncollectedDmmScene.number))
            if normalized_query[-1].isdigit():
                conditions.append(number_column == normalized_query)
            else:
                conditions.append(number_column.like(f"{normalized_query}%"))
        if number_prefixes:
            conditions.append(
                or_(
                    *(
                        col(UncollectedDmmScene.number).ilike(prefix + "-%")
                        for prefix in number_prefixes
                    )
                )
            )
        async with self._session() as session:
            stmt = select(UncollectedDmmScene)
            if conditions:
                stmt = stmt.where(*conditions)
            stmt = stmt.order_by(
                col(UncollectedDmmScene.delivery_date).desc(),
                col(UncollectedDmmScene.created_at).desc(),
                col(UncollectedDmmScene.id).asc(),
            )
            if performers:
                candidates = list((await session.exec(stmt)).all())
                matched = [
                    item
                    for item in candidates
                    if any(_matches_performer(item, name) for name in performers)
                ]
                return matched[offset : offset + limit], len(matched)
            count_stmt = select(func.count()).select_from(UncollectedDmmScene)
            if conditions:
                count_stmt = count_stmt.where(*conditions)
            total = int((await session.exec(count_stmt)).one())
            items = list((await session.exec(stmt.offset(offset).limit(limit))).all())
            return items, total

    async def list_uncollected_dmm_facets(self) -> tuple[list[str], list[str]]:
        async with self._session() as session:
            rows = (await session.exec(select(UncollectedDmmScene.performers))).all()
            numbers = (await session.exec(select(UncollectedDmmScene.number))).all()
        names: dict[str, str] = {}
        prefixes: dict[str, str] = {}
        for performers in rows:
            for name in performers or []:
                if isinstance(name, str) and name.strip():
                    names.setdefault(name.casefold(), name.strip())
        for number in numbers:
            if isinstance(number, str) and "-" in number:
                prefix = number.rsplit("-", 1)[0]
                prefixes.setdefault(prefix.casefold(), prefix)
        return sorted(names.values(), key=str.casefold), sorted(prefixes.values(), key=str.casefold)

    async def list_uncollected_dmm_numbers(self) -> set[str]:
        async with self._session() as session:
            rows = (await session.exec(select(UncollectedDmmScene.number))).all()
        return {str(value).upper() for value in rows if value}

    async def list_collected_dmm_numbers(self, numbers: list[str]) -> set[str]:
        variants = _dmm_number_variants(numbers)
        if not variants:
            return set()
        async with self._session() as session:
            rows = await session.exec(
                select(func.upper(col(Metadata.number))).where(
                    func.upper(col(Metadata.number)).in_(variants),
                    col(Metadata.content_type) != ContentType.WESTERN,
                )
            )
            return {str(value) for value in rows.all() if value}

    async def add_uncollected_dmm_scenes(
        self,
        scenes: list[dict[str, Any]],
        *,
        full_update: bool = False,
    ) -> tuple[int, int, int, int, list[str]]:
        normalized: dict[str, dict[str, Any]] = {}
        for scene in scenes:
            number = str(scene.get("number") or "").strip().upper()
            if number:
                normalized.setdefault(number, {**scene, "number": number})
        if not normalized:
            return 0, 0, 0, 0, []

        numbers = list(normalized)
        async with self._session() as session:
            await acquire_write_lock(session)
            existing_rows = await session.exec(
                select(UncollectedDmmScene).where(func.upper(col(UncollectedDmmScene.number)).in_(numbers))
            )
            existing = {item.number.upper(): item for item in existing_rows.all()}
            formal_rows = await session.exec(
                select(func.upper(col(Metadata.number))).where(
                    func.upper(col(Metadata.number)).in_(_dmm_number_variants(numbers)),
                    col(Metadata.content_type) != ContentType.WESTERN,
                )
            )
            collected = {str(value) for value in formal_rows.all() if value}

            added = updated = already_listed = already_collected = 0
            replaced_paths: list[str] = []
            for number, scene in normalized.items():
                if number in collected:
                    already_collected += 1
                    continue
                current = existing.get(number)
                if current is not None:
                    if not full_update:
                        incoming_path = scene.get("poster_path")
                        if current.poster_path is None and incoming_path:
                            current.poster_path = incoming_path
                            current.updated_at = datetime.now(UTC)
                            session.add(current)
                        already_listed += 1
                        continue
                    incoming_path = scene.get("poster_path")
                    if current.poster_path and current.poster_path != incoming_path:
                        replaced_paths.append(current.poster_path)
                    current.delivery_date = str(scene.get("delivery_date") or "")
                    current.performers = list(scene.get("performers") or [])
                    current.poster_path = incoming_path
                    current.updated_at = datetime.now(UTC)
                    session.add(current)
                    updated += 1
                else:
                    session.add(
                        UncollectedDmmScene(
                            number=number,
                            delivery_date=str(scene.get("delivery_date") or ""),
                            performers=list(scene.get("performers") or []),
                            poster_path=scene.get("poster_path"),
                        )
                    )
                    added += 1
            await session.commit()
            return added, updated, already_listed, already_collected, replaced_paths

    async def delete_uncollected_dmm_scene(self, number: str) -> tuple[bool, str | None]:
        normalized = number.strip().upper()
        async with self._session() as session:
            item = (
                await session.exec(
                    select(UncollectedDmmScene).where(func.upper(col(UncollectedDmmScene.number)) == normalized)
                )
            ).first()
            if item is None:
                return False, None
            poster_path = item.poster_path
            await session.delete(item)
            await session.commit()
            return True, poster_path

    async def prune_collected_uncollected_dmm_scenes(self) -> tuple[int, list[str]]:
        async with self._session() as session:
            await acquire_write_lock(session)
            formal_numbers = (await session.exec(select(Metadata.number).where(col(Metadata.content_type) != ContentType.WESTERN))).all()
            variants = _dmm_number_variants([str(value) for value in formal_numbers if value])
            if not variants:
                return 0, []
            items = list((await session.exec(
                select(UncollectedDmmScene).where(
                    func.upper(col(UncollectedDmmScene.number)).in_(variants)
                )
            )).all())
            paths = [item.poster_path for item in items if item.poster_path]
            for item in items:
                await session.delete(item)
            await session.commit()
            return len(items), paths
