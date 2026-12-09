from __future__ import annotations

import asyncio
import hashlib
import json
import mimetypes
import re
import uuid
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from parsel import Selector
from pydantic import BaseModel, Field

from ...enums import ActorGender
from ...mappings.dmm_identity_store import AventertainmentsTagMappingStore
from ...parsing.number_mapping import map_uncollected_number
from ..deps import RepoDep, RuntimeDep

router = APIRouter(prefix="/uncollected-aventertainments", tags=["uncollected-aventertainments"])

_BASE_URL = "https://www.aventertainments.com"
_IMAGE_HOSTS = {"imgs02.aventertainments.com", "www.aventertainments.com"}
_IGNORED_ACTORS = re.compile(r"^(?:総勢\s*\d+\s*名\s*)+$", re.IGNORECASE)


class AventertainmentsBuildRequest(BaseModel):
    performer: str = Field(default="", max_length=200)
    tag: str = Field(default="", max_length=200)
    build_mode: Literal["incremental", "full"] = "incremental"


class AventertainmentsPerformerResponse(BaseModel):
    name: str
    gender: Literal["female", "transgender_female", "male", "unknown"]
    actor_id: int | None = None


class AventertainmentsSceneResponse(BaseModel):
    id: int
    number: str
    performers: list[AventertainmentsPerformerResponse]
    poster_url: str | None
    created_at: str


class AventertainmentsSceneListResponse(BaseModel):
    items: list[AventertainmentsSceneResponse]
    total: int
    page: int
    per_page: int


def _mapping_store(runtime: RuntimeDep) -> AventertainmentsTagMappingStore:
    return AventertainmentsTagMappingStore(runtime.config.cold.data_dir)


def _total_pages(text: str) -> int:
    html = Selector(text=text)
    page_values: list[int] = []
    for href in html.xpath(
        '//*[contains(concat(" ", normalize-space(@class), " "), " pagination-rev ")]'
        '//*[contains(concat(" ", normalize-space(@class), " "), " pagination ")]//a[@href]/@href'
    ).getall():
        values = parse_qs(urlparse(href).query).get("page") or []
        page_values.extend(int(value) for value in values if value.isdecimal() and int(value) > 0)

    # AVEntertainments exposes the actual last page in JumpPage's upper-bound check,
    # while its visible pagination links may contain an ellipsis.
    for script in html.xpath("//script/text()").getall():
        match = re.search(
            r"parseInt\s*\(\s*TextValue\.value\s*\)\s*>\s*(\d+)",
            script,
            re.IGNORECASE,
        )
        if match:
            page_values.append(int(match.group(1)))

    return max([1, *page_values])


def _actors_from_product_title(value: str) -> list[str]:
    parts = re.split(r"\s*[:：]\s*", " ".join(value.split()))
    if len(parts) < 2:
        return []
    actors: list[str] = []
    for raw_name in re.split(r"[,，、/／;；]+", parts[-1]):
        name = raw_name.strip()
        if not name or _IGNORED_ACTORS.fullmatch(name):
            continue
        if name not in actors:
            actors.append(name)
    return actors


def _product_cards(text: str, page_url: str) -> dict[str, dict[str, Any]]:
    html = Selector(text=text)
    results: dict[str, dict[str, Any]] = {}
    cards = html.xpath('//*[contains(concat(" ", normalize-space(@class), " "), " single-slider-product ")]')
    for card in cards:
        raw_image = card.xpath(
            './/*[contains(concat(" ", normalize-space(@class), " "), " single-slider-product__image ")]//img[@src][1]/@src'
        ).get()
        if not raw_image:
            raw_image = card.xpath(".//img[@src][1]/@src").get()
        if not isinstance(raw_image, str) or not raw_image.strip():
            continue

        image_url = urljoin(page_url, raw_image.strip())
        image_stem = Path(urlparse(image_url).path).stem
        if not image_stem.upper().startswith("DVD1"):
            continue
        source_number = image_stem[4:].strip()
        if not source_number:
            continue
        number = source_number.strip().upper()
        if not number:
            continue

        title = " ".join(
            value.strip()
            for value in card.xpath(
                './/*[contains(concat(" ", normalize-space(@class), " "), " product-title ")]//text()'
            ).getall()
            if value.strip()
        )
        actors = _actors_from_product_title(title)
        poster_url = image_url
        parsed = urlparse(poster_url)
        if parsed.scheme not in {"http", "https"} or parsed.hostname not in _IMAGE_HOSTS:
            poster_url = None

        current = results.get(number)
        if current is None:
            results[number] = {"number": number, "performers": actors, "poster_url": poster_url}
            continue
        current["performers"] = list(dict.fromkeys([*current["performers"], *actors]))
        if not current.get("poster_url") and poster_url:
            current["poster_url"] = poster_url
    return results


