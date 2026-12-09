import asyncio

import pytest

from amane.llm.scheduler import LLMQueueTimeout, LLMRequestScheduler, LLMRequestTimeout


@pytest.mark.asyncio
async def test_scheduler_runs_requests_in_fifo_order():
    scheduler = LLMRequestScheduler(rate_limit=100, concurrency=1, queue_timeout=5)
    await scheduler.start()
    calls: list[str] = []
    first_started = asyncio.Event()
    release_first = asyncio.Event()

    async def first() -> str:
        calls.append("first")
        first_started.set()
        await release_first.wait()
        return "one"

    async def second() -> str:
        calls.append("second")
        return "two"

    try:
        first_task = asyncio.create_task(scheduler.run(first))
        await first_started.wait()
        second_task = asyncio.create_task(scheduler.run(second))
        await asyncio.sleep(0)

        assert calls == ["first"]

        release_first.set()
        assert await asyncio.gather(first_task, second_task) == ["one", "two"]
        assert calls == ["first", "second"]
    finally:
        release_first.set()
        await scheduler.close()


@pytest.mark.asyncio
async def test_scheduler_enforces_worker_concurrency():
    scheduler = LLMRequestScheduler(rate_limit=100, concurrency=2, queue_timeout=5)
    await scheduler.start()
    active = 0
    maximum_active = 0
    both_started = asyncio.Event()
    release = asyncio.Event()

    async def operation() -> str:
        nonlocal active, maximum_active
        active += 1
        maximum_active = max(maximum_active, active)
        if active == 2:
            both_started.set()
        try:
            await release.wait()
            return "ok"
        finally:
            active -= 1

    try:
        tasks = [asyncio.create_task(scheduler.run(operation)) for _ in range(3)]
        await asyncio.wait_for(both_started.wait(), timeout=5)
        assert maximum_active == 2
        release.set()
        assert await asyncio.gather(*tasks) == ["ok", "ok", "ok"]
        assert maximum_active == 2
    finally:
        release.set()
        await scheduler.close()


@pytest.mark.asyncio
async def test_scheduler_rejects_requests_that_wait_too_long():
    scheduler = LLMRequestScheduler(
        rate_limit=100,
        concurrency=1,
        queue_timeout=0.01,
        request_timeout=1,
    )
    await scheduler.start()
    started = asyncio.Event()
    release = asyncio.Event()

    async def blocked() -> None:
        started.set()
        await release.wait()

    try:
        first = asyncio.create_task(scheduler.run(blocked))
        await started.wait()

        with pytest.raises(LLMQueueTimeout):
            await scheduler.run(blocked)

        release.set()
        await first
    finally:
        release.set()
        await scheduler.close()


@pytest.mark.asyncio
async def test_scheduler_times_out_model_execution():
    scheduler = LLMRequestScheduler(
        rate_limit=100,
        concurrency=1,
        queue_timeout=1,
        request_timeout=0.01,
    )
    await scheduler.start()

    async def blocked() -> None:
        await asyncio.Event().wait()

    try:
        with pytest.raises(LLMRequestTimeout):
            await scheduler.run(blocked)
    finally:
        await scheduler.close()


@pytest.mark.asyncio
async def test_scheduler_can_update_shared_rate_limit():
    scheduler = LLMRequestScheduler(rate_limit=2, concurrency=1)
    scheduler.set_rate_limit(5)
    await scheduler.start()

    async def noop() -> None:
        return None

    try:
        assert await scheduler.run(noop) is None
    finally:
        await scheduler.close()


@pytest.mark.asyncio
async def test_cancelling_a_queued_request_prevents_model_execution():
    scheduler = LLMRequestScheduler(rate_limit=100, concurrency=1, queue_timeout=5)
    await scheduler.start()
    first_started = asyncio.Event()
    release_first = asyncio.Event()
    second_calls = 0

    async def first() -> None:
        first_started.set()
        await release_first.wait()

    async def second() -> None:
        nonlocal second_calls
        second_calls += 1

    try:
        first_task = asyncio.create_task(scheduler.run(first))
        await first_started.wait()
        second_task = asyncio.create_task(scheduler.run(second))
        await asyncio.sleep(0)
        second_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await second_task

        release_first.set()
        await first_task
        await asyncio.sleep(0)
        assert second_calls == 0
    finally:
        release_first.set()
        await scheduler.close()


@pytest.mark.asyncio
async def test_cancelling_a_running_request_cancels_the_model_operation():
    scheduler = LLMRequestScheduler(rate_limit=100, concurrency=1, queue_timeout=5)
    await scheduler.start()
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def operation() -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    try:
        task = asyncio.create_task(scheduler.run(operation))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.wait_for(cancelled.wait(), timeout=1)
    finally:
        await scheduler.close()
