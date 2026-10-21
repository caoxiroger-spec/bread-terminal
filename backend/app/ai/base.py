"""LLM Provider 抽象接口。

未来可接入 OpenAI / Claude / Gemini / Qwen / DeepSeek,
只需新增对应 Provider 实现并注册,不修改核心业务代码。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, Iterator, List, Optional


@dataclass
class LLMResponse:
    text: str
    model: str
    provider: str
    raw: Optional[dict] = None
    # 仅透传接口真实返回的用量,缺失时为 None(不虚构额度)。
    usage: Optional[Dict[str, Any]] = None


class LLMProvider(ABC):
    """统一 LLM 接口。"""

    name: str = "base"

    @abstractmethod
    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        """通用对话接口。messages: [{role, content}]"""

    def stream_chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        """流式对话。默认实现退化为一次性返回,支持流式的 Provider 可覆盖。"""
        yield self.chat(messages, temperature, max_tokens).text

    def status(self) -> Dict[str, Any]:
        """不发起网络请求的配置就绪状态,供连接状态展示。"""
        return {
            "provider": self.name,
            "model": "",
            "configured": False,
            "free_models": [],
            "reason": None,
        }

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        """便捷方法:组合 system+user 并返回纯文本(调用方自行解析 JSON)。"""
        resp = self.chat(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
        )
        return resp.text