async def _fetch_result_pages(
    runtime: RuntimeDep,
    params: dict[str, str],
) -> dict[str, dict[str, Any]]:
    headers = {
        "Referer": f"{_BASE_URL}/",
        "User-Agent": "Mozilla/5.0",
        "Accept-Language": "ja-JP,ja;q=0.9",
    }
    path = params["_path"]
    query_params = {key: value for key, value in params.items() if key != "_path"}
    first_url = f"{_BASE_URL}{path}?{urlencode({**query_params, 'page': '1'})}"
    try:
        first_response = await runtime.web_client.request(
            "GET",
            first_url,
            headers=headers,
            source="aventertainments",
        )
    except Exception as exc:
        if getattr(exc, "http_status", None) == 404:
            return {}
        raise HTTPException(502, detail=f"AVEntertainments 检索请求失败：{exc}") from exc

    first_html = first_response.text
    total_pages = _total_pages(first_html)
    results: dict[str, dict[str, Any]] = {}

    def collect_page(page_html: str, url: str) -> None:
        for number, item in _product_cards(page_html, url).items():
            current = results.get(number)
            if current is None:
                results[number] = item
            else:
                current["performers"] = list(dict.fromkeys([*current["performers"], *item["performers"]]))
                if not current.get("poster_url"):
                    current["poster_url"] = item.get("poster_url")

    collect_page(first_html, first_url)
    for page_number in range(2, total_pages + 1):
        url = f"{_BASE_URL}{path}?{urlencode({**query_params, 'page': str(page_number)})}"
        try:
            response = await runtime.web_client.request(
                "GET",
                url,
                headers=headers,
                source="aventertainments",
            )
        except Exception as exc:
            if getattr(exc, "http_status", None) == 404:
                raise HTTPException(
                    502,
                    detail=f"AVEntertainments 第 {page_number} 页无法访问，分页采集未完成",
                ) from exc
            raise HTTPException(502, detail=f"AVEntertainments 检索请求失败：{exc}") from exc
        collect_page(response.text, url)

    # 先按源站原始番号完成跨页去重，再统一转换为本地番号并二次去重。
    mapped_results: dict[str, dict[str, Any]] = {}
    for source_number, scene in results.items():
        number = (
            map_uncollected_number(
                source_number,
                runtime.config.hot.scraping.uncollected_number_mapping_rules,
            )
            .strip()
            .upper()
        )
        if not number:
            continue
        current = mapped_results.get(number)
        if current is None:
            mapped_results[number] = {**scene, "number": number}
            continue
        current["performers"] = list(dict.fromkeys([*current.get("performers", []), *scene.get("performers", [])]))
        if not current.get("poster_url") and scene.get("poster_url"):
            current["poster_url"] = scene["poster_url"]
    return mapped_results


async def _search_aventertainments(
    req: AventertainmentsBuildRequest,
    runtime: RuntimeDep,
) -> dict[str, dict[str, Any]]:
    performer = req.performer.strip()
    tag = req.tag.strip()
    if re.search(r"[,，、;；|\r\n]", tag):
        raise HTTPException(422, detail="无码DVD模式下不支持多TAG建档")
    if performer and tag:
        raise HTTPException(422, detail="无码DVD模式下禁止演员和TAG混合检索，请选择任一一个建档。")
    if not performer and not tag:
        raise HTTPException(422, detail="演员和TAG必须选择其中一项建档")

    if performer:
        return await _fetch_result_pages(
            runtime,
            {"_path": "/dvd/idoldetail", "lang": "2", "cat": "29", "idol": performer},
        )

    mapped_ids = _mapping_store(runtime).get_tag_ids(tag)
    if not mapped_ids:
        raise HTTPException(422, detail=f"AVEntertainments TAG 尚未建立映射：{tag}")
    combined: dict[str, dict[str, Any]] = {}
    for identifier in mapped_ids:
        items = await _fetch_result_pages(
            runtime,
            {"_path": "/dvd/dept", "lang": "2", "cat": "29", "subcat": identifier},
        )
        for number, item in items.items():
            current = combined.get(number)
            if current is None:
                combined[number] = item
            else:
                current["performers"] = list(dict.fromkeys([*current["performers"], *item["performers"]]))
                if not current.get("poster_url"):
                    current["poster_url"] = item.get("poster_url")
    return combined


