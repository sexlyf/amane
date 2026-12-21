from __future__ import annotations

import asyncio
import hashlib
import json
import mimetypes
import re
import secrets
import uuid
from datetime import datetime
from html import unescape
from pathlib import Path
from typing import Annotated, Any, Literal, cast
from urllib.parse import quote, quote_from_bytes, urlencode, urljoin, urlparse

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from ...mappings.dmm_identity_store import IdentityMappingStore
from ...mappings.streaming_identity_store import StreamingIdentityMappingStore
from ...parsing.actor_name import normalize_actor_name
from ..deps import RepoDep, RuntimeDep

router = APIRouter(prefix="/uncollected-streaming", tags=["uncollected-streaming"])

StreamingSource = Literal["10musume", "1pondo", "pacopacomama", "caribbeancom", "heyzo"]
StreamingBuildSource = Literal["10mu+1pon+paco", "caribbeancom", "heyzo"]
MappingKind = Literal["actors", "tags"]


def _mapping_store(runtime: RuntimeDep) -> StreamingIdentityMappingStore:
    try:
        return StreamingIdentityMappingStore(runtime.config.cold.data_dir)
    except ValueError as exc:
        raise HTTPException(404, detail=str(exc)) from exc


def _heyzo_mapping_store(runtime: RuntimeDep) -> IdentityMappingStore:
    try:
        return IdentityMappingStore(runtime.config.cold.data_dir, file_stem="heyzo_uncollected")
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


