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

    def remember_actors(self, actresses: list[dict[str, Any]]) -> None:
        """Record IDs observed in real DMM GraphQL content responses."""
        with self._lock:
            data = self._read()
            actors: dict[str, list[str]] = data["actors"]
            changed = False
            for item in actresses:
                name = item.get("name")
                identifier = item.get("id")
                if not isinstance(name, str) or not name.strip() or identifier is None:
                    continue
                name = normalize_actor_name(name)
                identifier = str(identifier).strip()
                if not identifier.isdecimal():
                    continue
                current = actors.get(name, [])
                if isinstance(current, str):
                    current = [current]
                if not isinstance(current, list):
                    current = []
                normalized = list(dict.fromkeys(str(value) for value in current if str(value)))
                if identifier not in normalized:
                    normalized.append(identifier)
                    actors[name] = normalized
                    changed = True
            if changed:
                self._write(data)

    def resolve_actor(self, name: str) -> str | None:
        normalized_name = normalize_actor_name(name)
        with self._lock:
            value = self._read()["actors"].get(normalized_name)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, list):
            identifiers = list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))
            if len(identifiers) == 1:
                return identifiers[0]
            if len(identifiers) > 1:
                raise ValueError(f"DMM 中存在多个同名演员身份，无法自动选择：{name}")
        return None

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
