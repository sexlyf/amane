from __future__ import annotations

import asyncio
import hashlib
import json
import mimetypes
import re
import uuid
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlencode, urljoin, urlparse

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from ...mappings.streaming_identity_store import StreamingIdentityMappingStore
from ..deps import RepoDep, RuntimeDep

router = APIRouter(prefix="/uncollected-streaming", tags=["uncollected-streaming"])

StreamingSource = Literal["10musume", "1pondo", "pacopacomama"]
MappingKind = Literal["actors", "tags"]


def _mapping_store(runtime: RuntimeDep, source: str) -> StreamingIdentityMappingStore:
    try:
        return StreamingIdentityMappingStore(runtime.config.cold.data_dir, source)
    except ValueError as exc:
        raise HTTPException(404, detail=str(exc)) from exc


class StreamingMappingRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    id: str | None = Field(default=None, max_length=40)
    ids: list[str] = Field(default_factory=list, max_length=30)
    original_name: str | None = Field(default=None, max_length=200)


class StreamingConflictRequest(BaseModel):
    group_id: int
    side: Literal["old", "new"]
    entry: dict[str, Any] | None = None


class JSONObjectPairs(list):
    """Retain duplicate JSON keys so repeated names can be reviewed as conflicts."""


def _mapping_rows(payload: Any, kind: str) -> list[tuple[Any, Any]]:
    rows = payload
    if isinstance(payload, JSONObjectPairs):
        wrapped = next((value for key, value in payload if key == kind), None)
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
            result.append((row.get("name"), row.get("ids") if "ids" in row else row.get("id")))
        return result
    raise ValueError("JSON 导入内容必须是映射对象或映射数组")


