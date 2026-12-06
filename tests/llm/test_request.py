"""Shared LLM text request execution tests."""

import pytest
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from amane.llm import LLMRequestScheduler, run_model_text_request


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("model_text", "expected"),
    [
        ("<think>internal reasoning</think> 译文 ", "译文"),
        ("普通译文", "普通译文"),
        ("<think>only reasoning</think>", None),
        ("", None),
    ],
)
async def test_run_model_text_request_normalizes_model_text(model_text: str, expected: str | None) -> None:
    def respond(messages: list, info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart(model_text)])

    model = FunctionModel(respond)
    scheduler = LLMRequestScheduler(rate_limit=100, concurrency=1)
    await scheduler.start()
    try:
        result = await run_model_text_request(
            model,
            [ModelRequest(parts=[UserPromptPart(content="test")])],
            scheduler=scheduler,
        )
    finally:
        await scheduler.close()

    assert result == expected
