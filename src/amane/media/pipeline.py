"""刮削期按 ``download_resources`` 下载 / 裁剪 / 就地超分, 返回应写入 metadata 的 URL.

与整理到媒体库路径无关. 任一步失败不抛, 仅降级.
"""

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import structlog

from ..config import DownloadableResource
from ..parsing import ContentType
from ..sr import get_preset_meta, run_SR
from .images import (
    CropRotation,
    crop_box,
    crop_poster,
    face_crop_left,
    format_crop_box_args,
    needs_upscale,
    probe_oriented_size,
    probe_size,
    rotated_size,
    should_crop_poster,
    validate_crop_box,
)
from .resource_store import RESOURCE_URL_PREFIX, unscaled_size

if TYPE_CHECKING:
    from ..config import HotSettings, SrConfig
    from ..db.models import Resource
    from ..net.http import WebClient
    from .resource_store import ResourceStore

logger = structlog.get_logger()


@dataclass
class MaterializedImages:
    # fanart 不是 metadata 字段 (整理时按 JAV 约定取 thumb), 不在此返回.

    poster_urls: list[str]
    cover_urls: list[str]
    trailer_urls: list[str]


def _internal_url(store: ResourceStore, locator_url: str) -> str:
    return f"{RESOURCE_URL_PREFIX}/{store.url_hash(locator_url)}"


def _success_first(urls: list[str], succeeded: set[str], preferred: str | None = None) -> list[str]:
    # preferred 是阈值比较选中的首张够高海报; 其余成功者保序前置, 失败者保序置于尾部.
    first = [preferred] if preferred is not None and preferred in succeeded else []
    return first + [u for u in urls if u in succeeded and u not in first] + [u for u in urls if u not in succeeded]


def sr_args_dict(cfg: SrConfig) -> dict:
    pm = get_preset_meta(cfg.preset)
    return {"preset": cfg.preset, "tool": pm.tool, "model": pm.model, "scale": pm.scale}


async def _maybe_upscale(
    store: ResourceStore,
    resource: Resource,
    config: HotSettings,
    data_dir: Path,
) -> None:
    if not config.sr.enabled:
        return
    full = store.full_path(resource)
    size = probe_size(full)
    file_bytes = full.stat().st_size if full.exists() else 0
    if not needs_upscale(
        size,
        file_bytes,
        max_dim_threshold=config.sr.max_dim_threshold,
        max_bytes_threshold=config.sr.max_bytes_threshold,
    ):
        return

    async def producer(src: Path, out: Path) -> bool:
        result = await run_SR(src, out, config.sr, data_dir)
        return result.success

    await store.upscale_in_place(resource, sr_args_dict(config.sr), producer)


async def _unscaled_size(store: ResourceStore, locator: str | None, local: Path | None) -> tuple[int, int] | None:
    """取判裁切用的超分前尺寸; 无资源记录时回退到直接测量文件."""
    if locator is None or local is None:
        return None
    resource = await store.get_by_url(locator)
    return unscaled_size(resource, local) if resource is not None else probe_size(local)


