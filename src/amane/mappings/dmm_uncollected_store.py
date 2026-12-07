"""DMM uncollected-scene actor and TAG ID mappings."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from ..parsing.actor_name import normalize_actor_name


class DmmUncollectedMappingStore:
    """Persist exact DMM actress IDs and user-maintained Chinese TAG mappings."""

    _lock = threading.RLock()

    def __init__(self, data_dir: Path) -> None:
        self.directory = data_dir / "mappings"
        self.directory.mkdir(parents=True, exist_ok=True)
        self.file = self.directory / "dmm_uncollected_mappings.json"
        if not self.file.exists():
            self._write({"actors": {}, "tags": {}})

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"DMM 未收录映射文件读取失败：{exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("DMM 未收录映射文件格式错误")
        actors = data.get("actors")
        tags = data.get("tags")
        if not isinstance(actors, dict) or not isinstance(tags, dict):
            raise ValueError("DMM 未收录映射文件缺少 actors/tags 对象")
        return {"actors": actors, "tags": tags}

    def _write(self, data: dict[str, Any]) -> None:
        fd, temporary = tempfile.mkstemp(prefix="dmm-uncollected-", suffix=".tmp", dir=self.directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            Path(temporary).replace(self.file)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def remember_actors(self, actresses: list[dict[str, Any]]) -> dict[str, Any]:
        """Persist DMM actor identities using the dedicated conflict-aware mapping store."""
        from .dmm_identity_store import DmmIdentityMappingStore

        return DmmIdentityMappingStore(self.directory.parent).remember_actor_identities(actresses)

    def resolve_actor(self, name: str) -> str | None:
        normalized_name = normalize_actor_name(name)
        from .dmm_identity_store import DmmIdentityMappingStore

        identity_store = DmmIdentityMappingStore(self.directory.parent)
        with self._lock:
            conflicts = identity_store.list_conflicts("actors")
            conflict_sides = [
                side
                for row in conflicts
                for side in (row.get("old"), row.get("new"))
                if isinstance(side, dict)
            ]
            if any(side.get("name") == normalized_name for side in conflict_sides):
                raise ValueError(f"DMM 中存在多个同名演员身份，需先复查映射冲突：{name}")
            value = self._read()["actors"].get(normalized_name)
            if isinstance(value, str) and value.strip():
                identifier = value.strip()
            elif isinstance(value, list):
                identifiers = list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))
                if len(identifiers) > 1:
                    raise ValueError(f"DMM 中存在多个同名演员身份，无法自动选择：{name}")
                identifier = identifiers[0] if identifiers else ""
            else:
                identifier = ""
            if identifier and any(str(side.get("id")) == identifier for side in conflict_sides if side.get("id") is not None):
                raise ValueError(f"DMM 演员 ID 仍处于映射冲突复查中，需先处理冲突：{name}")
            return identifier or None

    def list_tags(self) -> list[dict[str, Any]]:
        with self._lock:
            tags = self._read()["tags"]
        return [
            {"name": name, "ids": list(ids)}
            for name, raw_ids in sorted(tags.items(), key=lambda item: item[0].casefold())
            if isinstance(name, str)
            for ids in [raw_ids if isinstance(raw_ids, list) else [raw_ids]]
        ]

    def get_tag_ids(self, name: str) -> list[str] | None:
        with self._lock:
            value = self._read()["tags"].get(name.strip())
        if value is None:
            return None
        values = value if isinstance(value, list) else [value]
        return list(dict.fromkeys(str(item).strip() for item in values if str(item).strip()))

    def save_tag(self, name: str, identifiers: list[str], original_name: str | None = None) -> None:
        name = name.strip()
        ids = list(dict.fromkeys(str(value).strip() for value in identifiers if str(value).strip()))
        if not name:
            raise ValueError("中文 TAG 不能为空")
        if not ids:
            raise ValueError("至少填写一个 DMM TAG ID")
        if any(not value.isdecimal() for value in ids):
            raise ValueError("DMM TAG ID 必须为数字")
        with self._lock:
            data = self._read()
            if original_name is not None:
                original_name = original_name.strip()
                if original_name not in data["tags"]:
                    raise ValueError(f"待编辑的中文 TAG 不存在：{original_name}")
                if name != original_name and name in data["tags"]:
                    raise ValueError(f"中文 TAG 已存在：{name}")
                if name != original_name:
                    del data["tags"][original_name]
            elif name in data["tags"]:
                raise ValueError(f"中文 TAG 已存在：{name}")
            data["tags"][name] = ids
            self._write(data)

    def delete_tag(self, name: str) -> bool:
        with self._lock:
            data = self._read()
            if name not in data["tags"]:
                return False
            del data["tags"][name]
            self._write(data)
            return True
