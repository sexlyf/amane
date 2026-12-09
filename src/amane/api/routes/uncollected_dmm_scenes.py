from __future__ import annotations

import asyncio
import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from ...enums import ActorGender
from ...mappings.dmm_identity_store import DmmIdentityMappingStore
from ...mappings.dmm_uncollected_store import DmmUncollectedMappingStore
from ...parsing.actor_name import normalize_actor_name
from ..deps import RepoDep, RuntimeDep

router = APIRouter(prefix="/uncollected-dmm-scenes", tags=["uncollected-dmm-scenes"])

_DMM_GRAPHQL_URL = "https://api.video.dmm.co.jp/graphql"
_DMM_PAGE_SIZE = 120


class DmmBuildRequest(BaseModel):
    performer: str = Field(default="", max_length=200)
    tag: str = Field(default="", max_length=500)
    build_mode: Literal["incremental", "full"] = "incremental"


class DmmIdentityMappingRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    id: str | None = Field(default=None, max_length=40)
    ids: list[str] = Field(default_factory=list, max_length=30)
    original_name: str | None = Field(default=None, max_length=200)


class DmmIdentityConflictRequest(BaseModel):
    group_id: int
    side: Literal["old", "new"]
    entry: dict[str, Any] | None = None


class DmmTagMappingRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    ids: list[str] = Field(min_length=1, max_length=30)
    original_name: str | None = Field(default=None, max_length=200)


class DmmPerformerResponse(BaseModel):
    name: str
    gender: Literal["female", "transgender_female", "male", "unknown"]
    actor_id: int | None = None


class DmmSceneResponse(BaseModel):
    id: int
    number: str
    delivery_date: str
    performers: list[DmmPerformerResponse]
    poster_url: str | None
    created_at: str


class DmmSceneListResponse(BaseModel):
    items: list[DmmSceneResponse]
    total: int
    page: int
    per_page: int


def _mapping_store(runtime: RuntimeDep) -> DmmUncollectedMappingStore:
    return DmmUncollectedMappingStore(runtime.config.cold.data_dir)


def _number_from_dmm_id(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"(\d*[a-z]+)(\d+)", value.strip(), re.IGNORECASE)
    if not match:
        return None
    prefix, raw_digits = match.groups()
    digits = raw_digits.lstrip("0") or "0"
    return f"{prefix.upper()}-{digits.zfill(3)}"


