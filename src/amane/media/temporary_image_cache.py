"""仅供一次 ThePornDB 手动检索使用的进程临时图片缓存。"""

from __future__ import annotations

import asyncio
import hashlib
import mimetypes
import shutil
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Protocol

import structlog

from ..net.egress import EgressPolicy
from .file_type import detect_media_type, is_image_mime


class ImageDownloader(Protocol):
    async def download(
        self,
        url: str,
        dest: Path,
        *,
        source: str,
        egress: EgressPolicy,
        max_bytes: int,
    ) -> bool: ...


logger = structlog.get_logger()
_MAX_IMAGE_BYTES = 32 * 1024 * 1024


class TemporaryImageCache:
    """图片只存在系统临时目录；新检索清空，进程退出时整体删除。"""

    def __init__(self, data_dir: Path | None = None) -> None:
        self._temporary_dir: tempfile.TemporaryDirectory[str] | None = None
        if data_dir is None:
            self._temporary_dir = tempfile.TemporaryDirectory(prefix="amane-theporndb-search-")
            self._root = Path(self._temporary_dir.name)
        else:
            # 用数据目录隔离不同 Amane 实例；固定路径使异常退出遗留的缓存也能在重启时清理.
            namespace = hashlib.sha256(str(data_dir.expanduser().resolve()).encode("utf-8")).hexdigest()[:16]
            self._root = Path(tempfile.gettempdir()) / "amane-theporndb-search" / namespace
            shutil.rmtree(self._root, ignore_errors=True)
            self._root.mkdir(parents=True, exist_ok=True)
        self._generation = 0
        self._active_dir = self._root / "0"
        self._lock = asyncio.Lock()

    async def begin_search(self) -> int:
        """开始一次新检索，立即使旧缓存失效并删除旧文件。"""
        async with self._lock:
            self._generation += 1
            for path in self._root.iterdir():
                if path.is_dir():
                    # Windows 可能仍有上一轮下载打开的临时文件；忽略占用项，由旧请求结束时收尾.
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    with suppress(OSError):
                        path.unlink(missing_ok=True)
            self._active_dir = self._root / str(self._generation)
            self._active_dir.mkdir(parents=True, exist_ok=True)
            return self._generation

    async def save_url(self, key: str, url: str, web_client: ImageDownloader, generation: int) -> bool:
        """下载并验证图片；旧检索的迟到响应不得写入新一轮缓存。"""
        generation_dir = self._root / str(generation)
        partial = generation_dir / f".{key}.part"
        try:
            downloaded = await web_client.download(
                url,
                partial,
                source="theporndb",
                egress=EgressPolicy(),
                max_bytes=_MAX_IMAGE_BYTES,
            )
            if not downloaded or not partial.is_file():
                return False

            media_type = detect_media_type(partial)
            if media_type is None or not is_image_mime(media_type):
                logger.warning("ThePornDB search image is not an image", url=url)
                return False

            extension = mimetypes.guess_extension(media_type) or ".img"
            destination = generation_dir / f"{key}{extension}"
            async with self._lock:
                if generation != self._generation:
                    return False
                partial.replace(destination)
            return True
        except Exception:
            logger.warning("ThePornDB search image download failed", url=url, exc_info=True)
            return False
        finally:
            partial.unlink(missing_ok=True)
            if generation != self._generation:
                shutil.rmtree(generation_dir, ignore_errors=True)

    def get(self, key: str) -> Path | None:
        """只按不透明缓存键读取当前检索已经下载的文件。"""
        active_dir = self._active_dir
        if not active_dir.is_dir():
            return None
        for path in active_dir.glob(f"{key}.*"):
            if path.is_file() and not path.name.startswith("."):
                return path
        return None

    def close(self) -> None:
        """服务关闭时清理整份进程临时缓存。"""
        if self._temporary_dir is not None:
            self._temporary_dir.cleanup()
        else:
            shutil.rmtree(self._root, ignore_errors=True)