def _downloaded_image_suffix(path: Path) -> str | None:
    try:
        with path.open("rb") as stream:
            header = stream.read(12)
    except OSError:
        return None
    if header.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if header.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return ".webp"
    return None


async def _download_posters(
    scenes: dict[str, dict[str, Any]],
    runtime: RuntimeDep,
    existing_paths: dict[str, str | None],
    *,
    full_update: bool,
) -> list[dict[str, Any]]:
    data_dir = runtime.config.cold.data_dir
    poster_dir = data_dir / "uncollected-scenes" / "aventertainments" / "posters"
    semaphore = asyncio.Semaphore(8)

    async def save_one(scene: dict[str, Any]) -> dict[str, Any]:
        number = scene["number"]
        existing_path = existing_paths.get(number)
        if not full_update and existing_path:
            return {**scene, "poster_path": existing_path}
        image_url = scene.get("poster_url")
        if not image_url:
            return {**scene, "poster_path": existing_path}
        stem = hashlib.sha256(number.encode("utf-8")).hexdigest()
        temporary = poster_dir / (stem + "." + uuid.uuid4().hex + ".download")
        async with semaphore:
            ok = await runtime.web_client.download(
                image_url,
                temporary,
                max_bytes=20 * 1024 * 1024,
                source="aventertainments",
            )
        suffix = _downloaded_image_suffix(temporary) if ok else None
        if suffix is None:
            temporary.unlink(missing_ok=True)
            return {**scene, "poster_path": existing_path}
        destination = poster_dir / (stem + suffix)
        temporary.replace(destination)
        return {**scene, "poster_path": str(destination.relative_to(data_dir))}

    poster_dir.mkdir(parents=True, exist_ok=True)
    return await asyncio.gather(*(save_one(scene) for scene in scenes.values()))


def _remove_poster_paths(runtime: RuntimeDep, paths: list[str]) -> None:
    data_dir = runtime.config.cold.data_dir.resolve()
    poster_root = (data_dir / "uncollected-scenes" / "aventertainments" / "posters").resolve()
    for raw_path in paths:
        path = (data_dir / raw_path).resolve()
        try:
            path.relative_to(poster_root)
        except ValueError:
            continue
        path.unlink(missing_ok=True)


@router.get("", include_in_schema=False)
async def list_aventertainments_uncollected_scenes(
    repo: RepoDep,
    runtime: RuntimeDep,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 30,
    query: Annotated[str, Query(max_length=200)] = "",
    performer: Annotated[list[str] | None, Query()] = None,
    number_prefix: Annotated[list[str] | None, Query()] = None,
) -> AventertainmentsSceneListResponse:
    performer = performer or []
    number_prefix = number_prefix or []
    items, total = await repo.list_uncollected_aventertainments_scenes(
        offset=(page - 1) * per_page,
        limit=per_page,
        query=query,
        performer=performer,
        number_prefix=number_prefix,
    )
    names = list(dict.fromkeys(name for item in items for name in item.performers or []))
    local_actor_by_name = await repo.get_actor_profiles_by_names_or_aliases(names) if names else {}
    responses = []
    for item in items:
        assert item.id is not None
        performers = []
        for name in item.performers or []:
            profile = local_actor_by_name.get(name)
            gender = (
                profile[1].value
                if profile is not None
                and profile[1] in {ActorGender.FEMALE, ActorGender.TRANSGENDER_FEMALE, ActorGender.MALE}
                else "unknown"
            )
            performers.append(
                AventertainmentsPerformerResponse(
                    name=name,
                    gender=gender,
                    actor_id=profile[0] if profile is not None else None,
                )
            )
        responses.append(
            AventertainmentsSceneResponse(
                id=item.id,
                number=item.number,
                performers=performers,
                poster_url=(
                    "/api/uncollected-aventertainments/images/" + Path(item.poster_path).name
                    if item.poster_path
                    else None
                ),
                created_at=item.created_at.isoformat(),
            )
        )
    return AventertainmentsSceneListResponse(items=responses, total=total, page=page, per_page=per_page)


