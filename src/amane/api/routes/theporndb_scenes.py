import asyncio
import hashlib
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException
from httpx2 import AsyncClient, Timeout
from pydantic import BaseModel, Field

from ...enums import ActorGender, SiteName
from ...media.resource_refs import invalidate_removed_resource_urls
from ..deps import RepoDep, RuntimeDep

router = APIRouter(prefix="/theporndb-scenes", tags=["theporndb-scenes"])


class SceneSearchRequest(BaseModel):
    query: str = Field(default="", max_length=200)
    studio: str = Field(default="", max_length=200)
    date: str = Field(default="", max_length=40)


class SceneSearchFilterRequest(BaseModel):
    query: str = Field(default="", max_length=200)
    date: str = Field(default="", max_length=40)
    studio: str = Field(default="", max_length=200)
    performer: str = Field(default="", max_length=200)
    tag: str = Field(default="", max_length=200)
    record_actor_name: str = Field(default="", max_length=200)


_PERFORMER_GENDER: dict[str, str] = {
    "FEMALE": "female",
    "INTERSEX": "intersex",
    "MALE": "male",
    "NON BINARY": "non_binary",
    "TRANSGENDER FEMALE": "transgender_female",
    "TRANSGENDER MALE": "transgender_male",
    "UNKNOWN": "unknown",
}


def _official_gender(performer: dict[str, Any]) -> str | None:
    """返回官方明确提供的性别; None 仅表示官方没有提供该字段."""
    extras = performer.get("extras")
    value = extras.get("gender") if isinstance(extras, dict) else None
    if not isinstance(value, str) or not value.strip():
        value = performer.get("gender")
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.strip().upper().replace("_", " ")
    return _PERFORMER_GENDER.get(normalized, "unknown")


def _performer_entries(scene: dict[str, Any]) -> list[dict[str, Any]]:
    raw = scene.get("performers")
    if not isinstance(raw, list):
        return []
    result: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        performer = item.get("performer")
        if not isinstance(performer, dict):
            performer = item
        name = performer.get("name") or item.get("as")
        if not isinstance(name, str) or not name.strip():
            continue
        official_gender = _official_gender(performer)
        if official_gender is None and performer is not item:
            # ThePornDB 不同响应形态可能把性别放在外层关联对象.
            official_gender = _official_gender(item)
        result.append({"name": name.strip(), "official_gender": official_gender})
    return result


def _tag_names(scene: dict[str, Any]) -> list[str]:
    raw = scene.get("tags")
    if not isinstance(raw, list):
        return []
    names: list[str] = []
    for item in raw:
        name = item.get("name") if isinstance(item, dict) else item
        if isinstance(name, str) and name.strip():
            names.append(name.strip())
    return list(dict.fromkeys(names))


def _image_url(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, dict):
        for key in ("url", "full", "large", "medium", "small", "image"):
            result = _image_url(value.get(key))
            if result:
                return result
    return None


def _scene_cover_image(scene: dict[str, Any]) -> str | None:
    """兼容 GraphQL images 与 REST 场景列表提供的封面字段."""
    images = scene.get("images")
    if isinstance(images, list):
        for item in images:
            result = _image_url(item)
            if result:
                return result

    # REST /scenes 同时提供站点原图和 ThePornDB 自有封面; 优先使用自有封面,
    # 避免站点原图的防盗链或访问限制导致未收录卡片封面失效.
    for key in ("posters", "poster", "poster_image", "image", "back_image", "background"):
        result = _image_url(scene.get(key))
        if result:
            return result
    return None


async def _resolve_exact_tag(client: AsyncClient, token: str, name: str) -> dict[str, str] | None:
    data = await _fetch_api_pages(
        client,
        "https://api.theporndb.net/tags",
        {"q": name},
        {"Authorization": f"Bearer {token}"},
        error_detail="ThePornDB TAG 搜索返回了无效响应",
    )
    matches = [item for item in data if item.get("name") == name]
    unique: dict[str, dict[str, Any]] = {}
    for item in matches:
        identifier = str(item.get("_id") or item.get("id") or item.get("uuid") or "")
        if identifier:
            unique[identifier] = item
    if not unique:
        return None
    if len(unique) > 1:
        raise HTTPException(422, detail=f"ThePornDB 中存在多个完全匹配的 TAG：{name}")
    identifier = next(iter(unique))
    return {identifier: name}


