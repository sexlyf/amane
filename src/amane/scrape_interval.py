"""Runtime controls for task-level scrape pacing.

Movie and actor jobs share one configuration but keep independent counters.
A context is shared by all source fetches belonging to one logical task so
multi-source fan-out is counted only once.
"""

import asyncio
from dataclasses import dataclass, field
from typing import Literal

ScrapeKind = Literal["movie", "actor"]


@dataclass(frozen=True)
class ScrapeIntervalSettings:
    enabled: bool = False
    every: int = 20
    pause_seconds: int = 60


@dataclass
class ScrapeTaskContext:
    counted: bool = False
    ready: asyncio.Event = field(default_factory=asyncio.Event, repr=False)


class ScrapeIntervalPacer:
    def __init__(self) -> None:
        self._settings = ScrapeIntervalSettings()
        self._counts: dict[ScrapeKind, int] = {"movie": 0, "actor": 0}
        self._locks: dict[ScrapeKind, asyncio.Lock] = {
            "movie": asyncio.Lock(),
            "actor": asyncio.Lock(),
        }

    def settings(self) -> ScrapeIntervalSettings:
        return self._settings

    def configure(self, settings: ScrapeIntervalSettings) -> ScrapeIntervalSettings:
        if settings != self._settings:
            self._settings = settings
            self._counts = {"movie": 0, "actor": 0}
        return self._settings

    async def before_scrape(self, kind: ScrapeKind, context: ScrapeTaskContext) -> None:
        """Count one real outbound scrape task and pause before task N+1."""
        if context.counted:
            await context.ready.wait()
            return
        context.counted = True

        try:
            async with self._locks[kind]:
                settings = self._settings
                if not settings.enabled:
                    return
                if self._counts[kind] >= settings.every:
                    self._counts[kind] = 0
                    await asyncio.sleep(settings.pause_seconds)
                self._counts[kind] += 1
        finally:
            # All source fetches belonging to this task wait for the same gate.
            context.ready.set()


scrape_interval_pacer = ScrapeIntervalPacer()