@router.get("/mapping-admin/{source}/{kind}", include_in_schema=False)
async def list_streaming_identity_mappings(
    source: StreamingSource,
    kind: MappingKind,
    runtime: RuntimeDep,
    search: str = "",
    limit: int = Query(default=30, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return _mapping_store(runtime, source).list_entries(kind, search, limit, offset)


@router.put("/mapping-admin/{source}/{kind}", include_in_schema=False)
async def save_streaming_identity_mapping(
    source: StreamingSource,
    kind: MappingKind,
    req: StreamingMappingRequest,
    runtime: RuntimeDep,
) -> dict[str, Any]:
    store = _mapping_store(runtime, source)
    values = req.ids if kind == "tags" else [req.id] if req.id is not None else []
    try:
        return store.save(kind, req.name, values, req.original_name)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.get("/mapping-admin/{source}/{kind}/conflicts", include_in_schema=False)
async def list_streaming_mapping_conflicts(
    source: StreamingSource,
    kind: MappingKind,
    runtime: RuntimeDep,
) -> list[dict[str, Any]]:
    return _mapping_store(runtime, source).list_conflicts(kind)


@router.put("/mapping-admin/{source}/{kind}/conflicts", include_in_schema=False)
async def update_streaming_mapping_conflict(
    source: StreamingSource,
    kind: MappingKind,
    req: StreamingConflictRequest,
    runtime: RuntimeDep,
) -> list[dict[str, Any]]:
    try:
        return _mapping_store(runtime, source).update_conflict(
            kind, req.group_id, req.side, req.entry
        )
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.post("/mapping-admin/{source}/{kind}/conflicts/save", include_in_schema=False)
async def save_streaming_mapping_conflict(
    source: StreamingSource,
    kind: MappingKind,
    req: StreamingConflictRequest,
    runtime: RuntimeDep,
) -> list[dict[str, Any]]:
    if req.entry is None:
        raise HTTPException(400, detail="冲突记录不能为空")
    try:
        return _mapping_store(runtime, source).save_conflict(
            kind, req.group_id, req.side, req.entry
        )
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.post("/mapping-admin/{source}/{kind}/conflicts/clear", include_in_schema=False)
async def clear_streaming_mapping_conflicts(
    source: StreamingSource,
    kind: MappingKind,
    runtime: RuntimeDep,
) -> dict[str, bool]:
    _mapping_store(runtime, source).clear_conflicts(kind)
    return {"cleared": True}


@router.get("/mapping-admin/{source}/{kind}/export", include_in_schema=False)
async def export_streaming_identity_mappings(
    source: StreamingSource,
    kind: MappingKind,
    runtime: RuntimeDep,
) -> JSONResponse:
    return JSONResponse(
        _mapping_store(runtime, source).export_data(kind),
        headers={"Content-Disposition": f'attachment; filename="{source}_{kind}.json"'},
    )


@router.post("/mapping-admin/{source}/{kind}/import", include_in_schema=False)
async def import_streaming_identity_mappings(
    source: StreamingSource,
    kind: MappingKind,
    request: Request,
    runtime: RuntimeDep,
    mode: Literal["merge", "replace"] = "merge",
) -> dict[str, Any]:
    try:
        raw = await request.body()
        payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=JSONObjectPairs)
        return _mapping_store(runtime, source).import_rows(kind, _mapping_rows(payload, kind), mode)
    except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(400, detail=f"JSON 导入失败：{exc}") from exc


@router.delete("/mapping-admin/{source}/{kind}/{name}", include_in_schema=False)
async def delete_streaming_identity_mapping(
    source: StreamingSource,
    kind: MappingKind,
    name: str,
    runtime: RuntimeDep,
) -> dict[str, bool]:
    if not _mapping_store(runtime, source).delete(kind, name):
        raise HTTPException(404, detail="映射不存在")
    return {"deleted": True}


# Scene collection is intentionally isolated from the formal metadata library.
# Each source keeps its own actor/TAG namespace and every row retains its real source.
class StreamingBuildRequest(BaseModel):
    performer: str = Field(default="", max_length=200)
    tag: str = Field(default="", max_length=200)
    build_mode: Literal["incremental", "full"] = "incremental"


class StreamingPerformerResponse(BaseModel):
    name: str
    gender: Literal["female", "transgender_female", "male", "unknown"]
    actor_id: int | None = None


class StreamingSceneResponse(BaseModel):
    id: int
    number: str
    source: StreamingSource
    delivery_date: str
    performers: list[StreamingPerformerResponse]
    poster_url: str | None
    created_at: str


class StreamingSceneListResponse(BaseModel):
    items: list[StreamingSceneResponse]
    total: int
    page: int
    per_page: int


_SITE_BASES = {
    "10musume": "https://www.10musume.com",
    "1pondo": "https://www.1pondo.tv",
    "pacopacomama": "https://www.pacopacomama.com",
}
_STREAMING_PAGE_SIZE = 24
_WS_URL_CACHE: dict[str, str] = {
    "10musume": "wss://ws.10musume.com/msjs/957/2sesflyt/websocket",
}


async def _discover_websocket_url(runtime: RuntimeDep, source: str, tag_id: str) -> str:
    cached = _WS_URL_CACHE.get(source)
    if cached:
        return cached
    base = _SITE_BASES[source]
    page_url = f"{base}/search/?{urlencode({'c': tag_id})}"
    try:
        response = await runtime.web_client.request(
            "GET",
            page_url,
            headers={"Referer": base + "/", "Accept": "text/html"},
            source=source,
        )
        html = response.text.replace(r"\/", "/")
    except Exception as exc:
        raise HTTPException(502, detail=f"{source} 搜索页请求失败：{exc}") from exc

    candidates = [html]
    script_urls = re.findall(r"""<script[^>]+src\s*=\s*["']([^"']+)["']""", html, re.IGNORECASE)
    base_host = urlparse(base).hostname or ""
    allowed_suffix = "." + base_host.removeprefix("www.")
    for raw_url in script_urls[:40]:
        script_url = urljoin(base + "/", raw_url)
        host = urlparse(script_url).hostname or ""
        if host != base_host and not host.endswith(allowed_suffix):
            continue
        try:
            script = await runtime.web_client.request(
                "GET",
                script_url,
                headers={"Referer": page_url},
                source=source,
            )
            candidates.append(script.text.replace(r"\/", "/"))
        except Exception:
            continue

    pattern = re.compile(
        r"(wss?://[A-Za-z0-9._:-]+/[^\s\"'<>]*websocket[^\s\"'<>]*)",
        re.IGNORECASE,
    )
    for content in candidates:
        match = pattern.search(content)
        if match:
            websocket_url = match.group(1).rstrip("),;")
            _WS_URL_CACHE[source] = websocket_url
            return websocket_url
    raise HTTPException(502, detail=f"{source} 页面未能解析出 TAG WebSocket 地址")


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [item.strip() for item in re.split(r"[,，、]", value) if item.strip()]
    if isinstance(value, dict):
        candidate = next(
            (
                value.get(key)
                for key in (
                    "Name", "NameJa", "NameEn", "name",
                    "URL", "Url", "url", "File", "file", "Src", "src",
                )
                if isinstance(value.get(key), str)
            ),
            None,
        )
        return [candidate.strip()] if candidate and candidate.strip() else []
    if isinstance(value, list):
        result: list[str] = []
        for item in value:
            if isinstance(item, str) and item.strip():
                result.append(item.strip())
            elif isinstance(item, dict):
                candidate = next(
                    (
                        item.get(key)
                        for key in (
                            "Name", "NameJa", "NameEn", "name",
                            "URL", "Url", "url", "File", "file", "Src", "src",
                        )
                        if isinstance(item.get(key), str)
                    ),
                    None,
                )
                if candidate and candidate.strip():
                    result.append(candidate.strip())
        return result
    return []


def _actor_identity_rows(row: dict[str, Any]) -> list[dict[str, str]]:
    raw = row.get("ActressesList")
    values: list[dict[str, str]] = []
    if isinstance(raw, dict):
        for identifier, raw_name in raw.items():
            name = raw_name if isinstance(raw_name, str) else _strings(raw_name)
            if isinstance(name, list):
                name = name[0] if name else ""
            if str(identifier).isdecimal() and isinstance(name, str) and name.strip():
                values.append({"id": str(identifier), "name": name.strip()})
    elif isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            identifier = item.get("ID", item.get("Id", item.get("id")))
            name = item.get("Name", item.get("NameJa", item.get("name")))
            if identifier is not None and isinstance(name, str) and name.strip():
                values.append({"id": str(identifier), "name": name.strip()})
    return values


def _row_performers(row: dict[str, Any]) -> list[str]:
    values = (
        _strings(row.get("ActressesJa"))
        or _strings(row.get("ActressesEn"))
        or _strings(row.get("Actor"))
    )
    if not values:
        values = [item["name"] for item in _actor_identity_rows(row)]
    return list(dict.fromkeys(values))


def _row_poster(row: dict[str, Any], source: str) -> str | None:
    for key in ("ThumbUltra", "ThumbHigh", "ThumbMed", "ThumbLow", "MovieThumb"):
        raw = row.get(key)
        values = _strings(raw)
        if values:
            candidate = values[0]
            if candidate.startswith("//"):
                return "https:" + candidate
            if candidate.startswith(("https://", "http://")):
                return candidate
            return urljoin(_SITE_BASES[source] + "/", candidate)
    return None


def _rows_from_payload(payload: Any) -> tuple[list[dict[str, Any]], int | None]:
    if not isinstance(payload, dict):
        return [], None
    if not isinstance(payload.get("Rows"), list):
        nested = payload.get("Data")
        if isinstance(nested, dict):
            payload = nested
    raw_rows = payload.get("Rows")
    rows = (
        [item for item in raw_rows if isinstance(item, dict)]
        if isinstance(raw_rows, list)
        else []
    )
    total = payload.get("TotalRows")
    if isinstance(total, str) and total.isdecimal():
        total = int(total)
    return rows, total if isinstance(total, int) and total >= 0 else None


async def _fetch_actor_rows(
    runtime: RuntimeDep,
    source: str,
    actor_id: str,
) -> list[dict[str, Any]]:
    base = _SITE_BASES[source]
    page = 0
    page_size: int | None = None
    collected: list[dict[str, Any]] = []
    while True:
        url = f"{base}/dyn/phpauto/movie_lists/actresses/list_{actor_id}_{page}.json"
        try:
            response = await runtime.web_client.request(
                "GET",
                url,
                headers={"Accept": "application/json", "Referer": f"{base}/"},
                source=source,
            )
            payload = response.json()
        except Exception as exc:
            raise HTTPException(502, detail=f"{source} 演员作品请求失败：{exc}") from exc
        rows, total = _rows_from_payload(payload)
        if not rows:
            break
        collected.extend(rows)

        page_payload = payload
        if isinstance(page_payload, dict) and "SplitSize" not in page_payload:
            nested = page_payload.get("Data")
            if isinstance(nested, dict):
                page_payload = nested
        split_size = (
            page_payload.get("SplitSize")
            if isinstance(page_payload, dict)
            else None
        )
        if isinstance(split_size, str) and split_size.isdecimal():
            split_size = int(split_size)
        if not isinstance(split_size, int) or split_size <= 0:
            split_size = None
        if page_size is None:
            page_size = split_size or len(rows)

        page += 1
        if total is not None:
            if len(collected) >= total or page >= (total + page_size - 1) // page_size:
                break
        elif split_size is not None and len(rows) < split_size:
            break
        elif split_size is None and len(rows) < page_size:
            break
        if page > 200_000:
            break
    return collected


async def _fetch_tag_rows(runtime: RuntimeDep, source: str, tag_id: str) -> list[dict[str, Any]]:
    ws_url = await _discover_websocket_url(runtime, source, tag_id)
    host = ws_url.split("/", 3)[2]
    proxy = runtime.web_client._proxy_for(host, source=source)
    session = runtime.web_client._session
    collected: list[dict[str, Any]] = []
    offset = 0
    while True:
        await runtime.web_client.acquire("https://" + host)
        request_data = {
            "AppID": 1,
            "MsgID": 101,
            "Data": {
                "ListType": "newest",
                "Offset": offset,
                "Limit": _STREAMING_PAGE_SIZE,
                "UC": [int(tag_id)],
                "GetPPV": False,
            },
        }
        try:
            async with await session.ws_connect(
                ws_url,
                proxies={"all": proxy} if proxy else None,
                timeout=30,
                headers={
                    "Origin": _SITE_BASES[source],
                    "Referer": _SITE_BASES[source] + "/",
                },
            ) as ws:
                await ws.send_str(json.dumps(request_data, separators=(",", ":")))
                raw = await ws.recv_str(timeout=30)
            payload = json.loads(raw)
            if isinstance(payload, dict) and payload.get("Reply") is False:
                raise HTTPException(502, detail=f"{source} TAG 查询被站点拒绝")
        except Exception as exc:
            raise HTTPException(502, detail=f"{source} TAG WebSocket 请求失败：{exc}") from exc
        data = payload.get("Data") if isinstance(payload, dict) else None
        rows, total = _rows_from_payload(data)
        if not rows:
            break
        collected.extend(rows)
        offset += len(rows)
        if (
            (total is not None and offset >= total)
            or len(rows) < _STREAMING_PAGE_SIZE
            or offset > 200_000
        ):
            break
    return collected


def _normalize_streaming_rows(source: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        number = row.get("MovieID")
        if not isinstance(number, str) or not number.strip():
            continue
        number = number.strip()
        expected = r"[0-9]{6}_[0-9]{2}" if source == "10musume" else r"[0-9]{6}_[0-9]{3}"
        if not re.fullmatch(expected, number):
            continue
        actors = _row_performers(row)
        poster = _row_poster(row, source)
        delivery_date = row.get("Release")
        if not isinstance(delivery_date, str):
            delivery_date = ""
        current = result.get(number)
        if current is None:
            result[number] = {
                "source": source,
                "number": number,
                "delivery_date": delivery_date.strip(),
                "performers": actors,
                "poster_url": poster,
                "actor_identities": _actor_identity_rows(row),
            }
        else:
            current["performers"] = list(dict.fromkeys([*current["performers"], *actors]))
            identities = [*current["actor_identities"], *_actor_identity_rows(row)]
            current["actor_identities"] = list(
                {(item["id"], item["name"]): item for item in identities}.values()
            )
            if not current["poster_url"] and poster:
                current["poster_url"] = poster
            if not current["delivery_date"] and delivery_date:
                current["delivery_date"] = delivery_date.strip()
    return list(result.values())


async def _search_streaming_source(
    runtime: RuntimeDep,
    source: str,
    performer: str,
    tag: str,
) -> list[dict[str, Any]]:
    store = _mapping_store(runtime, source)
    if performer:
        identifiers = store.get_actor_ids(performer)
        if len(identifiers) > 1:
            raise HTTPException(409, detail=f"{source} 存在同名演员 ID 冲突：{performer}")
        if not identifiers:
            return []
        rows = await _fetch_actor_rows(runtime, source, identifiers[0])
    else:
        identifiers = store.get_tag_ids(tag)
        if not identifiers:
            return []
        rows = []
        for identifier in identifiers:
            tagged_rows = await _fetch_tag_rows(runtime, source, identifier)
            actor_identities = [
                identity
                for row in tagged_rows
                for identity in _actor_identity_rows(row)
            ]
            store.remember_actors(actor_identities)
            store.remember_tags([tag], identifier)
            rows.extend(tagged_rows)
    if performer:
        actor_identities = [
            identity
            for row in rows
            for identity in _actor_identity_rows(row)
        ]
        store.remember_actors(actor_identities)
    return _normalize_streaming_rows(source, rows)


def _image_suffix(path: Path) -> str | None:
    try:
        header = path.read_bytes()[:12]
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


async def _download_streaming_posters(
    scenes: list[dict[str, Any]],
    runtime: RuntimeDep,
    existing_paths: dict[tuple[str, str], str | None],
    *,
    full_update: bool,
) -> list[dict[str, Any]]:
    data_dir = runtime.config.cold.data_dir
    semaphore = asyncio.Semaphore(8)

    async def save_one(scene: dict[str, Any]) -> dict[str, Any]:
        key = (scene["source"], scene["number"])
        existing = existing_paths.get(key) or next(
            (path for (_, number), path in existing_paths.items() if number == scene["number"] and path),
            None,
        )
        if existing and not full_update:
            return {**scene, "poster_path": existing}
        image_url = scene.get("poster_url")
        if not image_url:
            return {**scene, "poster_path": existing}
        directory = data_dir / "uncollected-scenes" / "streaming" / scene["source"] / "posters"
        directory.mkdir(parents=True, exist_ok=True)
        stem = hashlib.sha256(scene["number"].encode("utf-8")).hexdigest()
        temporary = directory / (stem + "." + uuid.uuid4().hex + ".download")
        async with semaphore:
            ok = await runtime.web_client.download(
                image_url,
                temporary,
                max_bytes=20 * 1024 * 1024,
                source=scene["source"],
            )
        suffix = _image_suffix(temporary) if ok else None
        if suffix is None:
            temporary.unlink(missing_ok=True)
            return {**scene, "poster_path": existing}
        destination = directory / (stem + suffix)
        temporary.replace(destination)
        return {**scene, "poster_path": str(destination.relative_to(data_dir))}

    return await asyncio.gather(*(save_one(scene) for scene in scenes))


def _remove_streaming_poster_paths(runtime: RuntimeDep, paths: list[str]) -> None:
    root = (runtime.config.cold.data_dir / "uncollected-scenes" / "streaming").resolve()
    for raw in paths:
        path = (runtime.config.cold.data_dir / raw).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            continue
        path.unlink(missing_ok=True)


@router.get("", include_in_schema=False)
async def list_streaming_uncollected_scenes(
    repo: RepoDep,
    runtime: RuntimeDep,
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=30, ge=1, le=100),
    source: StreamingSource | None = None,
    query: str = Query(default="", max_length=200),
    performer: str = Query(default="", max_length=200),
) -> StreamingSceneListResponse:
    items, total = await repo.list_uncollected_streaming_scenes(
        offset=(page - 1) * per_page,
        limit=per_page,
        source=source or "",
        query=query,
        performer=performer,
    )
    responses = []
    for item in items:
        assert item.id is not None
        performers = [
            StreamingPerformerResponse(name=name, gender="unknown", actor_id=None)
            for name in item.performers or []
        ]
        responses.append(
            StreamingSceneResponse(
                id=item.id,
                number=item.number,
                source=item.source,
                delivery_date=item.delivery_date,
                performers=performers,
                poster_url=(
                    "/api/uncollected-streaming/images/"
                    + item.source
                    + "/"
                    + Path(item.poster_path).name
                    if item.poster_path
                    else None
                ),
                created_at=item.created_at.isoformat(),
            )
        )
    return StreamingSceneListResponse(items=responses, total=total, page=page, per_page=per_page)


@router.get("/facets", include_in_schema=False)
async def streaming_uncollected_facets(repo: RepoDep) -> dict[str, list[str]]:
    performers, sources = await repo.list_uncollected_streaming_facets()
    return {"performers": performers, "sources": sources}


@router.post("/build", include_in_schema=False)
async def build_streaming_uncollected_scenes(
    req: StreamingBuildRequest,
    runtime: RuntimeDep,
    repo: RepoDep,
) -> dict[str, int]:
    performer, tag = req.performer.strip(), req.tag.strip()
    if bool(performer) == bool(tag):
        raise HTTPException(422, detail="演员和 TAG 必须且只能填写其中一项")
    results_by_source = await asyncio.gather(
        *(_search_streaming_source(runtime, source, performer, tag) for source in _SITE_BASES)
    )
    scenes_by_number: dict[str, dict[str, Any]] = {}
    for source_scenes in results_by_source:
        for scene in source_scenes:
            scenes_by_number.setdefault(scene["number"], scene)
    scenes = list(scenes_by_number.values())
    if not scenes:
        raise HTTPException(404, detail="三个流媒体来源均未找到可用作品；请检查对应来源的演员或 TAG 映射")
    existing = await repo.list_uncollected_streaming_poster_paths()
    collected_numbers = await repo.list_collected_streaming_numbers([scene["number"] for scene in scenes])
    downloadable_scenes = [scene for scene in scenes if scene["number"].upper() not in collected_numbers]
    downloaded = await _download_streaming_posters(
        downloadable_scenes,
        runtime,
        existing,
        full_update=req.build_mode == "full",
    )
    downloaded_by_number = {scene["number"]: scene for scene in downloaded}
    saved = [
        downloaded_by_number.get(
            scene["number"],
            {
                **scene,
                "poster_path": next(
                    (path for (_, number), path in existing.items() if number == scene["number"]),
                    None,
                ),
            },
        )
        for scene in scenes
    ]
    added, updated, already_listed, already_collected, replaced_paths = await repo.add_uncollected_streaming_scenes(
        saved,
        full_update=req.build_mode == "full",
    )
    if replaced_paths:
        _remove_streaming_poster_paths(runtime, replaced_paths)
    return {
        "matched": len(scenes),
        "added": added,
        "updated": updated,
        "already_in_list": already_listed,
        "already_collected": already_collected,
    }


@router.delete("/{source}/{number}", include_in_schema=False)
async def delete_streaming_uncollected_scene(
    source: StreamingSource,
    number: str,
    repo: RepoDep,
    runtime: RuntimeDep,
) -> dict[str, bool]:
    deleted, poster_path = await repo.delete_uncollected_streaming_scene(source, number)
    if deleted and poster_path:
        _remove_streaming_poster_paths(runtime, [poster_path])
    return {"deleted": deleted}



@router.post("/refresh", include_in_schema=False)
async def refresh_streaming_uncollected_scenes(repo: RepoDep, runtime: RuntimeDep) -> dict[str, int]:
    deleted, paths = await repo.prune_collected_uncollected_streaming_scenes()
    if paths:
        _remove_streaming_poster_paths(runtime, paths)
    return {"deleted": deleted}


@router.get("/images/{source}/{filename}", include_in_schema=False)
async def get_streaming_uncollected_poster(
    source: StreamingSource,
    filename: str,
    runtime: RuntimeDep,
) -> FileResponse:
    if not re.fullmatch(r"[a-f0-9]{64}\.(?:jpg|jpeg|png|webp|gif)", filename):
        raise HTTPException(404, detail="海报不存在")
    path = (
        runtime.config.cold.data_dir
        / "uncollected-scenes"
        / "streaming"
        / source
        / "posters"
        / filename
    )
    if not path.is_file():
        raise HTTPException(404, detail="海报不存在")
    return FileResponse(
        path,
        media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
    )
