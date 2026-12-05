from typing import Literal

from pydantic import BaseModel, Field, field_validator


class StrmSyncTaskInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    source_paths: list[str] = Field(min_length=1)
    target_path: str = Field(min_length=1)
    quiet_time: str = Field(min_length=2, max_length=32)
    mode: Literal["manual", "auto"]

    @field_validator("name")
    @classmethod
    def _trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("任务名称不能为空")
        return value


class StrmSyncAutoRequest(BaseModel):
    enabled: bool


class StrmSyncTaskResponse(BaseModel):
    id: str
    name: str
    source_paths: list[str]
    target_path: str
    quiet_time: str
    mode: Literal["manual", "auto"]
    auto_enabled: bool
    last_file_timestamp: str | None = None
    error: str | None = None
    status: Literal["idle", "queued", "running", "failed"] = "idle"


class StrmSyncTaskListResponse(BaseModel):
    items: list[StrmSyncTaskResponse]