async def materialize_images(
    poster_urls: list[str],
    cover_urls: list[str],
    trailer_urls: list[str],
    store: ResourceStore,
    client: WebClient,
    config: HotSettings,
    data_dir: Path,
    *,
    content_type: ContentType | None = None,
    extrafanart_urls: dict[str, list[str]] | None = None,
    image_sources: dict[str, str] | None = None,
    force_crop_poster: bool = False,
    preserve_cover_resource: bool = False,
    scrape_route: str | None = None,
) -> MaterializedImages:
    """仅下载集合内的类型; 未选中的图片类型保留聚合 URL.

    预告片是例外: 未启用预告片下载时, 同时清空其 URL, 避免下游仍显示播放入口.
    死 URL 保序置于尾部, 供来源恢复后重试.
    extrafanart 仅下载到 Resource, 站点分组结构不重排.
    """
    kinds = set(config.scraping.download_resources)
    image_sources = image_sources or {}
    face_crop_config = config.scraping.poster_face_crop
    # 无码流媒体路由在元数据层按 WESTERN 处理, 但明确启用的人脸来源仍允许从封面强制生成海报.
    face_streaming_candidate = (
        scrape_route == "uncensored_streaming"
        and config.scraping.crop_poster
        and face_crop_config.enabled
        and any(image_sources.get(url) in face_crop_config.sources for url in cover_urls)
    )
    # 其他情况严格沿用旧版裁剪开关和 WESTERN 排除规则.
    can_crop_poster = (
        content_type != ContentType.WESTERN and (config.scraping.crop_poster or force_crop_poster)
    ) or face_streaming_candidate

    # 下载封面资源.
    cover_ok: set[str] = set()
    cover_local: Path | None = None
    cover_src: str | None = None
    if DownloadableResource.thumb in kinds and not preserve_cover_resource:
        for url in cover_urls:
            local = await store.acquire(url, client, source=image_sources.get(url))
            if local:
                cover_ok.add(url)
                if cover_local is None:
                    cover_local, cover_src = local, url
                    res = await store.get_by_url(url)
                    if res and not preserve_cover_resource:
                        await _maybe_upscale(store, res, config, data_dir)

    # 下载来源海报; 是否下载与是否裁剪相互独立.
    poster_ok: set[str] = set()
    poster_candidate_local: Path | None = None
    poster_winner: str | None = None
    result_poster_urls = list(poster_urls)
    download_poster = DownloadableResource.poster in kinds or force_crop_poster

    if download_poster:
        for url in poster_urls:
            local = await store.acquire(url, client, source=image_sources.get(url))
            if local:
                poster_ok.add(url)
                if poster_candidate_local is None:
                    poster_candidate_local = local
                    poster_winner = url

    # 裁剪需要封面本地文件; 即使未启用封面下载, 也为裁剪获取封面.
    if can_crop_poster and cover_local is None and cover_urls:
        for url in cover_urls:
            local = (
                await store.cached_path(url)
                if preserve_cover_resource
                else await store.acquire(url, client, source=image_sources.get(url))
            )
            if local:
                cover_local, cover_src = local, url
                break

    cover_size = await _unscaled_size(store, cover_src, cover_local)
    first_poster_url = next((url for url in poster_urls if url in poster_ok), None)
    cand_size = await _unscaled_size(store, first_poster_url, poster_candidate_local)

    face_crop_enabled = (
        config.scraping.crop_poster
        and face_crop_config.enabled
        and scrape_route == "uncensored_streaming"
        and cover_src is not None
        and image_sources.get(cover_src) in face_crop_config.sources
        and (content_type != ContentType.WESTERN or scrape_route == "uncensored_streaming")
    )
    # 流媒体的 WESTERN 图片流程仅允许实际封面来源命中开关时覆盖原本不裁切规则.
    if content_type == ContentType.WESTERN and scrape_route == "uncensored_streaming":
        can_crop_poster = face_crop_enabled

    # 字段优先级只决定尝试顺序, 不保证首位候选就是够高的海报.
    # 普通裁切模式逐张比较超分前尺寸, 取第一张达到跳过阈值的候选; 人脸模式仍强制裁切.
    if can_crop_poster and not face_crop_enabled and cover_size is not None and cover_size[1] > 0:
        first_winner, first_local, first_size = poster_winner, poster_candidate_local, cand_size
        for url in poster_urls:
            if url not in poster_ok:
                continue
            resource = await store.get_by_url(url)
            if resource is None:
                continue
            local = store.full_path(resource)
            size = unscaled_size(resource, local)
            if size is not None and size[1] / cover_size[1] >= config.scraping.poster_crop_skip_ratio:
                poster_winner, poster_candidate_local, cand_size = url, local, size
                break
        else:
            poster_winner, poster_candidate_local, cand_size = first_winner, first_local, first_size
    should_crop = face_crop_enabled or should_crop_poster(
        cover_size, cand_size, skip_ratio=config.scraping.poster_crop_skip_ratio
    )

    if can_crop_poster and should_crop and cover_local:
        # 人脸模式统一使用无码比例; 普通模式保留有码/无码各自的原有比例.
        ratio = (
            config.scraping.uncensored_poster_ratio
            if face_crop_enabled or content_type == ContentType.UNCENSORED
            else config.scraping.poster_ratio
        )
        crop_left: int | None = None
        args = f"{ratio:.4f}"
        if face_crop_enabled:
            crop_left, position = await asyncio.to_thread(face_crop_left, cover_local, ratio)
            # 定位结果纳入派生键, 人脸检测失败的居中回退不会复用到人脸裁剪结果.
            args = f"{ratio:.4f}:face:{position}:{crop_left}"
        local_cover = cover_local

        async def crop_producer(dest: Path) -> bool:
            return crop_poster(
                local_cover,
                dest,
                poster_ratio=ratio,
                jpeg_quality=config.scraping.jpeg_quality,
                left=crop_left,
            )

        crop_res = await store.acquire_derived(cover_src or "", "crop", args, crop_producer)
        if crop_res:
            await _maybe_upscale(store, crop_res, config, data_dir)
            # 裁剪结果只覆盖海报 URL, 不改动原海报 URL.
            result_poster_urls = [_internal_url(store, crop_res.url)]
        elif download_poster:
            result_poster_urls = _success_first(poster_urls, poster_ok, preferred=poster_winner)
    elif download_poster:
        result_poster_urls = _success_first(poster_urls, poster_ok, preferred=poster_winner)
        if poster_winner is not None:
            res = await store.get_by_url(poster_winner)
            if res:
                await _maybe_upscale(store, res, config, data_dir)

    # 下载预告片.
    trailer_ok: set[str] = set()
    if DownloadableResource.trailer in kinds:
        for url in trailer_urls:
            local = await store.acquire(url, client, source=image_sources.get(url))
            if local:
                trailer_ok.add(url)

    # 下载剧照: 按站点优先级, 有结果即停.
    if DownloadableResource.extrafanart in kinds and extrafanart_urls:
        priority = list(extrafanart_urls.keys())
        await store.acquire_extrafanart(extrafanart_urls, priority, client)

    out = MaterializedImages(
        poster_urls=result_poster_urls,
        cover_urls=_success_first(cover_urls, cover_ok),
        trailer_urls=(_success_first(trailer_urls, trailer_ok) if DownloadableResource.trailer in kinds else []),
    )
    logger.debug(
        "images materialized",
        kinds=sorted(kinds),
        poster=out.poster_urls[:1],
        cover=out.cover_urls[:1],
        trailer=out.trailer_urls[:1],
    )
    return out


