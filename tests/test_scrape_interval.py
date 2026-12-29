import asyncio

import pytest

from amane.scrape_interval import ScrapeIntervalPacer, ScrapeIntervalSettings, ScrapeTaskContext


@pytest.mark.asyncio
async def test_movie_and_actor_counters_are_independent(monkeypatch: pytest.MonkeyPatch):
    sleeps: list[int] = []

    async def fake_sleep(seconds: int) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr("amane.scrape_interval.asyncio.sleep", fake_sleep)
    pacer = ScrapeIntervalPacer()
    pacer.configure(ScrapeIntervalSettings(enabled=True, every=2, pause_seconds=60))

    await pacer.before_scrape("movie", ScrapeTaskContext())
    await pacer.before_scrape("actor", ScrapeTaskContext())
    await pacer.before_scrape("movie", ScrapeTaskContext())
    assert sleeps == []

    await pacer.before_scrape("movie", ScrapeTaskContext())
    assert sleeps == [60]

    await pacer.before_scrape("actor", ScrapeTaskContext())
    assert sleeps == [60]
    await pacer.before_scrape("actor", ScrapeTaskContext())
    assert sleeps == [60, 60]


@pytest.mark.asyncio
async def test_one_logical_task_is_counted_once(monkeypatch: pytest.MonkeyPatch):
    sleeps: list[int] = []

    async def fake_sleep(seconds: int) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr("amane.scrape_interval.asyncio.sleep", fake_sleep)
    pacer = ScrapeIntervalPacer()
    pacer.configure(ScrapeIntervalSettings(enabled=True, every=1, pause_seconds=30))
    context = ScrapeTaskContext()

    await pacer.before_scrape("movie", context)
    await pacer.before_scrape("movie", context)
    assert sleeps == []


@pytest.mark.asyncio
async def test_disabled_pacer_does_not_pause(monkeypatch: pytest.MonkeyPatch):
    async def unexpected_sleep(_seconds: int) -> None:
        raise AssertionError("disabled pacing must not sleep")

    monkeypatch.setattr("amane.scrape_interval.asyncio.sleep", unexpected_sleep)
    pacer = ScrapeIntervalPacer()
    await pacer.before_scrape("movie", ScrapeTaskContext())


@pytest.mark.asyncio
async def test_concurrent_sources_wait_for_the_same_task_gate(monkeypatch: pytest.MonkeyPatch):
    sleep_started = asyncio.Event()
    release_sleep = asyncio.Event()

    async def blocked_sleep(_seconds: int) -> None:
        sleep_started.set()
        await release_sleep.wait()

    monkeypatch.setattr("amane.scrape_interval.asyncio.sleep", blocked_sleep)
    pacer = ScrapeIntervalPacer()
    pacer.configure(ScrapeIntervalSettings(enabled=True, every=1, pause_seconds=60))
    await pacer.before_scrape("movie", ScrapeTaskContext())

    context = ScrapeTaskContext()
    first = asyncio.create_task(pacer.before_scrape("movie", context))
    await sleep_started.wait()
    second = asyncio.create_task(pacer.before_scrape("movie", context))
    await asyncio.wait({second}, timeout=0.01)
    assert not first.done()
    assert not second.done()

    release_sleep.set()
    await asyncio.gather(first, second)
