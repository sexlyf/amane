from datetime import UTC
from datetime import date as Date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, model_validator

from ...db.models import WesternSubscriptionTask
from ...enums import ActorGender
from ...media.resource_refs import invalidate_removed_resource_urls
from ..deps import RepoDep, RuntimeDep

router = APIRouter(prefix="/western-subscriptions", tags=["western-subscriptions"])

TaskMode = Literal["auto", "manual"]
TaskStatus = Literal["idle", "queued", "running", "failed"]
SceneGender = Literal[
    "female",
    "intersex",
    "male",
    "non_binary",
    "transgender_female",
    "transgender_male",
    "unknown",
]


class WesternSubscriptionTaskRequest(BaseModel):
    performer: str = Field(default="", max_length=200)
    studio: str = Field(default="", max_length=200)
    tag: str = Field(default="", max_length=200)
    date: str = Field(min_length=10, max_length=10)
    mode: TaskMode = "auto"
    interval_hours: int | None = 24

    @model_validator(mode="after")
    def validate_subscription(self) -> WesternSubscriptionTaskRequest:
        self.performer = self.performer.strip()
        self.studio = self.studio.strip()
        self.tag = self.tag.strip()
        if not any((self.performer, self.studio, self.tag)):
            raise ValueError("演员、制作商或 TAG 至少填写一项")
        try:
            parsed = Date.fromisoformat(self.date)
        except ValueError as exc:
            raise ValueError("日期格式不正确，请使用 YYYY-MM-DD") from exc
        if parsed.isoformat() != self.date:
            raise ValueError("日期格式不正确，请使用 YYYY-MM-DD")
        if self.mode == "auto":
            if self.interval_hours is None or not 24 <= self.interval_hours <= 744:
                raise ValueError("自动订阅更新频率范围为 24–744 小时（1–31 天）")
        elif self.interval_hours is not None:
            raise ValueError("手动模式不设置自动更新频率")
        return self


class WesternSubscriptionAutoRequest(BaseModel):
    enabled: bool


class WesternSubscriptionTaskResponse(BaseModel):
    id: str
    performer: str
    studio: str
    tag: str
    date: str
    mode: TaskMode
    interval_hours: int | None
    auto_enabled: bool
    last_success_at: str | None
    last_added_count: int
    total_count: int
    error: str | None
    status: TaskStatus


class WesternSubscriptionTaskListResponse(BaseModel):
    items: list[WesternSubscriptionTaskResponse]


class WesternSubscriptionPerformerResponse(BaseModel):
    name: str
    gender: SceneGender
    actor_id: int | None = None


class WesternSubscriptionSceneResponse(BaseModel):
    id: int
    theporndb_uuid: str
    title: str
    date: str
    studio: str
    performers: list[WesternSubscriptionPerformerResponse]
    image_url: str | None
    created_at: str


class WesternSubscriptionSceneListResponse(BaseModel):
    items: list[WesternSubscriptionSceneResponse]
    total: int
    page: int
    per_page: int


def _task_status(runtime: RuntimeDep, task_id: str) -> TaskStatus:
    service = getattr(runtime, "western_subscription_service", None)
    if service is None:
        return "idle"
    status = service.get_status(task_id)
    return status if status in {"idle", "queued", "running", "failed"} else "idle"


def _task_response(
    task: WesternSubscriptionTask,
    total_count: int,
    runtime: RuntimeDep,
) -> WesternSubscriptionTaskResponse:
    last_success_at = task.last_success_at
    if last_success_at is not None and last_success_at.tzinfo is None:
        last_success_at = last_success_at.replace(tzinfo=UTC)
    return WesternSubscriptionTaskResponse(
        id=task.id,
        performer=task.performer,
        studio=task.studio,
        tag=task.tag,
        date=task.date,
        mode=task.mode,  # type: ignore[arg-type]
        interval_hours=task.interval_hours,
        auto_enabled=task.auto_enabled,
        last_success_at=last_success_at.isoformat() if last_success_at else None,
        last_added_count=task.last_added_count,
        total_count=total_count,
        error=task.error,
        status=_task_status(runtime, task.id),
    )