async def manual_crop_image(
    source_url: str,
    box: tuple[int, int, int, int],
    store: ResourceStore,
    client: WebClient,
    config: HotSettings,
    data_dir: Path,
    *,
    subject: str,
    rotation: CropRotation = 0,
    source_name: str | None = None,
) -> str:
    """手动裁切源图, 返回内部 URL. 源可为外部 http(s) 或 ``/api/resources/{hash}``.

    先按 EXIF 转正、再顺时针旋转 ``rotation``, 之后按 ``box`` 裁切; 失败抛 ``ValueError``
    (消息可直接作 API detail); ``subject`` 组装提示文案 (如「封面图」「头像」).
    """
    source = await store.resolve_source(source_url, client, source=source_name)
    if source is None:
        raise ValueError(f"无法获取{subject}")

    size = probe_oriented_size(source.path)
    if size is None:
        raise ValueError(f"{subject}无法读取")
    if not validate_crop_box(box, rotated_size(size, rotation)):
        raise ValueError("裁切区域无效")

    args = format_crop_box_args(*box, rotation=rotation)
    jpeg_quality = config.scraping.jpeg_quality

    async def producer(dest: Path) -> bool:
        return crop_box(source.path, dest, box, rotation=rotation, jpeg_quality=jpeg_quality)

    crop_res = await store.acquire_derived(source.locator, "crop", args, producer)
    if crop_res is None:
        raise ValueError("裁切失败")

    await _maybe_upscale(store, crop_res, config, data_dir)
    return _internal_url(store, crop_res.url)