@router.get("/facets", include_in_schema=False)
async def aventertainments_uncollected_facets(repo: RepoDep) -> dict[str, list[str]]:
    performers, number_prefixes = await repo.list_uncollected_aventertainments_facets()
    return {"performers": performers, "number_prefixes": number_prefixes}


@router.post("/build", include_in_schema=False)
async def build_aventertainments_uncollected_scenes(
    req: AventertainmentsBuildRequest,
    runtime: RuntimeDep,
    repo: RepoDep,
) -> dict[str, int | str]:
    results = await _search_aventertainments(req, runtime)
    existing_numbers = await repo.list_uncollected_aventertainments_numbers()
    collected_numbers = await repo.list_collected_aventertainments_numbers(list(results))
    existing_paths = (
        {
            item.number.upper(): item.poster_path
            for item in (
                await repo.list_uncollected_aventertainments_scenes(
                    offset=0,
                    limit=max(1, len(existing_numbers)),
                )
            )[0]
        }
        if existing_numbers
        else {}
    )
    downloadable = {
        number: scene
        for number, scene in results.items()
        if number not in collected_numbers
        and (req.build_mode == "full" or number not in existing_numbers or not existing_paths.get(number))
    }
    downloaded = await _download_posters(
        downloadable,
        runtime,
        existing_paths,
        full_update=req.build_mode == "full",
    )
    downloaded_by_number = {scene["number"]: scene for scene in downloaded}
    saved = [
        downloaded_by_number.get(
            number,
            {**scene, "poster_path": existing_paths.get(number)},
        )
        for number, scene in results.items()
    ]
    (
        added,
        updated,
        already_listed,
        already_collected,
        replaced_paths,
    ) = await repo.add_uncollected_aventertainments_scenes(
        saved,
        full_update=req.build_mode == "full",
    )
    if req.performer.strip():
        await repo.record_uncollected_scene_actor_build(req.performer, "aventertainments")
    if replaced_paths:
        _remove_poster_paths(runtime, replaced_paths)
    matched = len(results)
    written = added + (updated if req.build_mode == "full" else 0)
    unavailable = max(
        0,
        matched - already_collected - (written if req.build_mode == "full" else already_listed + added),
    )
    return {
        "matched": matched,
        "added": added,
        "updated": updated,
        "already_in_list": already_listed,
        "already_collected": already_collected,
        "unavailable": unavailable,
        "build_mode": req.build_mode,
    }


@router.delete("/{number}", include_in_schema=False)
async def delete_aventertainments_uncollected_scene(
    number: str,
    repo: RepoDep,
    runtime: RuntimeDep,
) -> dict[str, bool]:
    deleted, poster_path = await repo.delete_uncollected_aventertainments_scene(number)
    if deleted and poster_path:
        _remove_poster_paths(runtime, [poster_path])
    return {"deleted": deleted}


@router.post("/refresh", include_in_schema=False)
async def refresh_aventertainments_uncollected_scenes(repo: RepoDep, runtime: RuntimeDep) -> dict[str, int | str]:
    deleted, paths = await repo.prune_collected_uncollected_aventertainments_scenes()
    if paths:
        _remove_poster_paths(runtime, paths)
    return {"deleted": deleted}


class AventertainmentsTagMappingRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    ids: list[str] = Field(min_length=1, max_length=30)
    original_name: str | None = Field(default=None, max_length=200)


class AventertainmentsIdentityConflictRequest(BaseModel):
    group_id: int
    side: Literal["old", "new"]
    entry: dict[str, Any] | None = None


class JSONObjectPairs(list):
    """Keep duplicate JSON keys so same-name imports can be reviewed as conflicts."""