def _scene_gender(value: object) -> SceneGender:
    if isinstance(value, str) and value in {
        "female",
        "intersex",
        "male",
        "non_binary",
        "transgender_female",
        "transgender_male",
        "unknown",
    }:
        return value  # type: ignore[return-value]
    return "unknown"


def _female_performer_facets(
    names: list[str],
    local_actor_by_name: dict[str, tuple[int, ActorGender]],
) -> list[str]:
    return sorted(
        {
            name
            for name in names
            if (profile := local_actor_by_name.get(name)) is not None
            and profile[1] in {ActorGender.FEMALE, ActorGender.TRANSGENDER_FEMALE}
        },
        key=str.casefold,
    )


async def _scene_response(
    item: Any, local_actor_by_name: dict[str, tuple[int, ActorGender]]
) -> WesternSubscriptionSceneResponse:
    assert item.id is not None
    performers: list[WesternSubscriptionPerformerResponse] = []
    for performer in item.performers or []:
        if not isinstance(performer, dict):
            continue
        name = performer.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        profile = local_actor_by_name.get(name)
        gender = _scene_gender(profile[1].value if profile is not None else ActorGender.UNKNOWN.value)
        performers.append(
            WesternSubscriptionPerformerResponse(
                name=name,
                gender=gender,
                actor_id=profile[0] if profile is not None else None,
            )
        )
    return WesternSubscriptionSceneResponse(
        id=item.id,
        theporndb_uuid=item.theporndb_uuid,
        title=item.title,
        date=item.date,
        studio=item.studio,
        performers=performers,
        image_url=item.image_url,
        created_at=item.created_at.isoformat(),
    )


@router.get("/tasks", include_in_schema=False)
async def list_western_subscription_tasks(
    repo: RepoDep,
    runtime: RuntimeDep,
) -> WesternSubscriptionTaskListResponse:
    rows = await repo.list_western_subscription_tasks()
    return WesternSubscriptionTaskListResponse(
        items=[_task_response(task, total, runtime) for task, total in rows]
    )


@router.post("/tasks", include_in_schema=False)
async def create_western_subscription_task(
    req: WesternSubscriptionTaskRequest,
    repo: RepoDep,
    runtime: RuntimeDep,
) -> WesternSubscriptionTaskResponse:
    task = await repo.create_western_subscription_task(
        performer=req.performer,
        studio=req.studio,
        tag=req.tag,
        date=req.date,
        mode=req.mode,
        interval_hours=req.interval_hours,
    )
    # 执行服务在调度阶段接入; 服务已启动时, 自动任务创建后立即排入首次执行.
    service = getattr(runtime, "western_subscription_service", None)
    if service is not None and task.mode == "auto" and task.auto_enabled:
        await service.enqueue(task.id, immediate=True)
    return _task_response(task, 0, runtime)


@router.patch("/tasks/{task_id}", include_in_schema=False)
async def update_western_subscription_task(
    task_id: str,
    req: WesternSubscriptionTaskRequest,
    repo: RepoDep,
    runtime: RuntimeDep,
) -> WesternSubscriptionTaskResponse:
    task = await repo.update_western_subscription_task(
        task_id,
        performer=req.performer,
        studio=req.studio,
        tag=req.tag,
        date=req.date,
        mode=req.mode,
        interval_hours=req.interval_hours,
    )
    if task is None:
        raise HTTPException(404, detail="订阅任务不存在")
    service = getattr(runtime, "western_subscription_service", None)
    if service is not None:
        await service.task_updated(task)
    rows = await repo.list_western_subscription_tasks()
    total = next((count for item, count in rows if item.id == task_id), 0)
    return _task_response(task, total, runtime)


