from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

from ...db.models import SavedQueryEntity


class SavedQueryResponse(BaseModel):
    id: int
    name: str
    description: str
    sql: str
    entity: SavedQueryEntity
    created_at: datetime
    updated_at: datetime


class SavedQueryListResponse(BaseModel):
    items: list[SavedQueryResponse]


SAVED_QUERY_NAME_MAX = 200
SAVED_QUERY_DESCRIPTION_MAX = 2_000
SAVED_QUERY_IDS_MAX = 1_000
"""查询预设名称、描述与批量 ID 上限."""

SavedQueryName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=SAVED_QUERY_NAME_MAX)]
SavedQueryDescription = Annotated[str, StringConstraints(strip_whitespace=True, max_length=SAVED_QUERY_DESCRIPTION_MAX)]
SavedQuerySql = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class SavedQueryCreateRequest(BaseModel):
    """创建独立查询预设: 名称 / 描述 / SQL 与实体类型."""

    name: SavedQueryName
    description: SavedQueryDescription = ""
    sql: SavedQuerySql
    entity: SavedQueryEntity


class SavedQueryUpdateRequest(BaseModel):
    """仅名称 / 描述 / SQL 三项, 未知键被忽略; 显式 null 一律 422, 省略键才是「不更新」.

    字段不从 DB 模型派生: ``create_partial_model`` 会丢弃 ``StringConstraints``;
    约束别名与创建请求共用.
    """

    name: SavedQueryName | None = None
    description: SavedQueryDescription | None = None
    sql: SavedQuerySql | None = None

    @model_validator(mode="after")
    def _reject_explicit_null(self) -> Self:
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null")
        if "description" in self.model_fields_set and self.description is None:
            raise ValueError("description cannot be null")
        if "sql" in self.model_fields_set and self.sql is None:
            raise ValueError("sql cannot be null")
        return self


class SavedQueryBatchAction(StrEnum):
    DELETE = "delete"


class SavedQueryBatchRequest(BaseModel):
    action: SavedQueryBatchAction
    # 单条 IN 查询为每个 id 绑定一个变量, 上限防 SQLite 变量数超限
    ids: list[int] = Field(min_length=1, max_length=SAVED_QUERY_IDS_MAX, description="查询预设 ID 列表")


class SavedQueryBatchResponse(BaseModel):
    affected: int = Field(
        description="实际删除的查询预设数量"
    )
    missing: int = Field(description="不存在的 id 数量")


class SavedQueryResultResponse(BaseModel):
    saved_query_id: int
    columns: list[str]
    rows: list[list[Any]]
    offset: int
    limit: int
    total: int
