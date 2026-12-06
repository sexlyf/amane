from __future__ import annotations

from sqlmodel import col, select

from ..models import DEFAULT_SESSION_TITLE, AgentSession, AgentSessionStatus, SavedQuery
from ..repo_types import _utcnow
from .base import RepositoryMixinBase


class AgentRepoMixin(RepositoryMixinBase):
    async def create_agent_session(self, title: str = DEFAULT_SESSION_TITLE) -> AgentSession:
        async with self._session() as session:
            row = AgentSession(title=title, status=AgentSessionStatus.ACTIVE)
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return row

    async def list_agent_sessions(self) -> list[AgentSession]:
        async with self._session() as session:
            stmt = select(AgentSession).order_by(col(AgentSession.updated_at).desc())
            result = await session.exec(stmt)
            return list(result.all())

    async def get_agent_session(self, session_id: int) -> AgentSession | None:
        async with self._session() as session:
            return await session.get(AgentSession, session_id)

    async def update_agent_session(
        self,
        session_id: int,
        *,
        title: str | None = None,
        status: AgentSessionStatus | None = None,
    ) -> AgentSession | None:
        async with self._session() as session:
            row = await session.get(AgentSession, session_id)
            if row is None:
                return None
            if title is not None:
                row.title = title
            if status is not None:
                row.status = status
            row.updated_at = _utcnow()
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return row

    async def delete_agent_session(self, session_id: int) -> bool:
        """未 persist 的 saved_query 一并删除; 已 persist 的保留并将 session_id 置空.
        无 ORM relationship, 须先 flush 子表再删会话, 否则 FK 会 IntegrityError.
        """
        async with self._session() as session:
            row = await session.get(AgentSession, session_id)
            if row is None:
                return False
            sq_stmt = select(SavedQuery).where(col(SavedQuery.session_id) == session_id)
            for sq in (await session.exec(sq_stmt)).all():
                if sq.persisted:
                    sq.session_id = None
                    sq.updated_at = _utcnow()
                    session.add(sq)
                else:
                    await session.delete(sq)
            await session.flush()
            await session.delete(row)
            await session.commit()
            return True
