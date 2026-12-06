"""应用级 LLM 请求调度器：FIFO 排队、统一限速与请求超时。"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar, cast

from aiolimiter import AsyncLimiter

T = TypeVar("T")


class LLMQueueTimeout(TimeoutError):
    """请求在队列中等待超时，尚未发送给模型。"""


class LLMRequestTimeout(TimeoutError):
    """请求已开始执行，但模型调用超过执行时限。"""


@dataclass(slots=True)
class _Request:
    operation: Callable[[], Awaitable[Any]]
    future: asyncio.Future[Any]
    started: asyncio.Event


class LLMRequestScheduler:
    """以固定数量 worker 消费 FIFO 队列，所有 LLM 调用共享同一限速器。

    调用方在请求开始前等待队列超时；worker 在模型调用期间施加执行超时。
    执行时限覆盖 SDK 内部的自动重试；底层 HTTP 单次请求仍使用共享客户端的 60 秒超时。
    调度器由应用生命周期持有，配置热重载时只更新限速，不替换队列或 worker。
    """

    def __init__(
        self,
        *,
        rate_limit: float = 2.0,
        concurrency: int = 2,
        queue_timeout: float = 60.0,
        request_timeout: float = 180.0,
    ) -> None:
        if rate_limit <= 0:
            raise ValueError("rate_limit must be positive")
        if concurrency < 1:
            raise ValueError("concurrency must be at least 1")
        if queue_timeout <= 0 or request_timeout <= 0:
            raise ValueError("timeouts must be positive")

        self._limiter = AsyncLimiter(1, time_period=1 / rate_limit)
        self._concurrency = concurrency
        self._queue_timeout = queue_timeout
        self._request_timeout = request_timeout
        self._queue: asyncio.Queue[_Request | None] = asyncio.Queue()
        self._workers: list[asyncio.Task[None]] = []
        self._closed = False

    async def start(self) -> None:
        """启动固定数量的队列 worker；重复调用不会重复启动。"""
        if self._closed:
            raise RuntimeError("LLM request scheduler is closed")
        if self._workers:
            return
        self._workers = [
            asyncio.create_task(self._worker(), name=f"llm-request-worker-{index + 1}")
            for index in range(self._concurrency)
        ]

    def set_rate_limit(self, rate_limit: float) -> None:
        """热更新全局每秒请求额度；已在等待旧限速器的请求自然完成。"""
        if rate_limit <= 0:
            raise ValueError("rate_limit must be positive")
        self._limiter = AsyncLimiter(1, time_period=1 / rate_limit)

    async def run(self, operation: Callable[[], Awaitable[T]]) -> T:
        """按 FIFO 顺序提交一次模型调用并返回其结果。"""
        if self._closed:
            raise RuntimeError("LLM request scheduler is closed")
        if not self._workers:
            raise RuntimeError("LLM request scheduler has not been started")

        loop = asyncio.get_running_loop()
        future: asyncio.Future[Any] = loop.create_future()
        request = _Request(
            operation=cast(Callable[[], Awaitable[Any]], operation),
            future=future,
            started=asyncio.Event(),
        )
        await self._queue.put(request)

        try:
            await asyncio.wait_for(request.started.wait(), timeout=self._queue_timeout)
        except TimeoutError as exc:
            future.cancel()
            raise LLMQueueTimeout("LLM request queue wait timed out") from exc
        except asyncio.CancelledError:
            future.cancel()
            raise

        return cast(T, await future)

    async def close(self) -> None:
        """停止接收请求并排空已提交队列，再回收 worker。"""
        if self._closed:
            return
        self._closed = True
        await self._queue.join()
        for worker in self._workers:
            worker.cancel()
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()

    async def _worker(self) -> None:
        while True:
            request = await self._queue.get()
            try:
                if request is None:
                    return
                if request.future.cancelled():
                    continue

                try:
                    async with self._limiter:
                        if request.future.cancelled():
                            continue
                        request.started.set()
                        operation = asyncio.ensure_future(request.operation())
                        try:
                            async with asyncio.timeout(self._request_timeout):
                                await asyncio.wait(
                                    (operation, request.future),
                                    return_when=asyncio.FIRST_COMPLETED,
                                )
                                if request.future.cancelled():
                                    operation.cancel()
                                    await asyncio.gather(operation, return_exceptions=True)
                                    continue
                                result = await operation
                        except asyncio.CancelledError:
                            if request.future.cancelled():
                                continue
                            if not request.future.done():
                                request.future.set_exception(
                                    RuntimeError("LLM model operation was cancelled")
                                )
                            continue
                        finally:
                            if not operation.done():
                                operation.cancel()
                                await asyncio.gather(operation, return_exceptions=True)
                except TimeoutError:
                    if not request.future.done():
                        request.future.set_exception(
                            LLMRequestTimeout("LLM model request timed out")
                        )
                    continue
                except Exception as exc:
                    if not request.future.done():
                        request.future.set_exception(exc)
                    continue

                if not request.future.done():
                    request.future.set_result(result)
            finally:
                self._queue.task_done()