def _mapping_rows(payload: Any) -> list[tuple[Any, Any]]:
    rows = payload
    if isinstance(payload, JSONObjectPairs):
        wrapped = next((value for key, value in payload if key == "tags"), None)
        if isinstance(wrapped, (dict, JSONObjectPairs)):
            rows = wrapped
    if isinstance(rows, JSONObjectPairs):
        return list(rows)
    if isinstance(rows, dict):
        return list(rows.items())
    if isinstance(rows, list):
        result: list[tuple[Any, Any]] = []
        for row in rows:
            if isinstance(row, JSONObjectPairs):
                row = dict(row)
            if not isinstance(row, dict):
                raise ValueError("JSON 数组中的每条映射必须是对象")
            result.append((row.get("name"), row.get("ids")))
        return result
    raise ValueError("JSON 导入内容必须是映射对象或映射数组")


@router.get("/mapping-admin/tags", include_in_schema=False)
async def list_aventertainments_tag_mappings(
    runtime: RuntimeDep,
    search: str = "",
    limit: int = 30,
    offset: int = 0,
) -> dict[str, Any]:
    return _mapping_store(runtime).list_entries("tags", search, limit, offset)


@router.put("/mapping-admin/tags", include_in_schema=False)
async def save_aventertainments_tag_mapping(
    req: AventertainmentsTagMappingRequest,
    runtime: RuntimeDep,
) -> dict[str, Any]:
    try:
        return _mapping_store(runtime).save("tags", req.name, req.ids, req.original_name)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.delete("/mapping-admin/tags/{name}", include_in_schema=False)
async def delete_aventertainments_tag_mapping(name: str, runtime: RuntimeDep) -> dict[str, bool]:
    if not _mapping_store(runtime).delete("tags", name):
        raise HTTPException(404, detail="AVEntertainments TAG 映射不存在")
    return {"deleted": True}


@router.get("/mapping-admin/tags/conflicts", include_in_schema=False)
async def list_aventertainments_tag_conflicts(runtime: RuntimeDep) -> list[dict[str, Any]]:
    return _mapping_store(runtime).list_conflicts("tags")


@router.put("/mapping-admin/tags/conflicts", include_in_schema=False)
async def update_aventertainments_tag_conflict(
    req: AventertainmentsIdentityConflictRequest,
    runtime: RuntimeDep,
) -> list[dict[str, Any]]:
    try:
        return _mapping_store(runtime).update_conflict("tags", req.group_id, req.side, req.entry)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.post("/mapping-admin/tags/conflicts/save", include_in_schema=False)
async def save_aventertainments_tag_conflict(
    req: AventertainmentsIdentityConflictRequest,
    runtime: RuntimeDep,
) -> list[dict[str, Any]]:
    if req.entry is None:
        raise HTTPException(400, detail="冲突记录不能为空")
    try:
        return _mapping_store(runtime).save_conflict("tags", req.group_id, req.side, req.entry)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.post("/mapping-admin/tags/conflicts/clear", include_in_schema=False)
async def clear_aventertainments_tag_conflicts(runtime: RuntimeDep) -> dict[str, bool]:
    _mapping_store(runtime).clear_conflicts("tags")
    return {"cleared": True}


@router.get("/mapping-admin/tags/export", include_in_schema=False)
async def export_aventertainments_tag_mappings(runtime: RuntimeDep):
    from fastapi.responses import JSONResponse

    return JSONResponse(
        _mapping_store(runtime).export_data("tags"),
        headers={"Content-Disposition": 'attachment; filename="aventertainments_tags.json"'},
    )


@router.post("/mapping-admin/tags/import", include_in_schema=False)
async def import_aventertainments_tag_mappings(
    request: Request,
    runtime: RuntimeDep,
    mode: Literal["merge", "replace"] = "merge",
) -> dict[str, Any]:
    try:
        raw = await request.body()
        payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=JSONObjectPairs)
        return _mapping_store(runtime).import_rows("tags", _mapping_rows(payload), mode)
    except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(400, detail=f"JSON 导入失败：{exc}") from exc


@router.get("/images/{filename}", include_in_schema=False)
async def get_aventertainments_uncollected_poster(filename: str, runtime: RuntimeDep) -> FileResponse:
    if not re.fullmatch(r"[a-f0-9]{64}\.(?:jpg|jpeg|png|webp|gif)", filename):
        raise HTTPException(404, detail="海报不存在")
    path = runtime.config.cold.data_dir / "uncollected-scenes" / "aventertainments" / "posters" / filename
    if not path.is_file():
        raise HTTPException(404, detail="海报不存在")
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")
