"""收集 ResourceStore 的全部持久引用，供清理与档案删除复用。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .resource_store import internal_url_hash

if TYPE_CHECKING:
    from ..db.repository import Repository
    from .resource_store import ResourceStore


def _add_resource_ref(url: str, live_urls: set[str], live_hashes: set[str]) -> None:
    if not url:
        return
    url_hash = internal_url_hash(url)
    if url_hash is not None:
        live_hashes.add(url_hash)
    else:
        live_urls.add(url)


async def collect_live_resource_refs(repo: Repository) -> tuple[set[str], set[str]]:
    """收集 Metadata、Actor 与未收录作品仍在使用的 Resource locator。"""
    live_urls: set[str] = set()
    live_hashes: set[str] = set()
    offset = 0
    page = 500
    while True:
        batch, _total = await repo.list_metadata(offset=offset, limit=page)
        if not batch:
            break
        for meta in batch:
            for url in (
                *meta.poster_urls,
                *meta.cover_urls,
                *meta.trailer_urls,
                *meta.original_poster_urls,
                *meta.original_cover_urls,
            ):
                _add_resource_ref(url, live_urls, live_hashes)
            for site_urls in meta.extrafanart_urls.values():
                for url in site_urls:
                    _add_resource_ref(url, live_urls, live_hashes)
        offset += len(batch)
        if len(batch) < page:
            break

    offset = 0
    while True:
        actors = await repo.list_actors(offset=offset, limit=page)
        if not actors:
            break
        for actor in actors:
            for url in actor.image_urls or []:
                _add_resource_ref(url, live_urls, live_hashes)
        offset += len(actors)
        if len(actors) < page:
            break

    for url in await repo.list_uncollected_scene_image_urls():
        _add_resource_ref(url, live_urls, live_hashes)
    return live_urls, live_hashes


async def invalidate_removed_resource_urls(
    urls: list[str],
    repo: Repository,
    resource_store: ResourceStore,
) -> None:
    """清理已删除档案的封面；仍被其它记录引用的共享资源继续保留."""
    candidates = {url for url in urls if url}
    if not candidates:
        return
    live_urls, live_hashes = await collect_live_resource_refs(repo)
    for url in candidates:
        await resource_store.invalidate_if_unreferenced(url, live_urls, live_hashes)
