from __future__ import annotations

from typing import Unpack

from sqlmodel import col, select

from ...utils.collections import unique_ids
from ..models import SavedQuery, SavedQueryEntity
from ..repo_types import SavedQueryUpdates, _utcnow
from .base import RepositoryMixinBase


class SavedQueriesRepoMixin(RepositoryMixinBase):
    async def create_saved_query(
        self,
        *,
        name: str,
        sql: str,
        entity: SavedQueryEntity,
        description: str = "",
        session_id: int | None = None,
        persisted: bool = False,
    ) -> SavedQuery:
        async with self._session() as session:
            row = SavedQuery(
                name=name,
                sql=sql,
                entity=entity,
                description=description,
                session_id=session_id,
                persisted=persisted,
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return row

    async def get_saved_query(self, query_id: int) -> SavedQuery | None:
        async with self._session() as session:
            return await session.get(SavedQuery, query_id)

    async def list_saved_queries(
        self, *, session_id: int | None = None, persisted_only: bool = False
    ) -> list[SavedQuery]:
        async with self._session() as session:
            stmt = select(SavedQuery)
            if session_id is not None:
                stmt = stmt.where(col(SavedQuery.session_id) == session_id)
            if persisted_only:
                stmt = stmt.where(col(SavedQuery.persisted).is_(True))
            stmt = stmt.order_by(col(SavedQuery.updated_at).desc())
            result = await session.exec(stmt)
            return list(result.all())

    async def update_saved_query(
        self,
        query_id: int,
        **updates: Unpack[SavedQueryUpdates],
    ) -> SavedQuery | None:
        async with self._session() as session:
            row = await session.get(SavedQuery, query_id)
            if row is None:
                return None
            if "name" in updates:
                row.name = updates["name"]
            if "description" in updates:
                row.description = updates["description"]
            if "sql" in updates:
                row.sql = updates["sql"]
            row.updated_at = _utcnow()
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return row

    async def delete_saved_queries(self, ids: list[int]) -> tuple[int, int]:
        """重复 id 只处理一次; 不存在的 id 计入 missing."""
        unique = unique_ids(ids)
        async with self._session() as session:
            rows = (await session.exec(select(SavedQuery).where(col(SavedQuery.id).in_(unique)))).all()
            for row in rows:
                await session.delete(row)
            await session.commit()
            deleted = len(rows)
            return deleted, len(unique) - deleted

    async def persist_saved_queries(self, ids: list[int]) -> tuple[int, int]:
        """置为已保留并解绑会话; 重复 id 只处理一次; 幂等: 已保留的行计入 persisted 且不重写."""
        unique = unique_ids(ids)
        async with self._session() as session:
            rows = (await session.exec(select(SavedQuery).where(col(SavedQuery.id).in_(unique)))).all()
            for row in rows:
                if not row.persisted or row.session_id is not None:
                    row.persisted = True
                    row.session_id = None
                    row.updated_at = _utcnow()
                    session.add(row)
            await session.commit()
            return len(rows), len(unique) - len(rows)
