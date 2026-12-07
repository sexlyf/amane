"""Shared identity mappings for the 10mu+1pon+paco streaming sources."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..parsing.actor_name import normalize_actor_name
from .dmm_identity_store import IdentityMappingStore


class StreamingIdentityMappingStore(IdentityMappingStore):
    """One shared actor/TAG mapping namespace for all three streaming sites."""

    SOURCES = ("10musume", "1pondo", "pacopacomama")

    def __init__(self, data_dir: Path, source: str | None = None) -> None:
        # Keep accepting a source argument for callers during the transition, but
        # deliberately use one common file namespace.
        if source is not None and source not in self.SOURCES:
            raise ValueError(f"不支持的流媒体映射来源：{source}")
        super().__init__(data_dir, file_stem="streaming_uncollected")
        self._migrate_site_mappings()

    def _migrate_site_mappings(self) -> None:
        marker = self.directory / "streaming_shared_mapping_migration.json"
        with self._lock:
            if marker.exists():
                return

            data = self._read()
            conflicts = {
                "actors": self.list_conflicts("actors"),
                "tags": self.list_conflicts("tags"),
            }
            conflicted_actor_names = {
                side.get("name")
                for row in conflicts["actors"]
                for side in (row.get("old"), row.get("new"))
                if isinstance(side, dict) and isinstance(side.get("name"), str)
            }

            for source in self.SOURCES:
                for kind in ("actors", "tags"):
                    legacy_conflicts = self.directory / f"{source}_uncollected_{kind}_exceptions.json"
                    if not legacy_conflicts.exists():
                        continue
                    try:
                        rows = json.loads(legacy_conflicts.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError) as exc:
                        raise ValueError(f"{source} 旧映射冲突文件读取失败：{exc}") from exc
                    if isinstance(rows, list):
                        conflicts[kind].extend(row for row in rows if isinstance(row, dict))

            conflicted_actor_names = {
                side.get("name")
                for row in conflicts["actors"]
                for side in (row.get("old"), row.get("new"))
                if isinstance(side, dict) and isinstance(side.get("name"), str)
            }
            for name in conflicted_actor_names:
                data["actors"].pop(name, None)

            for source in self.SOURCES:
                legacy_file = self.directory / f"{source}_uncollected_mappings.json"
                if legacy_file.exists():
                    try:
                        legacy = json.loads(legacy_file.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError) as exc:
                        raise ValueError(f"{source} 旧映射文件读取失败：{exc}") from exc
                    if not isinstance(legacy, dict):
                        raise ValueError(f"{source} 旧映射文件格式错误")

                    legacy_actors = legacy.get("actors", {})
                    if isinstance(legacy_actors, dict):
                        for raw_name, raw_ids in legacy_actors.items():
                            name = normalize_actor_name(raw_name)
                            ids = self._ids(raw_ids)
                            if not name or not ids or name in conflicted_actor_names:
                                continue
                            current = self._ids(data["actors"].get(name))
                            combined = list(dict.fromkeys([*current, *ids]))
                            if len(combined) == 1:
                                data["actors"][name] = combined[0]
                            else:
                                data["actors"].pop(name, None)
                                conflicted_actor_names.add(name)
                                for index in range(1, len(combined)):
                                    conflicts["actors"].append({
                                        "reason": "name",
                                        "old": {"name": name, "id": combined[index - 1]},
                                        "new": {"name": name, "id": combined[index]},
                                    })

                    legacy_tags = legacy.get("tags", {})
                    if isinstance(legacy_tags, dict):
                        for raw_name, raw_ids in legacy_tags.items():
                            name = str(raw_name).strip()
                            ids = self._ids(raw_ids)
                            if name and ids:
                                data["tags"][name] = list(dict.fromkeys([
                                    *self._ids(data["tags"].get(name)),
                                    *ids,
                                ]))

            data["actors"] = dict(sorted(data["actors"].items(), key=lambda item: item[0].casefold()))
            data["tags"] = dict(sorted(data["tags"].items(), key=lambda item: item[0].casefold()))
            self._write_file(self.file, data)
            for kind in ("actors", "tags"):
                unique = []
                seen = set()
                for row in conflicts[kind]:
                    key = json.dumps(row, ensure_ascii=False, sort_keys=True)
                    if key not in seen:
                        seen.add(key)
                        unique.append(row)
                self._write_conflicts(kind, unique)
            self._write_file(marker, {"completed": True, "sources": list(self.SOURCES)})

    def get_actor_ids(self, name: str) -> list[str]:
        normalized = normalize_actor_name(name)
        with self._lock:
            value = self._read()["actors"].get(normalized)
        return self._ids(value) if value is not None else []

    def remember_actors(self, values: list[dict[str, Any]]) -> None:
        """Add unseen actor identities; differing IDs become explicit conflicts."""
        with self._lock:
            data = self._read()
            actors = data["actors"]
            conflicts = self.list_conflicts("actors")
            changed = False
            for item in values:
                raw_name, raw_id = item.get("name"), item.get("id")
                if not isinstance(raw_name, str) or raw_id is None:
                    continue
                name = normalize_actor_name(raw_name)
                identifier = str(raw_id).strip()
                if not name or not identifier.isdecimal():
                    continue
                if any(
                    isinstance(side, dict) and side.get("name") == name
                    for row in conflicts
                    for side in (row.get("old"), row.get("new"))
                ):
                    continue
                existing = actors.get(name)
                if existing is None:
                    actors[name] = identifier
                    changed = True
                    continue
                ids = self._ids(existing)
                if identifier in ids:
                    continue
                actors.pop(name, None)
                candidates = [{"name": name, "id": value} for value in [*ids, identifier]]
                for index in range(1, len(candidates)):
                    conflicts.append(
                        {"reason": "name", "old": candidates[index - 1], "new": candidates[index]}
                    )
                changed = True
            if changed:
                self._write_file(self.file, data)
                self._write_conflicts("actors", conflicts)

    def get_tag_ids(self, name: str) -> list[str]:
        with self._lock:
            value = self._read()["tags"].get(name.strip())
        return self._ids(value) if value is not None else []

    def remember_tags(self, names: list[str], identifier: str) -> None:
        """Accumulate TAG IDs in the shared mapping namespace."""
        value = str(identifier).strip()
        if not value.isdecimal():
            return
        with self._lock:
            data = self._read()
            tags = data["tags"]
            changed = False
            for raw_name in names:
                name = raw_name.strip()
                if not name:
                    continue
                ids = self._ids(tags.get(name))
                if value not in ids:
                    ids.append(value)
                    tags[name] = ids
                    changed = True
            if changed:
                self._write_file(self.file, data)
