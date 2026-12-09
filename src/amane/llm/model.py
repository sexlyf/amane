"""大模型构造: 标题翻译与中文映射共用同一套 provider 映射和应用级传输客户端."""

from urllib.parse import urlsplit

import httpx2
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIResponsesModel
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.openai import OpenAIProvider

from ..enums import ApiType

_RESPONSES_PROFILE = OpenAIModelProfile(tool_addition_mode=None)
"""``additional_tools`` 是 OpenAI 自家 Responses 端点专有的追加通道: 兼容端点 (DeepSeek 等) 静默
丢弃它, 工具就此到不了模型. 工具面现已全量声明, 无追加产生者; 保留该 profile 是为了重新引入延迟
载入时不必依赖端点实现该通道."""


def _responses_profile(base_url: str) -> OpenAIModelProfile | None:
    """只在非自家端点关闭 ``additional_tools``; 自家端点保留该通道, 无需改写前缀缓存."""
    return None if urlsplit(base_url).hostname == "api.openai.com" else _RESPONSES_PROFILE


def build_model(
    api_type: ApiType,
    *,
    base_url: str,
    api_key: str | None,
    model: str,
    http_client: httpx2.AsyncClient | None = None,
) -> Model:
    """按 ``api_type`` 构造 ``Model``. ``base_url`` / ``api_key`` / ``model`` 原样交给 provider, 不做改写.

    ``http_client`` 决定传输客户端归属: 生产运行时由 AppRuntime 传入共享客户端, 标题翻译与中文映射
    因此共用代理、HTTP 超时和客户端生命周期. 不传时由 pydantic-ai 构造并托管默认客户端
    (仅用于未注入客户端的独立调用/测试).
    不检查 ``api_key``: 为空时由 provider 回退环境变量.
    """
    match api_type:
        case ApiType.CHAT:
            return OpenAIChatModel(
                model, provider=OpenAIProvider(base_url=base_url, api_key=api_key, http_client=http_client)
            )
        case ApiType.RESPONSE:
            return OpenAIResponsesModel(
                model,
                provider=OpenAIProvider(base_url=base_url, api_key=api_key, http_client=http_client),
                profile=_responses_profile(base_url),
            )
        case ApiType.ANTHROPIC:
            return AnthropicModel(
                model, provider=AnthropicProvider(api_key=api_key, base_url=base_url, http_client=http_client)
            )