@router.get("/mapping-admin/{kind}", include_in_schema=False)
async def list_streaming_identity_mappings(
    kind: MappingKind,
    runtime: RuntimeDep,
    search: str = "",
    limit: Annotated[int, Query(ge=1, le=200)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    return _mapping_store(runtime).list_entries(kind, search, limit, offset)


@router.put("/mapping-admin/{kind}", include_in_schema=False)
async def save_streaming_identity_mapping(
    kind: MappingKind,
    req: StreamingMappingRequest,
    runtime: RuntimeDep,
) -> dict[str, Any]:
    store = _mapping_store(runtime)
    values = req.ids if kind == "tags" else [req.id] if req.id is not None else []
    try:
        return store.save(kind, req.name, values, req.original_name)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.get("/mapping-admin/{kind}/conflicts", include_in_schema=False)
async def list_streaming_mapping_conflicts(
    kind: MappingKind,
    runtime: RuntimeDep,
) -> list[dict[str, Any]]:
    return _mapping_store(runtime).list_conflicts(kind)


@router.put("/mapping-admin/{kind}/conflicts", include_in_schema=False)
async def update_streaming_mapping_conflict(
    kind: MappingKind,
    req: StreamingConflictRequest,
    runtime: RuntimeDep,
) -> list[dict[str, Any]]:
    try:
        return _mapping_store(runtime).update_conflict(kind, req.group_id, req.side, req.entry)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.post("/mapping-admin/{kind}/conflicts/save", include_in_schema=False)
async def save_streaming_mapping_conflict(
    kind: MappingKind,
    req: StreamingConflictRequest,
    runtime: RuntimeDep,
) -> list[dict[str, Any]]:
    if req.entry is None:
        raise HTTPException(400, detail="冲突记录不能为空")
    try:
        return _mapping_store(runtime).save_conflict(kind, req.group_id, req.side, req.entry)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.post("/mapping-admin/{kind}/conflicts/clear", include_in_schema=False)
async def clear_streaming_mapping_conflicts(
    kind: MappingKind,
    runtime: RuntimeDep,
) -> dict[str, bool]:
    _mapping_store(runtime).clear_conflicts(kind)
    return {"cleared": True}


@router.get("/mapping-admin/{kind}/export", include_in_schema=False)
async def export_streaming_identity_mappings(
    kind: MappingKind,
    runtime: RuntimeDep,
) -> JSONResponse:
    return JSONResponse(
        _mapping_store(runtime).export_data(kind),
        headers={"Content-Disposition": f'attachment; filename="streaming_{kind}.json"'},
    )


@router.post("/mapping-admin/{kind}/import", include_in_schema=False)
async def import_streaming_identity_mappings(
    kind: MappingKind,
    request: Request,
    runtime: RuntimeDep,
    mode: Literal["merge", "replace"] = "merge",
) -> dict[str, Any]:
    try:
        raw = await request.body()
        payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=JSONObjectPairs)
        return _mapping_store(runtime).import_rows(kind, _mapping_rows(payload, kind), mode)
    except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(400, detail=f"JSON 导入失败：{exc}") from exc


@router.delete("/mapping-admin/{kind}/{name}", include_in_schema=False)
async def delete_streaming_identity_mapping(
    kind: MappingKind,
    name: str,
    runtime: RuntimeDep,
) -> dict[str, bool]:
    if not _mapping_store(runtime).delete(kind, name):
        raise HTTPException(404, detail="映射不存在")
    return {"deleted": True}


@router.get("/heyzo-mapping-admin/{kind}", include_in_schema=False)
async def list_heyzo_identity_mappings(
    kind: MappingKind,
    runtime: RuntimeDep,
    search: str = "",
    limit: Annotated[int, Query(ge=1, le=200)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    return _heyzo_mapping_store(runtime).list_entries(kind, search, limit, offset)


@router.put("/heyzo-mapping-admin/{kind}", include_in_schema=False)
async def save_heyzo_identity_mapping(
    kind: MappingKind,
    req: StreamingMappingRequest,
    runtime: RuntimeDep,
) -> dict[str, Any]:
    values = req.ids if kind == "tags" else [req.id] if req.id is not None else []
    try:
        return _heyzo_mapping_store(runtime).save(kind, req.name, values, req.original_name)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.get("/heyzo-mapping-admin/{kind}/conflicts", include_in_schema=False)
async def list_heyzo_mapping_conflicts(kind: MappingKind, runtime: RuntimeDep) -> list[dict[str, Any]]:
    return _heyzo_mapping_store(runtime).list_conflicts(kind)


@router.put("/heyzo-mapping-admin/{kind}/conflicts", include_in_schema=False)
async def update_heyzo_mapping_conflict(
    kind: MappingKind, req: StreamingConflictRequest, runtime: RuntimeDep
) -> list[dict[str, Any]]:
    try:
        return _heyzo_mapping_store(runtime).update_conflict(kind, req.group_id, req.side, req.entry)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.post("/heyzo-mapping-admin/{kind}/conflicts/save", include_in_schema=False)
async def save_heyzo_mapping_conflict(
    kind: MappingKind, req: StreamingConflictRequest, runtime: RuntimeDep
) -> list[dict[str, Any]]:
    if req.entry is None:
        raise HTTPException(400, detail="冲突记录不能为空")
    try:
        return _heyzo_mapping_store(runtime).save_conflict(kind, req.group_id, req.side, req.entry)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.post("/heyzo-mapping-admin/{kind}/conflicts/clear", include_in_schema=False)
async def clear_heyzo_mapping_conflicts(kind: MappingKind, runtime: RuntimeDep) -> dict[str, bool]:
    _heyzo_mapping_store(runtime).clear_conflicts(kind)
    return {"cleared": True}


@router.get("/heyzo-mapping-admin/{kind}/export", include_in_schema=False)
async def export_heyzo_identity_mappings(kind: MappingKind, runtime: RuntimeDep) -> JSONResponse:
    return JSONResponse(
        _heyzo_mapping_store(runtime).export_data(kind),
        headers={"Content-Disposition": f'attachment; filename="heyzo_{kind}.json"'},
    )


@router.post("/heyzo-mapping-admin/{kind}/import", include_in_schema=False)
async def import_heyzo_identity_mappings(
    kind: MappingKind,
    request: Request,
    runtime: RuntimeDep,
    mode: Literal["merge", "replace"] = "merge",
) -> dict[str, Any]:
    try:
        raw = await request.body()
        payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=JSONObjectPairs)
        return _heyzo_mapping_store(runtime).import_rows(kind, _mapping_rows(payload, kind), mode)
    except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(400, detail=f"JSON 导入失败：{exc}") from exc


@router.delete("/heyzo-mapping-admin/{kind}/{name}", include_in_schema=False)
async def delete_heyzo_identity_mapping(kind: MappingKind, name: str, runtime: RuntimeDep) -> dict[str, bool]:
    if not _heyzo_mapping_store(runtime).delete(kind, name):
        raise HTTPException(404, detail="映射不存在")
    return {"deleted": True}


# Scene collection is intentionally isolated from the formal metadata library.
# The three legacy sources share mappings; HEYZO has its own store, and Caribbeancom searches by name.
class StreamingBuildRequest(BaseModel):
    performer: str = Field(default="", max_length=200)
    tag: str = Field(default="", max_length=200)
    source: StreamingBuildSource = "10mu+1pon+paco"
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
    "caribbeancom": "https://www.caribbeancom.com",
    "heyzo": "https://www.heyzo.com",
}
_STREAMING_PAGE_SIZE = 24
_TAG_PAGE_SIZES = {"10musume": 25, "1pondo": 24, "pacopacomama": 24}
_CARIBBEANCOM_PAGE_SIZE = 30
_WS_URL_CACHE: dict[str, str] = {}
_SOCKJS_MAX_CONNECT_ATTEMPTS = 4


def _decode_websocket_messages(raw: str) -> list[dict[str, Any]]:
    """Decode direct JSON messages and SockJS array envelopes."""
    if raw in {"o", "h", ""}:
        return []
    values: Any
    if raw.startswith("a"):
        try:
            values = json.loads(raw[1:])
        except json.JSONDecodeError:
            return []
    else:
        try:
            values = json.loads(raw)
        except json.JSONDecodeError:
            return []
    if not isinstance(values, list):
        values = [values]
    messages: list[dict[str, Any]] = []
    for value in values:
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                continue
        if isinstance(value, dict):
            messages.append(value)
    return messages


async def _discover_sockjs_websocket_url(runtime: RuntimeDep, source: str) -> str:
    """Complete the site's SockJS, mercury check, and dynamic WebSocket handshake."""
    base = _SITE_BASES[source]
    base_host = urlparse(base).hostname or ""
    ws_host = "ws." + base_host.removeprefix("www.")
    proxy = runtime.web_client._proxy_for(ws_host, source=source)
    session = runtime.web_client._session
    fingerprints = runtime.web_client._fingerprints
    check_url: str | None = None
    dynamic_url: str | None = None
    connection_type: str | None = None

    for attempt in range(1, _SOCKJS_MAX_CONNECT_ATTEMPTS + 1):
        # Each attempt gets a fresh SockJS server/session ID.
        sockjs_url = f"wss://{ws_host}/msjs/{secrets.randbelow(1000)}/{secrets.token_hex(4)}/websocket"
        impersonate = fingerprints.select(ws_host)
        await runtime.web_client.acquire("https://" + ws_host)
        try:
            websocket = await session.ws_connect(
                sockjs_url,
                proxies={"all": proxy} if proxy else None,
                impersonate=impersonate,
                timeout=30,
                headers={"Origin": base, "Referer": base + "/"},
            )
        except Exception as exc:
            rotated = fingerprints.rotate(ws_host)
            if rotated is not None and attempt < _SOCKJS_MAX_CONNECT_ATTEMPTS:
                continue
            raise HTTPException(
                502,
                detail=(
                    f"{source} SockJS 握手失败（host={ws_host}，"
                    f"尝试次数={attempt}，TLS 指纹={impersonate}）：{exc}"
                ),
            ) from exc

        try:
            async with websocket as ws:
                async with asyncio.timeout(30):
                    while not (check_url and dynamic_url and connection_type):
                        raw = await ws.recv_str(timeout=30)
                        for message in _decode_websocket_messages(raw):
                            message_id = message.get("MsgID")
                            data = message.get("Data")
                            if not isinstance(data, dict):
                                continue
                            if message_id == 2255:
                                value = data.get("URL")
                                if isinstance(value, str) and value.startswith(
                                    "https://login.d2pass.com/mercury/check/"
                                ):
                                    check_url = value
                            elif message_id == 266:
                                value = data.get("Con")
                                if isinstance(value, str):
                                    connection_type = value
                            elif message_id == 467:
                                value = data.get("WS")
                                if isinstance(value, str):
                                    dynamic_url = value
        except Exception as exc:
            raise HTTPException(
                502,
                detail=f"{source} SockJS 握手失败（host={ws_host}）：{exc}",
            ) from exc
        break

    if connection_type != "SWS" or not check_url or not dynamic_url:
        raise HTTPException(502, detail=f"{source} SockJS 握手信息不完整")

    try:
        response = await runtime.web_client.request(
            "POST",
            check_url,
            headers={"Origin": base, "Referer": base + "/"},
            source=source,
            timeout=30,
        )
    except Exception as exc:
        raise HTTPException(502, detail=f"{source} mercury 校验请求失败：{exc}") from exc

    status = getattr(response, "status_code", None)
    if isinstance(status, int) and status != 200:
        raise HTTPException(502, detail=f"{source} mercury 校验失败：HTTP {status}")

    parsed = urlparse(dynamic_url)
    if parsed.scheme != "wss" or parsed.hostname != ws_host or not parsed.path.startswith("/ws/"):
        raise HTTPException(502, detail=f"{source} 返回了无效的动态 WebSocket 地址")
    return dynamic_url

async def _discover_websocket_url(runtime: RuntimeDep, source: str, tag_id: str) -> str:
    if source in {"10musume", "1pondo", "pacopacomama"}:
        return await _discover_sockjs_websocket_url(runtime, source)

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
                    "Name",
                    "NameJa",
                    "NameEn",
                    "name",
                    "URL",
                    "Url",
                    "url",
                    "File",
                    "file",
                    "Src",
                    "src",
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
                            "Name",
                            "NameJa",
                            "NameEn",
                            "name",
                            "URL",
                            "Url",
                            "url",
                            "File",
                            "file",
                            "Src",
                            "src",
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
    values = _strings(row.get("ActressesJa")) or _strings(row.get("ActressesEn")) or _strings(row.get("Actor"))
    if not values:
        values = [item["name"] for item in _actor_identity_rows(row)]
    return list(dict.fromkeys(values))


def _row_poster(row: dict[str, Any], source: str) -> str | None:
    number = row.get("MovieID")
    if not isinstance(number, str):
        return None
    number = number.strip()
    if source in {"10musume", "1pondo"} and (
        re.fullmatch(r"[0-9]{6}_[0-9]{2}", number)
        if source == "10musume"
        else re.fullmatch(r"[0-9]{6}_[0-9]{3}", number)
    ):
        filename = "str.jpg"
    elif source == "pacopacomama" and re.fullmatch(r"[0-9]{6}_[0-9]{3}", number):
        filename = "l_hd.jpg"
    else:
        return None
    return f"{_SITE_BASES[source]}/moviepages/{number}/images/{filename}"


def _rows_from_payload(payload: Any) -> tuple[list[dict[str, Any]], int | None]:
    if not isinstance(payload, dict):
        return [], None
    if not isinstance(payload.get("Rows"), list):
        nested = payload.get("Data")
        if isinstance(nested, dict):
            payload = nested
    raw_rows = payload.get("Rows")
    rows = [item for item in raw_rows if isinstance(item, dict)] if isinstance(raw_rows, list) else []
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
        except Exception as exc:
            error_response = getattr(exc, "response", None)
            status = (
                getattr(exc, "status_code", None)
                or getattr(exc, "status", None)
                or getattr(error_response, "status_code", None)
                or getattr(error_response, "status", None)
            )
            if status is None and re.search(r"\bHTTP\s*404\b", str(exc), re.IGNORECASE):
                status = 404
            try:
                status = int(status) if status is not None else None
            except TypeError, ValueError:
                status = None
            if status == 404:
                return collected
            raise HTTPException(502, detail=f"{source} 演员作品请求失败：{exc}") from exc

        response_status = getattr(response, "status_code", None) or getattr(response, "status", None)
        try:
            response_status = int(response_status) if response_status is not None else None
        except TypeError, ValueError:
            response_status = None
        if response_status == 404:
            return collected
        if isinstance(response_status, int) and response_status >= 400:
            raise HTTPException(
                502,
                detail=f"{source} 演员作品请求失败：HTTP {response_status}",
            )
        try:
            payload = response.json()
        except Exception as exc:
            raise HTTPException(502, detail=f"{source} 演员作品 JSON 解析失败：{exc}") from exc
        rows, total = _rows_from_payload(payload)
        if not rows:
            break
        collected.extend(rows)

        page_payload = payload
        if isinstance(page_payload, dict) and "SplitSize" not in page_payload:
            nested = page_payload.get("Data")
            if isinstance(nested, dict):
                page_payload = nested
        split_size = page_payload.get("SplitSize") if isinstance(page_payload, dict) else None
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
        elif (split_size is not None and len(rows) < split_size) or (split_size is None and len(rows) < page_size):
            break
        if page > 200_000:
            break
    return collected


async def _fetch_tag_rows_legacy(runtime: RuntimeDep, source: str, tag_id: str) -> list[dict[str, Any]]:
    """Retain the existing direct-WebSocket flow for PACOPACOMAMA."""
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
        if (total is not None and offset >= total) or len(rows) < _STREAMING_PAGE_SIZE or offset > 200_000:
            break
    return collected


async def _fetch_tag_rows(runtime: RuntimeDep, source: str, tag_id: str) -> list[dict[str, Any]]:
    if source not in {"10musume", "1pondo", "pacopacomama"}:
        return await _fetch_tag_rows_legacy(runtime, source, tag_id)

    ws_url = await _discover_websocket_url(runtime, source, tag_id)
    parsed = urlparse(ws_url)
    host = parsed.hostname or ""
    if not host:
        raise HTTPException(502, detail=f"{source} 动态 WebSocket 地址缺少主机名")
    proxy = runtime.web_client._proxy_for(host, source=source)
    session = runtime.web_client._session
    page_size = _TAG_PAGE_SIZES[source]
    request_id = 0
    collected: list[dict[str, Any]] = []

    await runtime.web_client.acquire("https://" + host)
    try:
        websocket = None
        fingerprints = runtime.web_client._fingerprints
        for attempt in range(1, _SOCKJS_MAX_CONNECT_ATTEMPTS + 1):
            impersonate = fingerprints.select(host)
            try:
                websocket = await session.ws_connect(
                    ws_url,
                    proxies={"all": proxy} if proxy else None,
                    impersonate=impersonate,
                    timeout=30,
                    headers={
                        "Origin": _SITE_BASES[source],
                        "Referer": _SITE_BASES[source] + "/",
                    },
                )
                break
            except Exception as exc:
                rotated = fingerprints.rotate(host)
                if rotated is None or attempt == _SOCKJS_MAX_CONNECT_ATTEMPTS:
                    raise HTTPException(
                        502,
                        detail=(
                            f"{source} TAG WebSocket 连接失败（host={host}，"
                            f"尝试次数={attempt}，TLS 指纹={impersonate}）：{exc}"
                        ),
                    ) from exc

        if websocket is None:
            raise HTTPException(502, detail=f"{source} TAG WebSocket 连接失败：未能建立连接")

        async with websocket as ws:

            async def request_page(offset: int) -> dict[str, Any]:
                nonlocal request_id
                request_id += 1
                current_id = request_id
                request_data = {
                    "AppID": 1,
                    "MsgID": 101,
                    "Data": {
                        "ListType": "newest",
                        "Offset": offset,
                        "Limit": page_size,
                        "UC": [int(tag_id)],
                        "GetPPV": False,
                    },
                    "Cache": True,
                    "CacheDuration": 60,
                    "RequestID": current_id,
                    "PageID": 1,
                }
                await ws.send_str(json.dumps(request_data, separators=(",", ":")))
                async with asyncio.timeout(30):
                    while True:
                        raw = await ws.recv_str(timeout=30)
                        for message in _decode_websocket_messages(raw):
                            if message.get("RequestID") != current_id:
                                continue
                            if message.get("Reply") is False:
                                raise HTTPException(502, detail=f"{source} TAG 查询被站点拒绝")
                            return message

            first = await request_page(0)
            first_rows, total = _rows_from_payload(first.get("Data"))
            if total is None:
                raise HTTPException(502, detail=f"{source} TAG 响应缺少 TotalRows")
            if total == 0:
                if first_rows:
                    raise HTTPException(502, detail=f"{source} TAG 总数为 0，但第一页包含作品")
                return []
            expected = min(page_size, total)
            if len(first_rows) != expected:
                raise HTTPException(
                    502,
                    detail=f"{source} TAG 第 1 页数量异常：预期 {expected} 条，实际 {len(first_rows)} 条",
                )
            collected.extend(first_rows)

            for offset in range(page_size, total, page_size):
                page_number = offset // page_size + 1
                response = await request_page(offset)
                rows, page_total = _rows_from_payload(response.get("Data"))
                if page_total != total:
                    raise HTTPException(502, detail=f"{source} TAG 第 {page_number} 页 TotalRows 不一致")
                expected = min(page_size, total - offset)
                if len(rows) != expected:
                    raise HTTPException(
                        502,
                        detail=(f"{source} TAG 第 {page_number} 页数量异常：预期 {expected} 条，实际 {len(rows)} 条"),
                    )
                collected.extend(rows)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, detail=f"{source} TAG WebSocket 请求失败：{exc}") from exc

    if len(collected) != total:
        raise HTTPException(502, detail=f"{source} TAG 抓取数量不一致：预期 {total} 条，实际 {len(collected)} 条")
    return collected