def _delivery_date(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", value.strip())
    if not match:
        return ""
    try:
        return date.fromisoformat(match.group(1)).isoformat()
    except ValueError:
        return ""


def _tag_expression(value: str) -> list[list[str]]:
    """逗号分隔 OR 组; 每组内空格分隔 AND 项."""
    return [
        [token.strip() for token in group.split() if token.strip()]
        for group in value.replace("，", ",").split(",")
        if group.strip()
    ]


def _graphql_query(offset: int, actress_id: str | None, genre_ids: list[str] | None) -> dict[str, Any]:
    filters: list[str] = []
    if actress_id:
        filters.append(f'actressIds: {{ ids: [{{ id: "{actress_id}" }}], op: AND }}')
    if genre_ids:
        ordered_ids = sorted(dict.fromkeys(genre_ids), key=int)
        ids = ", ".join(f'{{ id: "{identifier}" }}' for identifier in ordered_ids)
        filters.append(f"genreIds: {{ ids: [{ids}], op: OR }}")
    filter_arg = f", filter: {{ {', '.join(filters)} }}" if filters else ""
    query = f"""
query DmmUncollectedScenes {{
  legacySearchPPV(
    floor: AV,
    sort: RECOMMENDED,
    limit: {_DMM_PAGE_SIZE},
    offset: {offset}{filter_arg}
  ) {{
    result {{
      contents {{
        id
        deliveryStartAt
        actresses {{ id name }}
        packageImage {{ mediumUrl }}
      }}
      pageInfo {{ offset limit hasNext totalCount }}
    }}
  }}
}}
"""
    return {"operationName": "DmmUncollectedScenes", "variables": {}, "query": query}


async def _fetch_dmm_pages(
    runtime: RuntimeDep,
    store: DmmUncollectedMappingStore,
    *,
    actress_id: str | None,
    genre_ids: list[str] | None,
) -> dict[str, dict[str, Any]]:
    offset = 0
    scenes: dict[str, dict[str, Any]] = {}
    while True:
        site_config = runtime.config.hot.scraping.site_config.get("dmm")
        cookies = {"age_check_done": "1", **(site_config.cookie if site_config is not None else {})}
        try:
            response = await runtime.web_client.request(
                "POST",
                _DMM_GRAPHQL_URL,
                json=_graphql_query(offset, actress_id, genre_ids),
                headers={
                    "Content-Type": "application/json",
                    "Origin": "https://video.dmm.co.jp",
                    "Referer": "https://video.dmm.co.jp/av/list/",
                    "Accept-Language": "ja-JP,ja;q=0.9",
                },
                cookies=cookies,
                source="dmm",
            )
        except Exception as exc:
            raise HTTPException(502, detail=f"DMM GraphQL 请求失败：{exc}") from exc
        try:
            payload = response.json()
        except Exception as exc:
            raise HTTPException(502, detail=f"DMM GraphQL 返回了无效 JSON：{exc}") from exc
        if not isinstance(payload, dict):
            raise HTTPException(502, detail="DMM GraphQL 返回格式错误")
        errors = payload.get("errors")
        if errors:
            message = errors[0].get("message") if isinstance(errors[0], dict) else str(errors[0])
            raise HTTPException(502, detail=f"DMM GraphQL 查询失败：{message}")
        data = payload.get("data")
        search = data.get("legacySearchPPV") if isinstance(data, dict) else None
        result = search.get("result") if isinstance(search, dict) else None
        contents = result.get("contents") if isinstance(result, dict) else None
        page_info = result.get("pageInfo") if isinstance(result, dict) else None
        if not isinstance(contents, list) or not isinstance(page_info, dict):
            raise HTTPException(502, detail="DMM GraphQL 响应缺少作品列表或分页信息")

        for item in contents:
            if not isinstance(item, dict):
                continue
            number = _number_from_dmm_id(item.get("id"))
            if not number:
                continue
            raw_actresses = item.get("actresses")
            actresses = raw_actresses if isinstance(raw_actresses, list) else []
            normalized_actresses = [
                {"id": actor.get("id"), "name": actor.get("name")} for actor in actresses if isinstance(actor, dict)
            ]
            store.remember_actors(normalized_actresses)
            image = item.get("packageImage")
            medium_url = image.get("mediumUrl") if isinstance(image, dict) else None
            scenes.setdefault(
                number,
                {
                    "number": number,
                    "delivery_date": _delivery_date(item.get("deliveryStartAt")),
                    "performers": list(
                        dict.fromkeys(
                            normalize_actor_name(name)
                            for actor in normalized_actresses
                            if isinstance((name := actor.get("name")), str) and normalize_actor_name(name)
                        )
                    ),
                    "poster_url": medium_url if isinstance(medium_url, str) and medium_url.strip() else None,
                },
            )

        has_next = page_info.get("hasNext")
        if has_next is True and not contents:
            raise HTTPException(502, detail="DMM 分页标记存在下一页，但当前页没有作品")
        if has_next is False:
            break
        if has_next is not True:
            total_count = page_info.get("totalCount")
            next_offset = page_info.get("offset")
            current_limit = page_info.get("limit") or _DMM_PAGE_SIZE
            if (
                isinstance(total_count, int)
                and isinstance(next_offset, int)
                and next_offset + current_limit >= total_count
            ):
                break
            if len(contents) < _DMM_PAGE_SIZE:
                break
        offset += _DMM_PAGE_SIZE
        if offset > 2_000_000:
            raise HTTPException(502, detail="DMM 分页异常，已停止继续请求")
    return scenes


async def _search_dmm_scenes(
    req: DmmBuildRequest,
    runtime: RuntimeDep,
    store: DmmUncollectedMappingStore,
) -> dict[str, dict[str, Any]]:
    performer = req.performer.strip()
    tag_text = req.tag.strip()
    if not performer and not tag_text:
        raise HTTPException(422, detail="演员、TAG 至少填写一项")
    if any(separator in performer for separator in (",", "，", "、")):
        raise HTTPException(422, detail="一次只能检索一位演员")

    actress_id: str | None = None
    if performer:
        try:
            actress_id = store.resolve_actor(performer)
        except ValueError as exc:
            raise HTTPException(409, detail=str(exc)) from exc
        if actress_id is None:
            raise HTTPException(
                422, detail=f"演员尚未建立 DMM ID 映射：{performer}；请先通过 DMM 正常刮削或 TAG 检索建立映射"
            )

    if not tag_text:
        return await _fetch_dmm_pages(runtime, store, actress_id=actress_id, genre_ids=None)

    expression = _tag_expression(tag_text)
    if not expression:
        raise HTTPException(422, detail="TAG 检索条件不能为空")
    mapped_groups: list[list[list[str]]] = []
    missing: list[str] = []
    for group in expression:
        mapped_terms: list[list[str]] = []
        for name in group:
            ids = store.get_tag_ids(name)
            if not ids:
                missing.append(name)
            else:
                mapped_terms.append(ids)
        mapped_groups.append(mapped_terms)
    if missing:
        raise HTTPException(422, detail=f"以下 TAG 尚未建立 DMM 映射：{'、'.join(dict.fromkeys(missing))}")

    # 每个中文 TAG 对应的多个 DMM ID 先按 OR 查询；同一空格组中的 TAG 通过结果交集实现 AND，
    # 逗号分隔的组通过结果并集实现 OR，避免把不同层级的逻辑错误地压成一个全局运算符。
    combined: dict[str, dict[str, Any]] = {}
    for group in mapped_groups:
        term_results = [await _fetch_dmm_pages(runtime, store, actress_id=actress_id, genre_ids=ids) for ids in group]
        if not term_results:
            continue
        group_result = term_results[0]
        for next_result in term_results[1:]:
            group_result = {number: item for number, item in group_result.items() if number in next_result}
        combined.update(group_result)
    return combined


async def _download_posters(
    scenes: dict[str, dict[str, Any]],
    runtime: RuntimeDep,
    existing_paths: dict[str, str | None],
    *,
    full_update: bool,
) -> list[dict[str, Any]]:
    data_dir = runtime.config.cold.data_dir
    poster_dir = data_dir / "uncollected-scenes" / "dmm" / "posters"
    semaphore = asyncio.Semaphore(8)

    async def save_one(scene: dict[str, Any]) -> dict[str, Any]:
        number = scene["number"]
        existing_path = existing_paths.get(number)
        if not full_update and existing_path:
            return {**scene, "poster_path": existing_path}
        image_url = scene.get("poster_url")
        if not image_url:
            return {**scene, "poster_path": existing_path}
        filename = hashlib.sha256(number.encode("utf-8")).hexdigest() + ".jpg"
        destination = poster_dir / filename
        temporary = poster_dir / (filename + ".download")
        async with semaphore:
            ok = await runtime.web_client.download(
                image_url,
                temporary,
                max_bytes=20 * 1024 * 1024,
                source="dmm",
            )
        if not ok:
            temporary.unlink(missing_ok=True)
            return {**scene, "poster_path": existing_path}
        temporary.replace(destination)
        return {
            **scene,
            "poster_path": str(destination.relative_to(data_dir)),
        }

    return await asyncio.gather(*(save_one(scene) for scene in scenes.values()))


def _remove_poster_paths(runtime: RuntimeDep, paths: list[str]) -> None:
    data_dir = runtime.config.cold.data_dir.resolve()
    for raw_path in paths:
        path = (data_dir / raw_path).resolve()
        try:
            path.relative_to((data_dir / "uncollected-scenes" / "dmm" / "posters").resolve())
        except ValueError:
            continue
        path.unlink(missing_ok=True)


@router.get("", include_in_schema=False)
async def list_dmm_uncollected_scenes(
    repo: RepoDep,
    runtime: RuntimeDep,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 30,
    query: Annotated[str, Query(max_length=200)] = "",
    performer: Annotated[list[str] | None, Query()] = None,
    number_prefix: Annotated[list[str] | None, Query()] = None,
) -> DmmSceneListResponse:
    performer = performer or []
    number_prefix = number_prefix or []
    items, total = await repo.list_uncollected_dmm_scenes(
        offset=(page - 1) * per_page,
        limit=per_page,
        query=query,
        performer=performer,
        number_prefix=number_prefix,
    )
    names = list(dict.fromkeys(name for item in items for name in item.performers or []))
    local_actor_by_name = await repo.get_actor_profiles_by_names_or_aliases(names) if names else {}
    return DmmSceneListResponse(
        items=[
            DmmSceneResponse(
                id=item.id or 0,
                number=item.number,
                delivery_date=_delivery_date(item.delivery_date),
                performers=[
                    DmmPerformerResponse(
                        name=name,
                        gender=(
                            profile[1].value
                            if (profile := local_actor_by_name.get(name)) is not None
                            and profile[1]
                            in {
                                ActorGender.FEMALE,
                                ActorGender.TRANSGENDER_FEMALE,
                                ActorGender.MALE,
                            }
                            else "unknown"
                        ),
                        actor_id=profile[0] if profile is not None else None,
                    )
                    for name in (item.performers or [])
                ],
                poster_url=(
                    "/api/uncollected-dmm-scenes/images/" + Path(item.poster_path).name if item.poster_path else None
                ),
                created_at=item.created_at.isoformat(),
            )
            for item in items
        ],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.get("/facets", include_in_schema=False)
async def dmm_uncollected_facets(repo: RepoDep) -> dict[str, list[str]]:
    performers, number_prefixes = await repo.list_uncollected_dmm_facets()
    return {"performers": performers, "number_prefixes": number_prefixes}


@router.get("/tag-mappings", include_in_schema=False)
async def list_dmm_tag_mappings(runtime: RuntimeDep) -> dict[str, Any]:
    return {"items": _mapping_store(runtime).list_tags()}


@router.put("/tag-mappings", include_in_schema=False)
async def save_dmm_tag_mapping(req: DmmTagMappingRequest, runtime: RuntimeDep) -> dict[str, Any]:
    try:
        _mapping_store(runtime).save_tag(req.name, req.ids, req.original_name)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    return {"name": req.name.strip(), "ids": list(dict.fromkeys(value.strip() for value in req.ids))}


@router.delete("/tag-mappings/{name}", include_in_schema=False)
async def delete_dmm_tag_mapping(name: str, runtime: RuntimeDep) -> dict[str, bool]:
    if not _mapping_store(runtime).delete_tag(name):
        raise HTTPException(404, detail="DMM TAG 映射不存在")
    return {"deleted": True}


def _identity_store(runtime: RuntimeDep) -> DmmIdentityMappingStore:
    return DmmIdentityMappingStore(runtime.config.cold.data_dir)


class JSONObjectPairs(list):
    """Keep duplicate JSON keys so same-name imports can be reviewed as conflicts."""


def _identity_rows(kind: str, payload: Any) -> list[tuple[Any, Any]]:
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
            result.append((row.get("name"), row.get("id") if kind == "actors" else row.get("ids")))
        return result
    raise ValueError("JSON 导入内容必须是映射对象或映射数组")


def _read_dmm_mapping_xlsx(raw: bytes) -> list[tuple[str, str]]:
    ns = {
        "a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
        "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    }
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            workbook = ET.fromstring(archive.read("xl/workbook.xml"))
            rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
            rel_ns = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
            first_sheet = workbook.find("a:sheets/a:sheet", ns)
            if first_sheet is None:
                raise ValueError("Excel 文件没有工作表")
            rel_id = first_sheet.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            target = next(
                (
                    item.attrib.get("Target", "")
                    for item in rels.findall("r:Relationship", rel_ns)
                    if item.attrib.get("Id") == rel_id
                ),
                "worksheets/sheet1.xml",
            )
            sheet_path = target.lstrip("/") if target.startswith("/") else "xl/" + target
            shared: list[str] = []
            if "xl/sharedStrings.xml" in archive.namelist():
                shared_root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                shared = ["".join(node.itertext()) for node in shared_root.findall("a:si", ns)]
            sheet = ET.fromstring(archive.read(sheet_path))
            rows: list[tuple[str, str]] = []
            for row in sheet.findall(".//a:sheetData/a:row", ns):
                values: dict[int, str] = {}
                for cell in row.findall("a:c", ns):
                    ref = cell.attrib.get("r", "")
                    column = 0
                    for char in ref:
                        if not char.isalpha():
                            break
                        column = column * 26 + ord(char.upper()) - 64
                    column -= 1
                    if column not in (0, 1):
                        continue
                    value_node = cell.find("a:v", ns)
                    value = "" if value_node is None else value_node.text or ""
                    if cell.attrib.get("t") == "s" and value:
                        value = shared[int(value)]
                    elif cell.attrib.get("t") == "inlineStr":
                        inline = cell.find("a:is", ns)
                        value = "".join(inline.itertext()) if inline is not None else ""
                    values[column] = value.strip()
                if values.get(0) and values.get(1):
                    rows.append((values[0], values[1]))
            # Ignore a conventional first-row header when present.
            if rows and rows[0][0] in {"演员名称", "演员", "name"} and rows[0][1].lower() in {"id", "编号"}:
                rows = rows[1:]
            return rows
    except (KeyError, zipfile.BadZipFile, ET.ParseError, ValueError, IndexError) as exc:
        raise ValueError(f"Excel 文件解析失败：{exc}") from exc


@router.get("/mapping-admin/{kind}", include_in_schema=False)
async def list_dmm_identity_mappings(
    kind: Literal["actors", "tags"], runtime: RuntimeDep, search: str = "", limit: int = 30, offset: int = 0
):
    try:
        return _identity_store(runtime).list_entries(kind, search, limit, offset)
    except ValueError as exc:
        raise HTTPException(500, detail=str(exc)) from exc


@router.put("/mapping-admin/{kind}", include_in_schema=False)
async def save_dmm_identity_mapping(
    kind: Literal["actors", "tags"], req: DmmIdentityMappingRequest, runtime: RuntimeDep
):
    try:
        return _identity_store(runtime).save(
            kind, req.name, [req.id] if kind == "actors" else req.ids, req.original_name
        )
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.delete("/mapping-admin/{kind}/{name}", include_in_schema=False)
async def delete_dmm_identity_mapping(
    kind: Literal["actors", "tags"],
    name: str,
    runtime: RuntimeDep,
    identifier: Annotated[str | None, Query()] = None,
):
    if not _identity_store(runtime).delete(kind, name, identifier):
        raise HTTPException(404, detail="映射不存在")
    return {"deleted": True}


@router.get("/mapping-admin/{kind}/conflicts", include_in_schema=False)
async def list_dmm_identity_conflicts(kind: Literal["actors", "tags"], runtime: RuntimeDep):
    return _identity_store(runtime).list_conflicts(kind)


@router.put("/mapping-admin/{kind}/conflicts", include_in_schema=False)
async def update_dmm_identity_conflict(
    kind: Literal["actors", "tags"], req: DmmIdentityConflictRequest, runtime: RuntimeDep
):
    try:
        return _identity_store(runtime).update_conflict(kind, req.group_id, req.side, req.entry)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.post("/mapping-admin/{kind}/conflicts/save", include_in_schema=False)
async def save_dmm_identity_conflict(
    kind: Literal["actors", "tags"], req: DmmIdentityConflictRequest, runtime: RuntimeDep
):
    if req.entry is None:
        raise HTTPException(400, detail="冲突记录不能为空")
    try:
        return _identity_store(runtime).save_conflict(kind, req.group_id, req.side, req.entry)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.post("/mapping-admin/{kind}/conflicts/clear", include_in_schema=False)
async def clear_dmm_identity_conflicts(kind: Literal["actors", "tags"], runtime: RuntimeDep):
    _identity_store(runtime).clear_conflicts(kind)
    return {"cleared": True}


@router.get("/mapping-admin/{kind}/export", include_in_schema=False)
async def export_dmm_identity_mappings(kind: Literal["actors", "tags"], runtime: RuntimeDep):
    filename = "dmm_uncollected_mappings.json"
    return JSONResponse(
        _identity_store(runtime).export_data(kind),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/mapping-admin/{kind}/import", include_in_schema=False)
async def import_dmm_identity_mappings(
    kind: Literal["actors", "tags"],
    request: Request,
    runtime: RuntimeDep,
    mode: Annotated[Literal["merge", "replace"], Query()] = "merge",
):
    try:
        raw = await request.body()
        payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=JSONObjectPairs)
        return _identity_store(runtime).import_rows(kind, _identity_rows(kind, payload), mode)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(400, detail=f"JSON 导入失败：{exc}") from exc


@router.post("/mapping-admin/actors/import-excel", include_in_schema=False)
async def import_dmm_actor_mappings_excel(
    runtime: RuntimeDep,
    file: Annotated[UploadFile, File()],
    mode: Annotated[Literal["merge", "replace"], Query()] = "merge",
):
    try:
        if not file.filename or not file.filename.lower().endswith(".xlsx"):
            raise ValueError("请选择 .xlsx 格式的 Excel 文件")
        rows = _read_dmm_mapping_xlsx(await file.read())
        return _identity_store(runtime).import_rows("actors", rows, mode)
    except ValueError as exc:
        raise HTTPException(400, detail=f"Excel 导入失败：{exc}") from exc


@router.get("/images/{filename}", include_in_schema=False)
async def get_dmm_uncollected_poster(filename: str, runtime: RuntimeDep) -> FileResponse:
    if not re.fullmatch(r"[a-f0-9]{64}\.jpg", filename):
        raise HTTPException(404, detail="海报不存在")
    path = runtime.config.cold.data_dir / "uncollected-scenes" / "dmm" / "posters" / filename
    if not path.is_file():
        raise HTTPException(404, detail="海报不存在")
    return FileResponse(path, media_type="image/jpeg")


@router.post("/build", include_in_schema=False)
async def build_dmm_uncollected_scenes(
    req: DmmBuildRequest,
    runtime: RuntimeDep,
    repo: RepoDep,
) -> dict[str, int | str]:
    store = _mapping_store(runtime)
    results = await _search_dmm_scenes(req, runtime, store)
    existing_numbers = await repo.list_uncollected_dmm_numbers()
    collected_numbers = await repo.list_collected_dmm_numbers(list(results))
    existing_paths = (
        {
            item.number.upper(): item.poster_path
            for item in (
                await repo.list_uncollected_dmm_scenes(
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
    added, updated, already_listed, already_collected, replaced_paths = await repo.add_uncollected_dmm_scenes(
        saved,
        full_update=req.build_mode == "full",
    )
    if req.performer.strip():
        await repo.record_uncollected_scene_actor_build(req.performer, "dmm")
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
async def delete_dmm_uncollected_scene(
    number: str,
    repo: RepoDep,
    runtime: RuntimeDep,
) -> dict[str, bool]:
    deleted, poster_path = await repo.delete_uncollected_dmm_scene(number)
    if deleted and poster_path:
        _remove_poster_paths(runtime, [poster_path])
    return {"deleted": deleted}


@router.post("/refresh", include_in_schema=False)
async def refresh_dmm_uncollected_scenes(repo: RepoDep, runtime: RuntimeDep) -> dict[str, int]:
    deleted, paths = await repo.prune_collected_uncollected_dmm_scenes()
    if paths:
        _remove_poster_paths(runtime, paths)
    return {"deleted": deleted}