_API_PAGE_SIZE = 25


async def _fetch_api_pages(
    client: AsyncClient,
    endpoint: str,
    params: dict[str, Any],
    headers: dict[str, str],
    *,
    error_detail: str,
) -> list[dict[str, Any]]:
    """读取 ThePornDB REST 搜索的全部分页；任何一页失败都不返回不完整结果."""
    # ThePornDB 搜索分页统一固定为 25 条, 不允许调用方覆盖.
    page_size = _API_PAGE_SIZE
    page = 1
    items: list[dict[str, Any]] = []
    while True:
        response = await client.get(
            endpoint,
            params={**params, "per_page": page_size, "page": page},
            headers=headers,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise HTTPException(502, detail=error_detail)
        batch = [item for item in payload["data"] if isinstance(item, dict)]
        items.extend(batch)

        meta = payload.get("meta")
        pagination = meta.get("pagination") if isinstance(meta, dict) else None
        last_page = meta.get("last_page") if isinstance(meta, dict) else None
        if type(last_page) is not int and isinstance(pagination, dict):
            last_page = pagination.get("last_page") or pagination.get("total_pages")
        if type(last_page) is int and last_page > 0:
            if page >= last_page:
                break
        elif len(batch) < page_size:
            break
        page += 1
    return items


async def _resolve_exact_site(client: AsyncClient, token: str, name: str) -> int | None:
    data = await _fetch_api_pages(
        client,
        "https://api.theporndb.net/sites",
        {"q": name},
        {"Authorization": f"Bearer {token}"},
        error_detail="ThePornDB 制作商搜索返回了无效响应",
    )
    matches = [item for item in data if item.get("name") == name and item.get("id") is not None]
    unique = {int(item["id"]) for item in matches}
    if not unique:
        return None
    if len(unique) > 1:
        raise HTTPException(422, detail=f"ThePornDB 中存在多个完全匹配的制作商：{name}")
    return next(iter(unique))


async def _resolve_exact_performer(client: AsyncClient, token: str, name: str) -> tuple[int, str] | None:
    """按演员名称或官方别名解析唯一 ThePornDB 演员 ID, 不将名称用于场景通用搜索."""
    data = await _fetch_api_pages(
        client,
        "https://api.theporndb.net/performers",
        {"q": name},
        {"Authorization": f"Bearer {token}"},
        error_detail="ThePornDB 演员搜索返回了无效响应",
    )
    unique: dict[int, dict[str, Any]] = {}
    for item in data:
        aliases = item.get("aliases")
        exact_alias = isinstance(aliases, list) and name in aliases
        if item.get("name") != name and not exact_alias:
            continue

        raw_id = item.get("_id")
        if isinstance(raw_id, str) and raw_id.isdecimal():
            raw_id = int(raw_id)
        if type(raw_id) is not int:
            raise HTTPException(502, detail=f"ThePornDB 演员资料缺少有效的数字 ID：{name}")

        canonical_name = item.get("name")
        if not isinstance(canonical_name, str) or not canonical_name.strip():
            raise HTTPException(502, detail=f"ThePornDB 演员资料缺少正式名称：{name}")
        unique[raw_id] = item

    if not unique:
        return None
    if len(unique) > 1:
        raise HTTPException(422, detail=f"ThePornDB 中存在多个完全匹配的演员身份：{name}")
    performer_id, performer = next(iter(unique.items()))
    return performer_id, performer["name"].strip()


_SCENE_GRAPHQL_FIELDS = """
    id title code date duration director details
    studio { name }
    tags { name }
    performers { as performer { name gender } }
    images { url }
"""

_FIND_SCENE_QUERY = f"""
query FindScene($id: ID!) {{
  findScene(id: $id) {{{_SCENE_GRAPHQL_FIELDS}
  }}
}}"""


async def _fetch_scene_graphql(
    client: AsyncClient,
    scene_id: str,
    headers: dict[str, str],
) -> dict[str, Any] | None:
    """通过正式刮削使用的 ThePornDB GraphQL findScene 获取完整场景和原始 images.url."""
    # ThePornDB GraphQL 对短时间内的详情请求会返回 429; 尊重 Retry-After,
    # 并对未提供该头的响应使用递增等待. 最多尝试 4 次, 不无限重试.
    response = None
    for attempt in range(4):
        response = await client.post(
            "https://theporndb.net/graphql",
            json={"query": _FIND_SCENE_QUERY, "variables": {"id": scene_id}},
            headers=headers,
        )
        if getattr(response, "status_code", None) != 429:
            break
        if attempt == 3:
            response.raise_for_status()
        raw_retry_after = getattr(response, "headers", {}).get("Retry-After")
        try:
            delay = float(raw_retry_after) if raw_retry_after is not None else 2**attempt
        except (TypeError, ValueError):
            delay = 2**attempt
        await asyncio.sleep(min(max(delay, 1.0), 30.0))
    assert response is not None
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise HTTPException(502, detail="ThePornDB GraphQL 返回了无效响应")
    if payload.get("errors"):
        raise HTTPException(502, detail="ThePornDB GraphQL 场景详情查询失败")
    data = payload.get("data")
    scene = data.get("findScene") if isinstance(data, dict) else None
    return scene if isinstance(scene, dict) else None


async def _fetch_scene_pages(
    client: AsyncClient,
    params: dict[str, Any],
    headers: dict[str, str],
) -> list[dict[str, Any]]:
    """读取 ThePornDB 场景搜索的全部分页，统一每页 25 条."""
    return await _fetch_api_pages(
        client,
        "https://api.theporndb.net/scenes",
        params,
        headers,
        error_detail="ThePornDB 返回了无效响应",
    )


def _scene_studio_name(scene: dict[str, Any]) -> str:
    for key in ("site", "studio"):
        value = scene.get(key)
        if isinstance(value, dict) and isinstance(value.get("name"), str):
            return value["name"]
        if isinstance(value, str):
            return value
    return ""


def _scene_site_id(scene: dict[str, Any]) -> int | None:
    value = scene.get("site_id")
    if value is None:
        for key in ("site", "studio"):
            nested = scene.get(key)
            if isinstance(nested, dict):
                value = nested.get("id")
                if value is not None:
                    break
    try:
        return int(value) if value is not None else None
    except TypeError, ValueError:
        return None


def _normalize_scene_date(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip().split("T", 1)[0].replace(".", "-").replace("/", "-")


def _matches_manual_scene(scene: dict[str, Any], *, title: str, studio: str, studio_id: int | None, date: str) -> bool:
    scene_title = scene.get("title")
    if title and (not isinstance(scene_title, str) or title.casefold() not in scene_title.casefold()):
        return False
    if studio:
        scene_studio = _scene_studio_name(scene)
        if scene_studio:
            if scene_studio != studio:
                return False
        elif _scene_site_id(scene) != studio_id:
            return False
    return not (date and _normalize_scene_date(scene.get("date")) != date)


def _matches_uncollected_scene(
    scene: dict[str, Any], *, performer: str, studio: str, studio_id: int | None, tag: str
) -> bool:
    if performer and not any(item["name"] == performer for item in _performer_entries(scene)):
        return False
    if studio:
        scene_studio = _scene_studio_name(scene)
        if scene_studio:
            if scene_studio != studio:
                return False
        elif _scene_site_id(scene) != studio_id:
            return False
    return not (tag and tag not in _tag_names(scene))


async def _fetch_matching_scene_details(
    client: AsyncClient, params: dict[str, Any], headers: dict[str, str], matches: Callable[[dict[str, Any]], bool]
) -> list[dict[str, Any] | None]:
    """先筛选 REST 候选, 仅对本地匹配项请求 GraphQL 详情."""
    candidates = await _fetch_scene_pages(client, params, headers)
    matched_by_id: dict[str, dict[str, Any]] = {}
    for scene in candidates:
        if not matches(scene):
            continue
        scene_id = scene.get("id")
        if scene_id is not None and str(scene_id):
            matched_by_id.setdefault(str(scene_id), scene)

    # 详情查询逐个执行, 避免一轮搜索同时向 GraphQL 发出多个请求触发 429.
    semaphore = asyncio.Semaphore(1)

    async def fetch_detail(scene_id: str) -> dict[str, Any] | None:
        async with semaphore:
            return await _fetch_scene_graphql(client, scene_id, headers)

    details = await asyncio.gather(*(fetch_detail(scene_id) for scene_id in matched_by_id))
    # GraphQL 详情是封面来源; 再核对一次, 防止 REST 候选与详情数据不一致时下载非匹配封面.
    return [scene for scene in details if scene is not None and matches(scene)]


async def _format_scene_results(
    graphql_scenes: list[dict[str, Any] | None], repo: RepoDep
) -> dict[str, list[dict[str, Any]]]:
    scenes_by_id: dict[str, dict[str, Any]] = {}
    for scene in graphql_scenes:
        if scene is not None and scene.get("id"):
            scenes_by_id.setdefault(str(scene["id"]), scene)

    # 性别显示继续读取本地演员档案; 这不参与本次演员检索匹配.
    performer_names = list(
        dict.fromkeys(item["name"] for scene in scenes_by_id.values() for item in _performer_entries(scene))
    )
    local_gender_by_name = await repo.get_actor_genders_by_names_or_aliases(performer_names) if performer_names else {}

    result = [
        {
            "id": str(scene["id"]),
            "title": scene.get("title") or "",
            "date": scene.get("date") or "",
            "duration": scene.get("duration"),
            "studio": _scene_studio_name(scene),
            "performers": [
                {
                    "name": item["name"],
                    "gender": local_gender_by_name.get(item["name"], ActorGender.UNKNOWN).value,
                    "official_gender": item.get("official_gender"),
                }
                for item in _performer_entries(scene)
            ],
            "tags": _tag_names(scene),
            "image": _scene_cover_image(scene),
        }
        for scene in scenes_by_id.values()
    ]
    return {"items": result}


async def _search_manual_scenes(
    req: SceneSearchRequest, runtime: RuntimeDep, repo: RepoDep
) -> dict[str, list[dict[str, Any]]]:
    """指定刮削: 标题包含、制作商精确、日期精确, 已填写条件按 AND 匹配."""
    title = req.query.strip()
    studio = req.studio.strip()
    date = _normalize_scene_date(req.date)
    if not any((title, studio, date)):
        raise HTTPException(422, detail="标题、制作商或日期至少填写一项")

    cfg = runtime.config.hot.scraping.site_config.get(str(SiteName.THEPORNDB))
    token = cfg.api_token if cfg else None
    if not token:
        raise HTTPException(503, detail="未配置 ThePornDB API Token")

    headers = {"Authorization": f"Bearer {token}"}
    try:
        async with AsyncClient(
            proxy=runtime.config.hot.network.proxy, timeout=Timeout(30), follow_redirects=True
        ) as client:
            site_id = await _resolve_exact_site(client, token, studio) if studio else None
            if studio and site_id is None:
                return {"items": []}

            params: dict[str, Any] = {"orderBy": "most_relevant" if title else "recently_released"}
            if title:
                params["q"] = title
            if date:
                params["date"] = date
            if site_id is not None:
                params["site_id"] = site_id

            graphql_scenes = await _fetch_matching_scene_details(
                client,
                params,
                headers,
                lambda scene: _matches_manual_scene(scene, title=title, studio=studio, studio_id=site_id, date=date),
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, detail=f"ThePornDB 搜索请求失败：{exc}") from exc

    return await _format_scene_results(graphql_scenes, repo)


async def _search_uncollected_scenes(
    req: SceneSearchFilterRequest, runtime: RuntimeDep, repo: RepoDep
) -> dict[str, list[dict[str, Any]]]:
    """未收录建档: 演员、制作商、TAG 仅匹配本次输入值, 已填写条件按 AND 匹配."""
    studio = req.studio.strip()
    performer = req.performer.strip()
    tag = req.tag.strip()
    if not any((studio, performer, tag)):
        raise HTTPException(422, detail="制作商、演员或 TAG 至少填写一项")

    cfg = runtime.config.hot.scraping.site_config.get(str(SiteName.THEPORNDB))
    token = cfg.api_token if cfg else None
    if not token:
        raise HTTPException(503, detail="未配置 ThePornDB API Token")

    headers = {"Authorization": f"Bearer {token}"}
    try:
        async with AsyncClient(
            proxy=runtime.config.hot.network.proxy, timeout=Timeout(30), follow_redirects=True
        ) as client:
            tag_filter, site_id, performer_match = await asyncio.gather(
                _resolve_exact_tag(client, token, tag) if tag else _empty_filter(),
                _resolve_exact_site(client, token, studio) if studio else _empty_filter(),
                _resolve_exact_performer(client, token, performer) if performer else _empty_filter(),
            )
            if tag and tag_filter is None:
                return {"items": []}
            if studio and site_id is None:
                return {"items": []}
            if performer and performer_match is None:
                return {"items": []}

            performer_id, matched_performer = performer_match if performer_match is not None else (None, "")
            params: dict[str, Any] = {"orderBy": "most_relevant" if performer else "recently_released"}
            if performer_id is not None:
                params[f"performers[{performer_id}]"] = matched_performer
                params["performer_and"] = "0"
            if site_id is not None:
                params["site_id"] = site_id
            if tag_filter:
                tag_id, tag_name = next(iter(tag_filter.items()))
                params[f"tags[{tag_id}]"] = tag_name
                params["tag_and"] = "0"

            # REST /scenes 的响应已包含演员、TAG、制作商、日期、时长和封面字段.
            # 直接使用筛选后的 REST 记录, 避免为每条场景再调用一次 GraphQL findScene.
            candidates = await _fetch_scene_pages(client, params, headers)
            matched_by_id: dict[str, dict[str, Any]] = {}
            for scene in candidates:
                if not _matches_uncollected_scene(
                    scene, performer=matched_performer, studio=studio, studio_id=site_id, tag=tag
                ):
                    continue
                scene_id = scene.get("id")
                if scene_id is not None and str(scene_id):
                    matched_by_id.setdefault(str(scene_id), scene)
            rest_scenes = list(matched_by_id.values())
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, detail=f"ThePornDB 搜索请求失败：{exc}") from exc

    return await _format_scene_results(rest_scenes, repo)


@router.post("/search")
async def search_scenes(
    req: SceneSearchRequest,
    runtime: RuntimeDep,
    repo: RepoDep,
) -> dict[str, list[dict[str, Any]]]:
    # 用户点击搜索即开始新一轮: 不论查询成功与否, 上一轮的图片缓存立即失效.
    generation = await runtime.theporndb_search_images.begin_search()
    result = await _search_manual_scenes(req, runtime, repo)

    semaphore = asyncio.Semaphore(8)

    async def cache_image(scene: dict[str, Any]) -> None:
        image_url = scene.get("image")
        scene_id = scene.get("id")
        if not isinstance(image_url, str) or not image_url or not isinstance(scene_id, str):
            scene["image"] = None
            return
        image_key = hashlib.sha256(scene_id.encode("utf-8")).hexdigest()
        async with semaphore:
            cached = await runtime.theporndb_search_images.save_url(
                image_key,
                image_url,
                runtime.web_client,
                generation,
            )
        scene["image"] = f"/api/resources/theporndb-search/{image_key}" if cached else None

    await asyncio.gather(*(cache_image(scene) for scene in result["items"]))
    return result


@router.post("/search-filtered", include_in_schema=False)
async def search_scenes_filtered(
    req: SceneSearchFilterRequest,
    runtime: RuntimeDep,
    repo: RepoDep,
) -> dict[str, list[dict[str, Any]]]:
    return await _search_uncollected_scenes(req, runtime, repo)


@router.post("/build-uncollected", include_in_schema=False)
async def build_uncollected_scenes(
    req: SceneSearchFilterRequest,
    runtime: RuntimeDep,
    repo: RepoDep,
) -> dict[str, int]:
    """按检索条件搜索全部分页并一次性幂等写入未收录名单."""
    result = await _search_uncollected_scenes(req, runtime, repo)
    scenes = [
        {
            "theporndb_uuid": scene["id"],
            "title": scene["title"],
            "date": scene["date"],
            "studio": scene["studio"],
            "performers": [
                {
                    "name": performer["name"],
                    "official_gender": performer.get("official_gender"),
                }
                for performer in scene["performers"]
            ],
            "image_url": scene["image"],
        }
        for scene in result["items"]
    ]
    added, already_listed, already_collected, replaced_image_urls = await repo.add_uncollected_scenes(
        scenes,
        actor_name=req.record_actor_name or None,
    )
    if replaced_image_urls:
        await invalidate_removed_resource_urls(replaced_image_urls, repo, runtime.resource_store)
    return {
        "matched": len(scenes),
        "added": added,
        "already_in_list": already_listed,
        "already_collected": already_collected,
    }


async def _empty_filter() -> None:
    return None
