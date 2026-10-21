"""LLM Provider 注册表。

通过 settings.llm_provider 选择实现。核心代码调用 get_llm_provider()。
"""
from __future__ import annotations

from typing import Callable, Dict, List

from app.ai.base import LLMProvider
from app.config import settings

_registry: Dict[str, Callable[[], LLMProvider]] = {}


def _load():
    from app.ai.providers.mock_provider import MockLLMProvider
    from app.ai.providers.openai_compatible import OpenAICompatibleProvider
    from app.ai.providers.openai_provider import OpenAIProvider

    _registry.setdefault("mock", MockLLMProvider)
    _registry.setdefault("openai", OpenAIProvider)
    # 智谱 GLM 走统一的 OpenAI 兼容实现;别名归一化为 zhipu。
    for alias in ("zhipu", "glm", "zhipuai", "bigmodel"):
        _registry.setdefault(alias, lambda: OpenAICompatibleProvider("zhipu"))
    # 其余 provider(Claude/Gemini/Qwen/DeepSeek)在后续阶段通过同一接口实现
    # 并注册到此处,无需修改核心代码。


_load()


def supported_providers() -> List[str]:
    return sorted(_registry)


def is_supported_provider(name: str) -> bool:
    return (name or "").strip().lower() in _registry


def get_llm_provider() -> LLMProvider:
    name = (settings.llm_provider or "mock").strip().lower()
    factory = _registry.get(name)
    if factory is None:
        # 未实现的 provider 降级为 mock,并在响应中标识(调用方可通过
        # is_supported_provider() 区分「未配置」与「Provider 不支持」)。
        provider = _registry["mock"]()
        provider.name = f"mock(fallback from {name})"
        return provider
    return factory()
