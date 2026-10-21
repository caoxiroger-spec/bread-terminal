"""OpenAI LLM Provider(及其他兼容 OpenAI Chat Completions 接口的模型)。

通过 OPENAI_BASE_URL 可指向 Azure / 兼容网关;未配置 key 时降级 mock。
"""
from __future__ import annotations

from typing import Dict, List, Optional

import httpx

from app.ai.base import LLMProvider, LLMResponse
from app.config import settings


class OpenAIProvider(LLMProvider):
    name = "openai"

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        if not settings.openai_api_key:
            # 未配置:降级 mock,避免抛出异常
            from app.ai.providers.mock_provider import MockLLMProvider
            return MockLLMProvider().chat(messages, temperature, max_tokens)

        url = f"{settings.openai_base_url or 'https://api.openai.com/v1'}/chat/completions"
        payload = {
            "model": settings.llm_model or "gpt-4o",
            "messages": messages,
            "temperature": temperature if temperature is not None else settings.llm_temperature,
            "max_tokens": max_tokens if max_tokens is not None else settings.llm_max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": "application/json",
        }
        try:
            with httpx.Client(timeout=60) as client:
                resp = client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            text = data["choices"][0]["message"]["content"]
            return LLMResponse(text=text, model=data.get("model", "gpt-4o"), provider=self.name, raw=data)
        except Exception as e:
            return LLMResponse(
                text=f'{{"mock": true, "message": "OpenAI call failed: {e}", "data_available": false}}',
                model="error",
                provider=self.name,
            )
