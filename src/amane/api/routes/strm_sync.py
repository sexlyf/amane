from fastapi import APIRouter, HTTPException, Response

from ...scheduler.strm_sync import StrmSyncError
from ..deps import RuntimeDep
from ..models.strm_sync import (
    StrmSyncAutoRequest,
    StrmSyncTaskInput,
    StrmSyncTaskListResponse,
    StrmSyncTaskResponse,
)
from ..support.path_validation import validate_directory_path

router = APIRouter(prefix="/strm-sync", tags=["strm-sync"])


@router.get("/tasks", response_model=StrmSyncTaskListResponse)
async def list_strm_sync_tasks(runtime: RuntimeDep) -> StrmSyncTaskListResponse:
    service = runtime.strm_sync_service
    if service is None:
        raise HTTPException(status_code=503, detail={"code": "service_unavailable"})
    return StrmSyncTaskListResponse(items=[StrmSyncTaskResponse.model_validate(task) for task in service.list_tasks()])


@router.post("/tasks", status_code=201, response_model=StrmSyncTaskResponse)
async def create_strm_sync_task(req: StrmSyncTaskInput, runtime: RuntimeDep) -> StrmSyncTaskResponse:
    service = runtime.strm_sync_service
    if service is None:
        raise HTTPException(status_code=503, detail={"code": "service_unavailable"})
    try:
        sources = [str(await validate_directory_path(path, runtime.safe_dirs)) for path in req.source_paths]
        target = str(await validate_directory_path(req.target_path, runtime.safe_dirs))
        return StrmSyncTaskResponse.model_validate(
            await service.create_task(
                name=req.name,
                source_paths=sources,
                target_path=target,
                quiet_time=req.quiet_time,
                mode=req.mode,
            )
        )
    except StrmSyncError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "params": exc.params}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "directory_validation_failed"}) from exc


@router.patch("/tasks/{task_id}", response_model=StrmSyncTaskResponse)
async def update_strm_sync_task(task_id: str, req: StrmSyncTaskInput, runtime: RuntimeDep) -> StrmSyncTaskResponse:
    service = runtime.strm_sync_service
    if service is None:
        raise HTTPException(status_code=503, detail={"code": "service_unavailable"})
    try:
        sources = [str(await validate_directory_path(path, runtime.safe_dirs)) for path in req.source_paths]
        target = str(await validate_directory_path(req.target_path, runtime.safe_dirs))
        return StrmSyncTaskResponse.model_validate(
            await service.update_task(
                task_id,
                name=req.name,
                source_paths=sources,
                target_path=target,
                quiet_time=req.quiet_time,
                mode=req.mode,
            )
        )
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "task_not_found"}) from None
    except StrmSyncError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "params": exc.params}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "directory_validation_failed"}) from exc


@router.post("/tasks/{task_id}/auto", response_model=StrmSyncTaskResponse)
async def set_strm_sync_auto(task_id: str, req: StrmSyncAutoRequest, runtime: RuntimeDep) -> StrmSyncTaskResponse:
    service = runtime.strm_sync_service
    if service is None:
        raise HTTPException(status_code=503, detail={"code": "service_unavailable"})
    try:
        return StrmSyncTaskResponse.model_validate(await service.set_auto_enabled(task_id, req.enabled))
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "task_not_found"}) from None


@router.post("/tasks/{task_id}/run", status_code=202)
async def run_strm_sync_task(task_id: str, runtime: RuntimeDep) -> Response:
    service = runtime.strm_sync_service
    if service is None:
        raise HTTPException(status_code=503, detail={"code": "service_unavailable"})
    try:
        await service.run_now(task_id)
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "task_not_found"}) from None
    except StrmSyncError as exc:
        raise HTTPException(status_code=400, detail={"code": exc.code, "params": exc.params}) from exc
    except RuntimeError:
        raise HTTPException(status_code=400, detail={"code": "unexpected_failure"}) from None
    return Response(status_code=202)


@router.delete("/tasks/{task_id}", status_code=204)
async def delete_strm_sync_task(task_id: str, runtime: RuntimeDep) -> Response:
    service = runtime.strm_sync_service
    if service is None:
        raise HTTPException(status_code=503, detail={"code": "service_unavailable"})
    try:
        await service.delete_task(task_id)
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "task_not_found"}) from None
    return Response(status_code=204)
