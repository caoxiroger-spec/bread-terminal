"""通用 OpenAI 兼容 Provider(首阶段用于智谱 GLM)。

要点:
- base_url 来自 LLM_BASE_URL 或平台内置官方地址,绝不硬编码 OpenAI 官方地址;
- 仅允许免费模型白名单内的模型,收费模型直接拒绝(不静默回退);
- 配置缺失 / 鉴权失败 / 限流 / 额度耗尽 / 超时 / 上游异常均抛出带错误码的异常;
- 错误信息绝不包含 API Key。
"""
from __future__ import annotations

import json
from typing import Any, Callable, Dict, Iterator, List, Optional

import httpx

from app.ai.base import LLMProvider, LLMResponse
from app.ai.errors import (
    LLMAuthError,
    LLMConfigError,
    LLMEmptyResponseError,
    LLMError,
    LLMModelNotAllowedError,
    LLMQuotaError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUpstreamError,
)
from app.ai.models import (
    free_models,
    is_free_model,
    is_paid_model,
    normalize_provider,
    provider_default,
)
from app.config import settings

# 出现这些关键字时,429 视为「额度/余额耗尽」而非普通限流。
_QUOTA_HINTS = (
    "余额", "欠费", "资源包", "quota", "balance", "insufficient",
    "exhausted", "arrears", "credit", "billing",
)

_CHAT_PATH = "chat/completions"


