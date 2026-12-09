"""所有 LLM 业务共用的模型请求执行入口。"""

import asyncio
import re

from pydantic_ai.direct import model_request
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model

from .scheduler import LLMRequestScheduler

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


async def run_model_request(
    model: Model,
    messages: list[ModelMessage],
    *,
    scheduler: LLMRequestScheduler | None,
    timeout: float | None = None,
) -> ModelResponse:
    """通过统一请求入口调用模型；可选业务超时不改变应用级共享队列。"""

    async def operation() -> ModelResponse:
        if timeout is None:
            return await model_request(model, messages)
        async with asyncio.timeout(timeout):
            return await model_request(model, messages)

    if scheduler is None:
        return await operation()
    return await scheduler.run(operation)


async def run_model_text_request(
    model: Model,
    messages: list[ModelMessage],
    *,
    scheduler: LLMRequestScheduler | None,
    timeout: float | None = None,
) -> str | None:
    """执行统一模型请求并提取清理后的文本正文；业务层负责解释正文含义。"""
    response = await run_model_request(model, messages, scheduler=scheduler, timeout=timeout)
    text = response.text
    if not text:
        return None
    cleaned = _THINK.sub("", text).strip()
    return cleaned or None
