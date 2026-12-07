"""Per-site identity mappings for the combined 10mu+1pon+paco UI."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..parsing.actor_name import normalize_actor_name
from .dmm_identity_store import IdentityMappingStore


class StreamingIdentityMappingStore(IdentityMappingStore):
    """One isolated actor/TAG mapping namespace for exactly one streaming site."""

    def __init__(self, data_dir: Path, source: str) -> None:
        if source not in {"10musume", "1pondo", "pacopacomama"}:
            raise ValueError(f"不支持的流媒体映射来源：{source}")
        self.source = source
        super().__init__(data_dir, file_stem=f"{source}_uncollected")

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
        """Accumulate the selected source's TAG ID without touching other sites."""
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
