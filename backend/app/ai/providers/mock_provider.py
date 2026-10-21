"""Mock LLM Provider(演示模式)。

未配置真实 LLM 时使用。返回结构化占位,明确标识为 mock,
绝不编造财务数据/市场数据/帖子内容。
"""
from __future__ import annotations

import json
from typing import Dict, List, Optional

from app.ai.base import LLMProvider, LLMResponse
from app.config import settings


class MockLLMProvider(LLMProvider):
    name = "mock"

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        system = next((m["content"] for m in messages if m["role"] == "system"), "")
        user = next((m["content"] for m in messages if m["role"] == "user"), "")

        # 若请求要求 JSON,返回占位 JSON(明确标记 mock)
        if "json" in system.lower():
            return LLMResponse(
                text=json.dumps({
                    "mock": True,
                    "message": "LLM Provider Not Configured. Set LLM_PROVIDER and API key in .env.",
                    "requested_task": user[:200],
                    "data_available": False,
                }),
                model="mock",
                provider=self.name,
            )

        return LLMResponse(
            text=(
                "[Mock LLM] LLM Provider Not Configured.\n"
                "Set LLM_PROVIDER and corresponding API key in .env to enable AI features.\n"
                f"Requested: {user[:300]}"
            ),
            model="mock",
            provider=self.name,
        )
