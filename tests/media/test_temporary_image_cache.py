import asyncio
from pathlib import Path

import pytest

from amane.media.temporary_image_cache import TemporaryImageCache
from amane.net.egress import EgressPolicy

PNG_DATA = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f"
    b"\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)


class FakeWebClient:
    async def download(self, url: str, dest: Path, *, source: str, egress: EgressPolicy, max_bytes: int) -> bool:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(PNG_DATA)
        return True


@pytest.mark.asyncio
async def test_cache_stores_only_validated_images_and_clears_on_new_search() -> None:
    cache = TemporaryImageCache()
    try:
        first_generation = await cache.begin_search()
        assert await cache.save_url("a" * 64, "https://example.com/a.png", FakeWebClient(), first_generation)
        first_path = cache.get("a" * 64)
        assert first_path is not None
        assert first_path.read_bytes() == PNG_DATA

        second_generation = await cache.begin_search()
        assert second_generation > first_generation
        assert cache.get("a" * 64) is None
    finally:
        cache.close()


@pytest.mark.asyncio
async def test_old_search_cannot_publish_after_new_search_started() -> None:
    cache = TemporaryImageCache()
    try:
        old_generation = await cache.begin_search()
        new_generation = await cache.begin_search()
        assert not await cache.save_url("b" * 64, "https://example.com/b.png", FakeWebClient(), old_generation)
        assert cache.get("b" * 64) is None
        assert new_generation > old_generation
    finally:
        cache.close()


@pytest.mark.asyncio
async def test_cache_rejects_non_image_downloads() -> None:
    class NonImageClient:
        async def download(self, url: str, dest: Path, *, source: str, egress: EgressPolicy, max_bytes: int) -> bool:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"not an image")
            return True

    cache = TemporaryImageCache()
    try:
        generation = await cache.begin_search()
        assert not await cache.save_url("c" * 64, "https://example.com/file", NonImageClient(), generation)
        assert cache.get("c" * 64) is None
    finally:
        cache.close()


@pytest.mark.asyncio
async def test_in_flight_old_download_cannot_publish_after_new_search() -> None:
    cache = TemporaryImageCache()
    started = asyncio.Event()
    release = asyncio.Event()
    key = "d" * 64

    class DelayedWebClient:
        async def download(self, url: str, dest: Path, *, source: str, egress: EgressPolicy, max_bytes: int) -> bool:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("wb") as file:
                file.write(PNG_DATA)
                started.set()
                await release.wait()
                file.write(PNG_DATA)
            return True

    try:
        old_generation = await cache.begin_search()
        old_directory = cache._root / str(old_generation)
        task = asyncio.create_task(
            cache.save_url(key, "https://example.com/old.png", DelayedWebClient(), old_generation)
        )
        await started.wait()

        new_generation = await cache.begin_search()
        assert new_generation > old_generation
        release.set()

        assert not await task
        assert cache.get(key) is None
        assert not old_directory.exists()
        assert cache._active_dir == cache._root / str(new_generation)
    finally:
        release.set()
        cache.close()


def test_close_removes_temporary_directory() -> None:
    cache = TemporaryImageCache()
    directory = cache._root
    assert directory.exists()
    cache.close()
    assert not directory.exists()


def test_startup_removes_cache_left_by_previous_process(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    first = TemporaryImageCache(data_dir)
    stale_file = first._root / "stale.png"
    stale_file.write_bytes(PNG_DATA)

    second = TemporaryImageCache(data_dir)
    try:
        assert second._root == first._root
        assert not stale_file.exists()
    finally:
        second.close()
