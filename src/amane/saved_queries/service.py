from dataclasses import dataclass, field
from pathlib import Path

from ..config import SavedQueryConfig
from .cache import ResultCache
from .executor import QueryExecutor
from .sql import ReadonlySqlSandbox


@dataclass
class SavedQueryService:
    """Saved Query 的独立执行与缓存服务, 不依赖 Agent 会话或模型."""

    db_path: Path
    config: SavedQueryConfig
    sandbox: ReadonlySqlSandbox = field(init=False)
    cache: ResultCache = field(init=False)
    executor: QueryExecutor = field(init=False)

    def __post_init__(self) -> None:
        self.sandbox = ReadonlySqlSandbox(self.db_path)
        self.cache = ResultCache(
            ttl_s=self.config.result_cache_ttl_s,
            max_entries=self.config.result_cache_max_entries,
        )
        self.executor = QueryExecutor(self.sandbox, self.cache)

    def configure(self, config: SavedQueryConfig) -> None:
        """热更新查询超时与缓存策略, 不丢弃仍有效的缓存条目."""
        self.config = config
        self.cache.configure(
            ttl_s=config.result_cache_ttl_s,
            max_entries=config.result_cache_max_entries,
        )
