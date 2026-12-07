"""Persistent identity mapping stores with independent file namespaces."""

from __future__ import annotations

import json
import os
import tempfile
from itertools import pairwise
from pathlib import Path
from typing import Any

from ..parsing.actor_name import normalize_actor_name
from .dmm_uncollected_store import DmmUncollectedMappingStore


class IdentityMappingStore:
    """Manage isolated actor/TAG identity mappings while preserving the JSON format."""

    def __init__(self, data_dir: Path, *, file_stem: str = "dmm_uncollected") -> None:
        self.directory = data_dir / "mappings"
        self.file_stem = file_stem
        self.directory.mkdir(parents=True, exist_ok=True)
        self.file = self.directory / f"{self.file_stem}_mappings.json"
        self._lock = DmmUncollectedMappingStore._lock
        if not self.file.exists():
            self._write_file(self.file, {"actors": {}, "tags": {}})
        for kind in ("actors", "tags"):
            conflict_file = self._conflict_file(kind)
            if not conflict_file.exists():
                self._write_file(conflict_file, [])
        self._migrate_ambiguous_actors()

    def _conflict_file(self, kind: str) -> Path:
        return self.directory / f"{self.file_stem}_{kind}_exceptions.json"

    @staticmethod
    def _write_file(path: Path, value: Any) -> None:
        fd, temporary = tempfile.mkstemp(prefix="dmm-identity-", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            Path(temporary).replace(path)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"DMM 未收录映射文件读取失败：{exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("actors"), dict) or not isinstance(data.get("tags"), dict):
            raise ValueError("DMM 未收录映射文件格式错误")
        return data

    @staticmethod
    def _ids(value: Any) -> list[str]:
        values = value if isinstance(value, list) else [value]
        return list(dict.fromkeys(str(item).strip() for item in values if item is not None and str(item).strip()))

    def remember_actor_identities(self, values: list[dict[str, Any]]) -> dict[str, Any]:
        """Incrementally add discovered actor IDs without overwriting local mappings.

        Exact name/ID pairs are idempotent. A name or ID collision is removed from
        the active map and quarantined for manual review instead of being guessed.
        """
        candidates: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for item in values:
            raw_name, raw_id = item.get("name"), item.get("id")
            if not isinstance(raw_name, str) or raw_id is None:
                continue
            name = normalize_actor_name(raw_name)
            identifier = str(raw_id).strip()
            pair = (name, identifier)
            if not name or not identifier.isdecimal() or pair in seen:
                continue
            seen.add(pair)
            candidates.append({"name": name, "id": identifier})

        if not candidates:
            return {"added": [], "conflicts": []}

        with self._lock:
            data = self._read()
            actors = data["actors"]
            conflicts = self.list_conflicts("actors")
            blocked_names = {
                side.get("name")
                for row in conflicts
                for side in (row.get("old"), row.get("new"))
                if isinstance(side, dict) and isinstance(side.get("name"), str)
            }
            blocked_ids = {
                str(side.get("id"))
                for row in conflicts
                for side in (row.get("old"), row.get("new"))
                if isinstance(side, dict) and side.get("id") is not None
            }
            added: list[str] = []
            new_conflicts: list[dict[str, Any]] = []
            changed = False

            for candidate in candidates:
                name, identifier = candidate["name"], candidate["id"]
                if name in blocked_names or identifier in blocked_ids:
                    continue

                existing_id = actors.get(name)
                existing_ids = self._ids(existing_id) if existing_id is not None else []
                existing_names_for_id = [
                    current_name
                    for current_name, current_id in actors.items()
                    if identifier in self._ids(current_id)
                ]
                if (
                    existing_ids == [identifier]
                    and existing_names_for_id == [name]
                ):
                    continue

                if existing_id is not None and existing_ids != [identifier]:
                    actors.pop(name, None)
                    if name in added:
                        added.remove(name)
                    old_id = existing_ids[0] if existing_ids else ""
                    new_conflicts.append(
                        {
                            "reason": "name",
                            "old": {"name": name, "id": old_id},
                            "new": candidate,
                        }
                    )
                    blocked_names.add(name)
                    blocked_ids.update(existing_ids)
                    changed = True

                if existing_names_for_id:
                    for existing_name in existing_names_for_id:
                        old_ids = self._ids(actors.pop(existing_name, None))
                        if not old_ids:
                            continue
                        if existing_name in added:
                            added.remove(existing_name)
                        old_id = identifier if identifier in old_ids else old_ids[0]
                        new_conflicts.append(
                            {
                                "reason": "id",
                                "old": {"name": existing_name, "id": old_id},
                                "new": candidate,
                            }
                        )
                        blocked_names.add(existing_name)
                        blocked_ids.update(old_ids)
                        changed = True
                    blocked_names.add(name)
                    blocked_ids.add(identifier)
                    continue

                if existing_id is not None:
                    blocked_names.add(name)
                    blocked_ids.update(existing_ids)
                    blocked_ids.add(identifier)
                    continue

                actors[name] = identifier
                added.append(name)
                changed = True

            if changed:
                data["actors"] = dict(sorted(actors.items(), key=lambda item: item[0].casefold()))
                self._write_file(self.file, data)
            if new_conflicts:
                self._write_conflicts("actors", conflicts + new_conflicts)
            return {"added": added, "conflicts": new_conflicts}

    def get_tag_ids(self, name: str) -> list[str]:
        """Return the mapped TAG IDs for an exact display name."""
        with self._lock:
            value = self._read()["tags"].get(name.strip())
        return self._ids(value) if value is not None else []

    def _migrate_ambiguous_actors(self) -> None:
        with self._lock:
            data = self._read()
            actors = data["actors"]
            conflicts = self.list_conflicts("actors")
            added = []
            changed = False
            for name, raw_ids in list(actors.items()):
                ids = self._ids(raw_ids)
                if len(ids) > 1:
                    actors.pop(name, None)
                    candidates = [{"name": name, "id": identifier} for identifier in ids]
                    for old, new in pairwise(candidates):
                        added.append({"reason": "name", "old": old, "new": new})
                    changed = True
                elif len(ids) == 1 and raw_ids != ids[0]:
                    actors[name] = ids[0]
                    changed = True

            id_owners: dict[str, list[str]] = {}
            for name, raw_id in actors.items():
                for identifier in self._ids(raw_id):
                    id_owners.setdefault(identifier, []).append(name)
            for identifier, names in id_owners.items():
                if len(names) < 2:
                    continue
                candidates = [{"name": name, "id": identifier} for name in names]
                for name in names:
                    actors.pop(name, None)
                for old, new in pairwise(candidates):
                    added.append({"reason": "id", "old": old, "new": new})
                changed = True

            if changed:
                data["actors"] = actors
                self._write_file(self.file, data)
            if added:
                self._write_conflicts("actors", conflicts + added)

    @staticmethod
    def _validate(kind: str, name: Any, ids: Any) -> dict[str, Any]:
        label = "演员名称" if kind == "actors" else "中文 TAG"
        normalized_name = str(name).strip() if name is not None else ""
        if kind == "actors":
            normalized_name = normalize_actor_name(normalized_name)
        if not normalized_name:
            raise ValueError(f"{label}不能为空")
        values = DmmIdentityMappingStore._ids(ids)
        if not values:
            raise ValueError("至少填写一个 ID")
        if kind == "actors" and len(values) != 1:
            raise ValueError("一个演员名称只能对应一个 ID")
        if any(not value.isdecimal() for value in values):
            raise ValueError("ID 必须为数字")
        return {"name": normalized_name, "ids": values}

    def list_entries(self, kind: str, search: str = "", limit: int = 30, offset: int = 0) -> dict[str, Any]:
        if kind not in {"actors", "tags"}:
            raise ValueError("映射类型无效")
        with self._lock:
            raw = self._read()[kind]
        entries: list[dict[str, Any]] = []
        for name, value in raw.items():
            ids = self._ids(value)
            if kind == "actors":
                entries.extend({"name": name, "id": identifier} for identifier in ids)
            else:
                entries.append({"name": name, "ids": ids})
        needle = (normalize_actor_name(search) if kind == "actors" else search.strip()).casefold()
        if needle:
            entries = [
                entry for entry in entries
                if needle in entry["name"].casefold()
                or any(needle in value for value in ([entry["id"]] if kind == "actors" else entry["ids"]))
            ]
        entries.sort(key=lambda item: item["name"].casefold())
        start = max(0, offset)
        return {"items": entries[start : start + max(1, min(limit, 200))], "total": len(entries)}

    def save(self, kind: str, name: str, ids: Any, original_name: str | None = None) -> dict[str, Any]:
        entry = self._validate(kind, name, ids)
        with self._lock:
            data = self._read()
            mappings = data[kind]
            old_name = original_name.strip() if original_name is not None else None
            if old_name is not None and old_name not in mappings:
                raise ValueError(f"待编辑的映射不存在：{old_name}")
            if entry["name"] in mappings and entry["name"] != old_name:
                raise ValueError(f"同名映射已存在：{entry['name']}")
            if kind == "actors":
                conflicts = self.list_conflicts("actors")
                blocked_names = {
                    side.get("name")
                    for row in conflicts
                    for side in (row.get("old"), row.get("new"))
                    if isinstance(side, dict)
                }
                blocked_ids = {
                    str(side.get("id"))
                    for row in conflicts
                    for side in (row.get("old"), row.get("new"))
                    if isinstance(side, dict) and side.get("id") is not None
                }
                identifier = entry["ids"][0]
                if entry["name"] in blocked_names or identifier in blocked_ids:
                    raise ValueError("演员名称或 ID 仍处于映射冲突复查中")
                duplicate_names = [
                    current_name
                    for current_name, current_value in mappings.items()
                    if current_name != old_name and identifier in self._ids(current_value)
                ]
                if duplicate_names:
                    raise ValueError(f"演员 ID 已映射到其他名称：{identifier}（{'、'.join(duplicate_names)}）")
            if old_name and old_name != entry["name"]:
                del mappings[old_name]
            mappings[entry["name"]] = entry["ids"] if kind == "tags" else entry["ids"][0]
            data[kind] = dict(sorted(mappings.items(), key=lambda item: item[0].casefold()))
            self._write_file(self.file, data)
        return {"name": entry["name"], "id": entry["ids"][0]} if kind == "actors" else entry

    def delete(self, kind: str, name: str, identifier: str | None = None) -> bool:
        with self._lock:
            data = self._read()
            mappings = data[kind]
            if name not in mappings:
                return False
            if kind == "actors" or identifier is None:
                del mappings[name]
            else:
                remaining = [value for value in self._ids(mappings[name]) if value != identifier]
                if remaining:
                    mappings[name] = remaining
                else:
                    del mappings[name]
            self._write_file(self.file, data)
            return True

    def list_conflicts(self, kind: str) -> list[dict[str, Any]]:
        try:
            data = json.loads(self._conflict_file(kind).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"映射冲突文件读取失败：{exc}") from exc
        if not isinstance(data, list):
            raise ValueError("映射冲突文件格式错误")
        return data

    def _write_conflicts(self, kind: str, conflicts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        normalized = []
        for index, item in enumerate(conflicts, 1):
            row = dict(item)
            row["group_id"] = index
            normalized.append(row)
        self._write_file(self._conflict_file(kind), normalized)
        return normalized

    def update_conflict(self, kind: str, group_id: int, side: str, entry: dict[str, Any] | None) -> list[dict[str, Any]]:
        if side not in {"old", "new"}:
            raise ValueError("冲突记录侧别无效")
        with self._lock:
            items = self.list_conflicts(kind)
            if group_id < 1 or group_id > len(items):
                raise ValueError("冲突组不存在")
            if entry is None:
                items[group_id - 1].pop(side, None)
                if not items[group_id - 1].get("old") and not items[group_id - 1].get("new"):
                    items.pop(group_id - 1)
            else:
                validated = self._validate(kind, entry.get("name"), entry.get("ids") if kind == "tags" else [entry.get("id")])
                items[group_id - 1][side] = validated
            return self._write_conflicts(kind, items)

    def save_conflict(self, kind: str, group_id: int, side: str, entry: dict[str, Any]) -> list[dict[str, Any]]:
        if side not in {"old", "new"}:
            raise ValueError("冲突记录侧别无效")
        validated = self._validate(kind, entry.get("name"), entry.get("ids") if kind == "tags" else [entry.get("id")])
        with self._lock:
            items = self.list_conflicts(kind)
            if group_id < 1 or group_id > len(items):
                raise ValueError("冲突组不存在")
            current_conflict = items[group_id - 1]
            if not isinstance(current_conflict.get(side), dict):
                raise ValueError("待保存的冲突记录不存在")
            mappings = self._read()[kind]
            conflict_names = {
                item.get("name")
                for item in (current_conflict.get("old"), current_conflict.get("new"))
                if isinstance(item, dict)
            }
            if kind == "actors":
                identifier = validated["ids"][0]
                other_conflicts = [item for index, item in enumerate(items) if index != group_id - 1]
                blocked_names = {
                    conflict_side.get("name")
                    for row in other_conflicts
                    for conflict_side in (row.get("old"), row.get("new"))
                    if isinstance(conflict_side, dict)
                }
                blocked_ids = {
                    str(conflict_side.get("id"))
                    for row in other_conflicts
                    for conflict_side in (row.get("old"), row.get("new"))
                    if isinstance(conflict_side, dict) and conflict_side.get("id") is not None
                }
                if validated["name"] in blocked_names or identifier in blocked_ids:
                    raise ValueError("演员名称或 ID 仍处于其他映射冲突复查中")
                existing_ids = self._ids(mappings.get(validated["name"]))
                if existing_ids and existing_ids != [identifier]:
                    raise ValueError(f"演员名称已映射到其他 ID：{validated['name']}")
                duplicate_names = [
                    current_name
                    for current_name, current_value in mappings.items()
                    if current_name != validated["name"] and identifier in self._ids(current_value)
                ]
                if duplicate_names:
                    raise ValueError(f"演员 ID 已映射到其他名称：{identifier}（{'、'.join(duplicate_names)}）")
            elif validated["name"] in mappings and validated["name"] not in conflict_names:
                raise ValueError(f"同名映射已存在：{validated['name']}")
            mappings[validated["name"]] = validated["ids"] if kind == "tags" else validated["ids"][0]
            data = self._read()
            data[kind] = mappings
            self._write_file(self.file, data)
            current_conflict.pop(side, None)
            if not current_conflict.get("old") and not current_conflict.get("new"):
                items.pop(group_id - 1)
            return self._write_conflicts(kind, items)

    def clear_conflicts(self, kind: str) -> None:
        with self._lock:
            self._write_conflicts(kind, [])

    def import_rows(self, kind: str, rows: list[tuple[Any, Any]], mode: str) -> dict[str, Any]:
        if mode not in {"merge", "replace"}:
            raise ValueError("导入模式无效")
        grouped: dict[str, list[dict[str, Any]]] = {}
        for name, raw_ids in rows:
            ids = [raw_ids] if kind == "actors" and not isinstance(raw_ids, list) else raw_ids
            entry = self._validate(kind, name, ids)
            candidate = (
                {"name": entry["name"], "id": entry["ids"][0]}
                if kind == "actors"
                else entry
            )
            grouped.setdefault(entry["name"], []).append(candidate)
        with self._lock:
            data = self._read()
            previous_conflicts = self.list_conflicts(kind)
            current = {} if mode == "replace" else data[kind]
            conflicts: list[dict[str, Any]] = []
            added: list[str] = []
            blocked_names = {
                side.get("name")
                for row in previous_conflicts
                for side in (row.get("old"), row.get("new"))
                if isinstance(side, dict)
            }
            blocked_ids = {
                str(side.get("id"))
                for row in previous_conflicts
                for side in (row.get("old"), row.get("new"))
                if isinstance(side, dict) and side.get("id") is not None
            }
            for name, incoming in grouped.items():
                if kind == "actors" and (
                    name in blocked_names or any(candidate["id"] in blocked_ids for candidate in incoming)
                ):
                    continue
                existing = current.get(name) if mode == "merge" else None
                candidates: list[dict[str, Any]] = []
                if existing is not None:
                    existing_ids = self._ids(existing)
                    if kind == "actors":
                        candidates.extend({"name": name, "id": value} for value in existing_ids)
                    else:
                        candidates.append({"name": name, "ids": existing_ids})
                candidates.extend(incoming)
                if kind == "actors":
                    # Exact name/ID pairs are duplicates, not conflicts. Only distinct
                    # IDs for one name are quarantined for manual review.
                    unique_candidates = {
                        (candidate["name"], candidate["id"]): candidate
                        for candidate in candidates
                    }
                    candidates = list(unique_candidates.values())
                    if len(candidates) > 1:
                        current.pop(name, None)
                        for old, new in pairwise(candidates):
                            conflicts.append({"reason": "name", "old": old, "new": new})
                    elif candidates:
                        current[name] = candidates[0]["id"]
                        if existing is None:
                            added.append(name)
                elif len(candidates) > 1:
                    # TAG import keeps its existing duplicate-name review behavior.
                    current.pop(name, None)
                    for old, new in pairwise(candidates):
                        conflicts.append({"reason": "name", "old": old, "new": new})
                else:
                    candidate = candidates[0]
                    current[name] = candidate["ids"]
                    added.append(name)
            if kind == "actors":
                id_owners: dict[str, list[str]] = {}
                for name, raw_id in current.items():
                    for identifier in self._ids(raw_id):
                        id_owners.setdefault(identifier, []).append(name)
                for identifier, names in id_owners.items():
                    if len(names) < 2:
                        continue
                    candidates = [{"name": name, "id": identifier} for name in names]
                    for name in names:
                        current.pop(name, None)
                        if name in added:
                            added.remove(name)
                    for old, new in pairwise(candidates):
                        conflicts.append({"reason": "id", "old": old, "new": new})

            data[kind] = current
            self._write_file(self.file, data)
            if conflicts:
                self._write_conflicts(kind, previous_conflicts + conflicts)
            return {"added": added, "conflicts": conflicts}

    def export_data(self, kind: str) -> dict[str, Any]:
        if kind not in {"actors", "tags"}:
            raise ValueError("映射类型无效")
        with self._lock:
            data = self._read()
        return {"actors": dict(sorted(data["actors"].items())), "tags": dict(sorted(data["tags"].items()))}


class DmmIdentityMappingStore(IdentityMappingStore):
    """DMM actor/TAG mappings, stored in their existing dedicated files."""

    def __init__(self, data_dir: Path) -> None:
        super().__init__(data_dir, file_stem="dmm_uncollected")


class AventertainmentsTagMappingStore(IdentityMappingStore):
    """AVEntertainments TAG mappings, isolated from DMM mapping data."""

    def __init__(self, data_dir: Path) -> None:
        super().__init__(data_dir, file_stem="aventertainments_uncollected")