@router.post("/tasks/{task_id}/auto", include_in_schema=False)
async def set_western_subscription_auto(
    task_id: str,
    req: WesternSubscriptionAutoRequest,
    repo: RepoDep,
    runtime: RuntimeDep,
) -> WesternSubscriptionTaskResponse:
    current = await repo.get_western_subscription_task(task_id)
    if current is None:
        raise HTTPException(404, detail="订阅任务不存在")
    if current.mode != "auto":
        raise HTTPException(422, detail="手动模式不能启用自动执行")
    task = await repo.set_western_subscription_auto(task_id, req.enabled)
    assert task is not None
    service = getattr(runtime, "western_subscription_service", None)
    if service is not None:
        await service.set_enabled(task_id, req.enabled)
    rows = await repo.list_western_subscription_tasks()
    total = next((count for item, count in rows if item.id == task_id), 0)
    return _task_response(task, total, runtime)


@router.post("/tasks/{task_id}/run", status_code=202, include_in_schema=False)
async def run_western_subscription_task(task_id: str, repo: RepoDep, runtime: RuntimeDep) -> dict[str, bool]:
    if await repo.get_western_subscription_task(task_id) is None:
        raise HTTPException(404, detail="订阅任务不存在")
    service = getattr(runtime, "western_subscription_service", None)
    if service is None:
        raise HTTPException(503, detail="欧美订阅执行队列尚未启动")
    await service.enqueue(task_id, immediate=True)
    return {"queued": True}


@router.delete("/tasks/{task_id}", include_in_schema=False)
async def delete_western_subscription_task(
    task_id: str, repo: RepoDep, runtime: RuntimeDep
) -> dict[str, bool]:
    # 仅删除任务配置, 不级联删除订阅作品名单.
    service = getattr(runtime, "western_subscription_service", None)
    if service is not None:
        await service.cancel_task(task_id)
    return {"deleted": await repo.delete_western_subscription_task(task_id)}


@router.get("/scenes/facets", include_in_schema=False)
async def western_subscription_scene_facets(repo: RepoDep) -> dict[str, list[str]]:
    performers, studios = await repo.list_western_subscription_scene_facets()
    local_actor_by_name = await repo.get_actor_profiles_by_names_or_aliases(performers) if performers else {}
    return {
        "performers": _female_performer_facets(performers, local_actor_by_name),
        "studios": studios,
    }


@router.get("/scenes", include_in_schema=False)
async def list_western_subscription_scenes(
    repo: RepoDep,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 30,
    performer: Annotated[list[str], Query(default_factory=list)] = Query(default_factory=list),
    studio: Annotated[list[str], Query(default_factory=list)] = Query(default_factory=list),
    performer_name: Annotated[str | None, Query(max_length=200)] = None,
    studio_name: Annotated[str | None, Query(max_length=200)] = None,
) -> WesternSubscriptionSceneListResponse:
    items, total = await repo.list_western_subscription_scenes(
        offset=(page - 1) * per_page,
        limit=per_page,
        performer=performer,
        studio=studio,
        performer_name=performer_name,
        studio_name=studio_name,
    )
    names = list(
        dict.fromkeys(
            performer["name"]
            for item in items
            for performer in (item.performers or [])
            if isinstance(performer, dict)
            and isinstance(performer.get("name"), str)
            and performer.get("name", "").strip()
        )
    )
    local_actor_by_name = await repo.get_actor_profiles_by_names_or_aliases(names) if names else {}
    responses = [await _scene_response(item, local_actor_by_name) for item in items]
    return WesternSubscriptionSceneListResponse(items=responses, total=total, page=page, per_page=per_page)


@router.delete("/scenes/{theporndb_uuid}", include_in_schema=False)
async def delete_western_subscription_scene(
    theporndb_uuid: str,
    repo: RepoDep,
    runtime: RuntimeDep,
) -> dict[str, bool]:
    deleted, image_urls = await repo.delete_western_subscription_scenes(theporndb_uuid)
    if image_urls:
        await invalidate_removed_resource_urls(image_urls, repo, runtime.resource_store)
    return {"deleted": deleted > 0}


@router.post("/scenes/refresh", include_in_schema=False)
async def refresh_western_subscription_scenes(
    repo: RepoDep,
    runtime: RuntimeDep,
) -> dict[str, int]:
    deleted, image_urls = await repo.prune_collected_western_subscription_scenes()
    await invalidate_removed_resource_urls(image_urls, repo, runtime.resource_store)
    return {"deleted": deleted}