def _normalize_delivery_date(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    normalized = value.strip()
    normalized = normalized.removeprefix("$D")
    if "T" not in normalized:
        return normalized
    try:
        return datetime.fromisoformat(normalized).date().isoformat()
    except ValueError:
        return normalized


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
        delivery_date = _normalize_delivery_date(row.get("Release"))
        current = result.get(number)
        if current is None:
            result[number] = {
                "source": source,
                "number": number,
                "delivery_date": delivery_date,
                "performers": actors,
                "poster_url": poster,
                "actor_identities": _actor_identity_rows(row),
            }
        else:
            current["performers"] = list(dict.fromkeys([*current["performers"], *actors]))
            identities = [*current["actor_identities"], *_actor_identity_rows(row)]
            current["actor_identities"] = list({(item["id"], item["name"]): item for item in identities}.values())
            if not current["poster_url"] and poster:
                current["poster_url"] = poster
            if not current["delivery_date"] and delivery_date:
                current["delivery_date"] = delivery_date
    return list(result.values())


async def _search_streaming_source(
    runtime: RuntimeDep,
    source: str,
    performer: str,
    tag: str,
) -> list[dict[str, Any]]:
    store = _mapping_store(runtime)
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
            actor_identities = [identity for row in tagged_rows for identity in _actor_identity_rows(row)]
            store.remember_actors(actor_identities)
            store.remember_tags([tag], identifier)
            rows.extend(tagged_rows)
    if performer:
        actor_identities = [identity for row in rows for identity in _actor_identity_rows(row)]
        store.remember_actors(actor_identities)
    return _normalize_streaming_rows(source, rows)


def _parse_caribbeancom_cards(html: str, *, require_caribbean_channel: bool = True) -> list[dict[str, Any]]:
    """Parse Caribbeancom entries, optionally requiring the channel marker used by actor search."""
    rows: dict[str, dict[str, Any]] = {}
    blocks = re.findall(
        r'<div\s+class=["\']entry["\'][^>]*>(.*?)(?:<!--\s*/\.entry\s*-->)', html, re.IGNORECASE | re.DOTALL
    )
    for block in blocks:
        if require_caribbean_channel:
            channel = re.search(
                r'<div\b[^>]*class=["\']([^"\']*\btag-channel\b[^"\']*)["\']', block, re.IGNORECASE
            )
            if not channel or "is-carib" not in channel.group(1).split():
                continue
        match = re.search(r'href=["\']/moviepages/([0-9]{6}-[0-9]{3})/index\.html["\']', block, re.IGNORECASE)
        if not match:
            continue
        number = match.group(1)
        date = re.search(r'<div\s+class=["\']meta-data["\']>\s*(\d{4}-\d{2}-\d{2})\s*</div>', block, re.IGNORECASE)
        actors = [
            unescape(re.sub(r"<[^>]+>", "", value)).strip()
            for value in re.findall(
                r'<a[^>]*itemprop=["\']actor["\'][^>]*>\s*<span[^>]*itemprop=["\']name["\'][^>]*>(.*?)</span>',
                block,
                re.IGNORECASE | re.DOTALL,
            )
        ]
        rows.setdefault(
            number,
            {
                "MovieID": number,
                "Release": date.group(1) if date else "",
                "ActressesJa": list(dict.fromkeys(name for name in actors if name)),
                "Poster": f"https://www.caribbeancom.com/moviepages/{number}/images/l_l.jpg",
            },
        )
    return list(rows.values())


def _caribbeancom_total_count(html: str) -> int | None:
    text = unescape(re.sub(r"<[^>]+>", " ", html))
    match = re.search(r"検索結果.{0,120}?([\d,]+)\s*件", text, re.DOTALL)
    if not match:
        match = re.search(r"([\d,]+)\s*件.{0,80}?検索結果", text, re.DOTALL)
    if not match:
        # Category pages use a heading such as "アナル (361件)" rather than "検索結果 361件".
        match = re.search(r"[（(]\s*([\d,]+)\s*件\s*[）)]", text)
    if not match:
        return None
    return int(match.group(1).replace(",", ""))


def _caribbeancom_entry_count(html: str) -> int:
    """Count every result card, including cards from channels we discard."""
    return len(
        re.findall(
            r'<div\s+class=["\']entry["\'][^>]*>(.*?)(?:<!--\s*/\.entry\s*-->)',
            html,
            re.IGNORECASE | re.DOTALL,
        )
    )


async def _fetch_caribbeancom_pages(
    runtime: RuntimeDep, path_for_page: Any, *, require_caribbean_channel: bool = True
) -> list[dict[str, Any]]:
    base = _SITE_BASES["caribbeancom"]

    async def fetch_page(page: int) -> tuple[str, list[dict[str, Any]], int]:
        url = base + path_for_page(page)
        try:
            response = await runtime.web_client.request(
                "GET",
                url,
                headers={"Accept": "text/html", "Referer": base + "/"},
                source="caribbeancom",
            )
        except Exception as exc:
            raise HTTPException(502, detail=f"Caribbeancom 列表请求失败：{exc}") from exc
        html = response.text
        return html, _parse_caribbeancom_cards(html, require_caribbean_channel=require_caribbean_channel), _caribbeancom_entry_count(html)

    first_html, first_rows, first_entry_count = await fetch_page(1)
    total = _caribbeancom_total_count(first_html)
    if total is None:
        raise HTTPException(502, detail="Caribbeancom 搜索页未能解析结果总数")
    if total == 0:
        if first_entry_count:
            raise HTTPException(502, detail="Caribbeancom 搜索结果总数为 0，但页面包含作品")
        return []

    page_count = (total + _CARIBBEANCOM_PAGE_SIZE - 1) // _CARIBBEANCOM_PAGE_SIZE
    expected_first_count = min(total, _CARIBBEANCOM_PAGE_SIZE)
    if first_entry_count != expected_first_count:
        raise HTTPException(
            502,
            detail=(
                f"Caribbeancom 首页面作品数量异常：预期 {expected_first_count} 条，实际解析到 {first_entry_count} 条"
            ),
        )

    collected = list(first_rows)
    for page in range(2, page_count + 1):
        _html, rows, entry_count = await fetch_page(page)
        expected_count = min(
            _CARIBBEANCOM_PAGE_SIZE,
            total - (page - 1) * _CARIBBEANCOM_PAGE_SIZE,
        )
        if entry_count != expected_count:
            raise HTTPException(
                502,
                detail=(
                    f"Caribbeancom 第 {page} 页作品数量异常：预期 {expected_count} 条，实际解析到 {entry_count} 条"
                ),
            )
        collected.extend(rows)
    return collected


def _normalize_caribbeancom_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        number = row.get("MovieID")
        if not isinstance(number, str) or not re.fullmatch(r"[0-9]{6}-[0-9]{3}", number) or number in seen:
            continue
        seen.add(number)
        result.append(
            {
                "source": "caribbeancom",
                "number": number,
                "delivery_date": _normalize_delivery_date(row.get("Release")),
                "performers": _strings(row.get("ActressesJa")),
                "poster_url": row.get("Poster") if isinstance(row.get("Poster"), str) else None,
            }
        )
    return result


def _caribbeancom_actor_search_path(performer: str, page: int) -> str:
    try:
        encoded_name = quote_from_bytes(performer.strip().encode("euc_jp"), safe="")
    except UnicodeEncodeError as exc:
        raise HTTPException(400, detail="演员姓名包含 Caribbeancom 不支持的字符") from exc
    return f"/search/{encoded_name}/{page}.html"


async def _search_caribbeancom_source(runtime: RuntimeDep, performer: str, tag: str) -> list[dict[str, Any]]:
    if performer:
        rows = await _fetch_caribbeancom_pages(
            runtime,
            lambda page: _caribbeancom_actor_search_path(performer, page),
        )
    else:
        term = quote(tag.strip(), safe="")
        rows = await _fetch_caribbeancom_pages(
            runtime,
            lambda page: f"/listpages/{term}{page}.htm",
            require_caribbean_channel=False,
        )
    return _normalize_caribbeancom_rows(rows)


def _decode_heyzo_flight(html: str) -> list[str]:
    scripts = re.findall(
        r'self\.__next_f\.push\(\[1,("(?:\\.|[^"\\])*")\]\)',
        html,
    )
    payloads: list[str] = []
    for raw in scripts:
        try:
            payloads.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return payloads


def _parse_heyzo_page(html: str) -> tuple[list[dict[str, Any]], int, int, int]:
    payloads = _decode_heyzo_flight(html)
    if not payloads:
        raise HTTPException(502, detail="HEYZO 页面未包含可解析的 Next.js 数据")

    total_match = re.search(r'"totalCount"\s*:\s*(\d+)', html)
    per_page_match = re.search(r'"perPage"\s*:\s*(\d+)', html)
    page_match = re.search(r'"pageNumber"\s*:\s*(\d+)', html)
    if not (total_match and per_page_match and page_match):
        # Flight payloads contain escaped JSON; inspect decoded strings as well.
        combined = "\n".join(payloads)
        total_match = re.search(r'"totalCount"\s*:\s*(\d+)', combined)
        per_page_match = re.search(r'"perPage"\s*:\s*(\d+)', combined)
        page_match = re.search(r'"pageNumber"\s*:\s*(\d+)', combined)
    if not (total_match and per_page_match and page_match):
        raise HTTPException(502, detail="HEYZO 页面缺少分页元数据")
    total, per_page, page_number = (
        int(total_match.group(1)),
        int(per_page_match.group(1)),
        int(page_match.group(1)),
    )
    if per_page <= 0 or page_number <= 0:
        raise HTTPException(502, detail="HEYZO 分页元数据无效")

    movies: list[dict[str, Any]] = []
    for payload in payloads:
        marker = '"movies":'
        position = payload.find(marker)
        if position < 0:
            continue
        start = position + len(marker)
        try:
            value, _ = json.JSONDecoder().raw_decode(payload[start:].lstrip())
        except json.JSONDecodeError:
            continue
        if isinstance(value, list):
            movies.extend(item for item in value if isinstance(item, dict))
    if not movies and total:
        raise HTTPException(502, detail="HEYZO 页面作品列表解析失败")
    return movies, total, per_page, page_number


def _normalize_heyzo_movie(movie: dict[str, Any]) -> dict[str, Any] | None:
    raw_id = movie.get("movie_id")
    if raw_id is None or not str(raw_id).strip().isdecimal():
        return None
    digits = f"{int(str(raw_id).strip()):04d}"
    actors = movie.get("actors")
    performers = (
        list(
            dict.fromkeys(
                actor["actor_name"].strip()
                for actor in actors
                if isinstance(actor, dict) and isinstance(actor.get("actor_name"), str) and actor["actor_name"].strip()
            )
        )
        if isinstance(actors, list)
        else []
    )
    delivery_date = _normalize_delivery_date(movie.get("monthly_start_date"))
    return {
        "source": "heyzo",
        "number": f"HEYZO-{digits}",
        "delivery_date": delivery_date,
        "performers": performers,
        "poster_url": f"https://www.heyzo.com/contents/3000/{digits}/images/player_thumbnail.jpg",
    }


async def _fetch_heyzo_pages(runtime: RuntimeDep, kind: str, identifier: str) -> list[dict[str, Any]]:
    if kind not in {"actor", "category"} or not identifier.isdecimal():
        raise HTTPException(400, detail="HEYZO 查询 ID 无效")
    base = _SITE_BASES["heyzo"]
    first_url = f"{base}/listpages/{kind}_{identifier}_1"
    try:
        response = await runtime.web_client.request(
            "GET", first_url, headers={"Accept": "text/html", "Referer": base + "/"}, source="heyzo"
        )
        first_html = response.text
    except Exception as exc:
        raise HTTPException(502, detail=f"HEYZO 列表请求失败：{exc}") from exc
    first_rows, total, per_page, current_page = _parse_heyzo_page(first_html)
    if current_page != 1:
        raise HTTPException(502, detail="HEYZO 首页面分页编号异常")
    page_count = (total + per_page - 1) // per_page
    all_rows = list(first_rows)
    for page in range(2, page_count + 1):
        url = f"{base}/listpages/{kind}_{identifier}_{page}"
        try:
            response = await runtime.web_client.request(
                "GET", url, headers={"Accept": "text/html", "Referer": first_url}, source="heyzo"
            )
            rows, page_total, page_size, page_number = _parse_heyzo_page(response.text)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(502, detail=f"HEYZO 第 {page} 页请求失败：{exc}") from exc
        if page_number != page or page_total != total or page_size != per_page:
            raise HTTPException(502, detail=f"HEYZO 第 {page} 页分页信息不一致")
        all_rows.extend(rows)
    return all_rows


async def _search_heyzo_source(runtime: RuntimeDep, performer: str, tag: str) -> list[dict[str, Any]]:
    store = _heyzo_mapping_store(runtime)
    if performer:
        with store._lock:
            raw_id = store._read()["actors"].get(normalize_actor_name(performer))
        identifiers = store._ids(raw_id) if raw_id is not None else []
        if len(identifiers) > 1:
            raise HTTPException(409, detail=f"HEYZO 存在同名演员 ID 冲突：{performer}")
        if not identifiers:
            return []
        rows = await _fetch_heyzo_pages(runtime, "actor", identifiers[0])
    else:
        identifiers = store.get_tag_ids(tag)
        if not identifiers:
            return []
        rows = []
        for identifier in identifiers:
            rows.extend(await _fetch_heyzo_pages(runtime, "category", identifier))
    normalized = [_normalize_heyzo_movie(row) for row in rows]
    unique: dict[str, dict[str, Any]] = {}
    for scene in normalized:
        if scene is not None:
            unique.setdefault(scene["number"], scene)
    return list(unique.values())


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
        # 海报只能复用同一来源、同一番号的记录，不能跨来源借用。
        existing = existing_paths.get(key)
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
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 30,
    source: Annotated[list[StreamingSource] | None, Query()] = None,
    query: Annotated[str, Query(max_length=200)] = "",
    performer: Annotated[list[str] | None, Query()] = None,
) -> StreamingSceneListResponse:
    source = source or []
    performer = performer or []
    items, total = await repo.list_uncollected_streaming_scenes(
        offset=(page - 1) * per_page,
        limit=per_page,
        source=source,
        query=query,
        performer=performer,
    )
    responses = []
    for item in items:
        assert item.id is not None
        performers = [
            StreamingPerformerResponse(name=name, gender="unknown", actor_id=None) for name in item.performers or []
        ]
        responses.append(
            StreamingSceneResponse(
                id=item.id,
                number=item.number,
                source=cast(StreamingSource, item.source),
                delivery_date=_normalize_delivery_date(item.delivery_date),
                performers=performers,
                poster_url=(
                    "/api/uncollected-streaming/images/" + item.source + "/" + Path(item.poster_path).name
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
) -> dict[str, int | str]:
    performer, tag = req.performer.strip(), req.tag.strip()
    if bool(performer) == bool(tag):
        raise HTTPException(422, detail="演员和 TAG 必须且只能填写其中一项")
    if req.source == "caribbeancom":
        results_by_source = [await _search_caribbeancom_source(runtime, performer, tag)]
    elif req.source == "heyzo":
        results_by_source = [await _search_heyzo_source(runtime, performer, tag)]
    else:
        results_by_source = await asyncio.gather(
            *(
                _search_streaming_source(runtime, source, performer, tag)
                for source in ("10musume", "1pondo", "pacopacomama")
            )
        )
    scenes_by_number: dict[str, dict[str, Any]] = {}
    for source_scenes in results_by_source:
        for scene in source_scenes:
            scenes_by_number.setdefault(scene["number"], scene)
    scenes = list(scenes_by_number.values())
    if not scenes:
        raise HTTPException(404, detail="当前刮削源未找到可用作品；请检查演员映射或 TAG")
    existing = await repo.list_uncollected_streaming_poster_paths()
    collected_numbers = await repo.list_collected_streaming_numbers([scene["number"] for scene in scenes])
    existing_numbers_with_posters = {number for (_, number), path in existing.items() if path}
    downloadable_scenes = [
        scene
        for scene in scenes
        if scene["number"].upper() not in collected_numbers
        and (req.build_mode == "full" or scene["number"] not in existing_numbers_with_posters)
    ]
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
                "poster_path": existing.get((scene["source"], scene["number"])),
            },
        )
        for scene in scenes
    ]
    added, updated, already_listed, already_collected, replaced_paths = await repo.add_uncollected_streaming_scenes(
        saved,
        full_update=req.build_mode == "full",
    )
    if performer:
        await repo.record_uncollected_scene_actor_build(performer, req.source)
    if replaced_paths:
        _remove_streaming_poster_paths(runtime, replaced_paths)
    matched = len(scenes)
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
    path = runtime.config.cold.data_dir / "uncollected-scenes" / "streaming" / source / "posters" / filename
    if not path.is_file():
        raise HTTPException(404, detail="海报不存在")
    return FileResponse(
        path,
        media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
    )