class OpenAICompatibleProvider(LLMProvider):
    """适配任意 OpenAI Chat Completions 兼容接口。"""

    name = "openai_compatible"

    def __init__(
        self,
        provider_key: str,
        *,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[float] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        client_factory: Optional[Callable[[], Any]] = None,
    ) -> None:
        self.provider_key = normalize_provider(provider_key)
        self.name = self.provider_key
        self._override_base_url = base_url
        self._override_api_key = api_key
        self._override_model = model
        self._override_timeout = timeout
        self._override_max_tokens = max_tokens
        self._override_temperature = temperature
        self._client_factory = client_factory

    # ---------- 配置解析(统一字段优先,平台默认值兜底) ----------
    @property
    def base_url(self) -> str:
        value = self._override_base_url if self._override_base_url is not None else settings.llm_base_url
        value = (value or "").strip() or provider_default(self.provider_key, "base_url")
        if not value:
            raise LLMConfigError(
                f"未配置 LLM_BASE_URL,且 {self.provider_key} 没有内置默认地址。"
            )
        if not value.endswith("/"):
            value += "/"
        return value

    @property
    def api_key(self) -> str:
        value = self._override_api_key if self._override_api_key is not None else settings.llm_api_key
        value = (value or "").strip()
        if not value:
            raise LLMConfigError(
                "未配置 LLM_API_KEY。请在服务端 .env(或部署平台密钥)中设置后重启后端。"
            )
        return value

    @property
    def model(self) -> str:
        value = self._override_model if self._override_model is not None else settings.llm_model
        value = (value or "").strip() or provider_default(self.provider_key, "model")
        if not value:
            raise LLMConfigError(
                f"未配置 LLM_MODEL,且 {self.provider_key} 没有内置默认模型。"
            )
        return value

    @property
    def timeout(self) -> float:
        value = self._override_timeout if self._override_timeout is not None else settings.llm_timeout_seconds
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = 60.0
        return value if value > 0 else 60.0

    def _resolve_temperature(self, temperature: Optional[float]) -> float:
        # GLM 系列 temperature 取值范围为 (0, 1],0 会触发参数错误。
        value = self._override_temperature if self._override_temperature is not None else temperature
        if value is None:
            value = settings.llm_temperature
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = 0.3
        return min(1.0, max(0.01, value))

    def _resolve_max_tokens(self, max_tokens: Optional[int]) -> int:
        value = self._override_max_tokens if self._override_max_tokens is not None else max_tokens
        if value is None:
            value = settings.llm_max_tokens
        try:
            value = int(value)
        except (TypeError, ValueError):
            value = 2048
        return min(32768, max(1, value))

    # ---------- 免费模型白名单 ----------
    def _ensure_model_allowed(self, model: str) -> None:
        if is_paid_model(model):
            raise LLMModelNotAllowedError(
                f"模型 {model} 属于收费模型,已拒绝调用。当前仅允许免费模型:{', '.join(sorted(free_models(self.provider_key))) or '无'}。"
            )
        if not is_free_model(self.provider_key, model):
            allowed = ", ".join(sorted(free_models(self.provider_key))) or "无"
            raise LLMModelNotAllowedError(
                f"模型 {model} 不在免费白名单内,已拒绝调用(不会回退到付费模型)。允许的模型:{allowed}。"
            )

    def status(self) -> Dict[str, Any]:
        """不发起网络请求,返回配置与白名单状态。"""
        info: Dict[str, Any] = {
            "provider": self.provider_key,
            "model": "",
            "base_url": "",
            "configured": False,
            "free_models": sorted(free_models(self.provider_key)),
            "reason": None,
        }
        try:
            info["base_url"] = self.base_url
            info["model"] = self.model
        except LLMError as exc:
            info["reason"] = exc.to_dict()
            return info
        try:
            self.api_key
        except LLMError as exc:
            info["reason"] = exc.to_dict()
            return info
        try:
            self._ensure_model_allowed(info["model"])
        except LLMError as exc:
            info["reason"] = exc.to_dict()
            return info
        info["configured"] = True
        return info

    # ---------- 调用 ----------
    def _payload(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float],
        max_tokens: Optional[int],
        stream: bool,
    ) -> Dict[str, Any]:
        model = self.model
        self._ensure_model_allowed(model)
        return {
            "model": model,
            "messages": messages,
            "temperature": self._resolve_temperature(temperature),
            "max_tokens": self._resolve_max_tokens(max_tokens),
            "stream": bool(stream),
        }

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        payload = self._payload(messages, temperature, max_tokens, stream=False)
        data = self._post(payload)
        return self._parse(data)

    def stream_chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        payload = self._payload(messages, temperature, max_tokens, stream=True)
        yield from self._post_stream(payload)

    # ---------- HTTP ----------
    def _make_client(self) -> Any:
        if self._client_factory is not None:
            return self._client_factory()
        return httpx.Client(timeout=httpx.Timeout(self.timeout, connect=min(10.0, self.timeout)))

    def _headers(self) -> Dict[str, str]:
        # 仅在请求头中携带密钥,绝不写入日志/错误响应。
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def _url(self) -> str:
        return self.base_url + _CHAT_PATH

    def _post(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        client = self._make_client()
        try:
            response = client.post(self._url(), json=payload, headers=self._headers())
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError("模型响应超时,请稍后重试。") from exc
        except httpx.HTTPError as exc:
            raise LLMUpstreamError(f"无法连接模型服务({type(exc).__name__})。") from exc
        finally:
            self._close(client)
        self._raise_for_status(response)
        try:
            data = response.json()
        except ValueError as exc:
            raise LLMUpstreamError("模型返回了非 JSON 响应。") from exc
        if not isinstance(data, dict):
            raise LLMUpstreamError("模型返回结构异常。")
        return data

    def _post_stream(self, payload: Dict[str, Any]) -> Iterator[str]:
        client = self._make_client()
        stream = getattr(client, "stream", None)
        if not callable(stream):
            # 客户端不支持流式:退化为一次性返回,保证功能可用。
            response = self._post(payload)
            yield self._parse(response).text
            return
        try:
            with stream("POST", self._url(), json=payload, headers=self._headers()) as response:
                if response.status_code >= 400:
                    response.read()
                    self._raise_for_status(response)
                for line in response.iter_lines():
                    if not line:
                        continue
                    if line.startswith("data:"):
                        line = line[len("data:"):].strip()
                    if not line or line == "[DONE]":
                        continue
                    try:
                        chunk = json.loads(line)
                    except ValueError:
                        continue
                    text = self._extract_delta(chunk)
                    if text:
                        yield text
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError("模型响应超时,请稍后重试。") from exc
        except httpx.HTTPError as exc:
            raise LLMUpstreamError(f"无法连接模型服务({type(exc).__name__})。") from exc
        finally:
            self._close(client)

    @staticmethod
    def _extract_delta(chunk: Dict[str, Any]) -> str:
        try:
            choice = chunk["choices"][0]
            delta = choice.get("delta") or {}
            content = delta.get("content")
        except (KeyError, IndexError, TypeError, AttributeError):
            return ""
        return content if isinstance(content, str) else ""

    @staticmethod
    def _close(client: Any) -> None:
        close = getattr(client, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass

    def _parse(self, data: Dict[str, Any]) -> LLMResponse:
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise LLMUpstreamError("模型返回结构异常,缺少 choices[0].message.content。")
        if not isinstance(text, str) or not text.strip():
            raise LLMEmptyResponseError("模型返回了空内容,请重试。")
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
        return LLMResponse(
            text=text,
            model=str(data.get("model") or self.model),
            provider=self.provider_key,
            raw=data,
            usage=usage,
        )

    def _raise_for_status(self, response: Any) -> None:
        status = int(getattr(response, "status_code", 0) or 0)
        if 200 <= status < 300:
            return
        message = self._error_message(response)
        lowered = message.casefold()
        if status in (401, 403):
            raise LLMAuthError("模型鉴权失败,请检查 LLM_API_KEY 是否正确或已过期。")
        if status == 402:
            raise LLMQuotaError("模型额度不足,请检查账户余额/资源包。")
        if status == 404:
            raise LLMUpstreamError(f"模型或接口不存在(404):{message}")
        if status == 429:
            if any(hint in lowered for hint in _QUOTA_HINTS):
                raise LLMQuotaError(
                    "模型额度已耗尽(429)。请检查账户余额/资源包;本服务不会自动切换到付费模型。"
                )
            raise LLMRateLimitError("模型触发限流(429),请稍后重试。")
        if status >= 500:
            raise LLMUpstreamError(f"模型服务暂时不可用({status})。")
        raise LLMUpstreamError(f"模型调用失败({status}):{message}")

    @staticmethod
    def _error_message(response: Any) -> str:
        try:
            body = response.json()
        except Exception:
            text = getattr(response, "text", "") or ""
            return str(text)[:300]
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict):
                return str(error.get("message") or error.get("code") or "")[:300]
            if isinstance(error, str):
                return error[:300]
            if body.get("message"):
                return str(body["message"])[:300]
        try:
            return json.dumps(body, ensure_ascii=False)[:300]
        except (TypeError, ValueError):
            return ""
