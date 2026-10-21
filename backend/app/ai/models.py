"""LLM 免费模型白名单与各平台默认配置。

费用控制原则:
- 只有白名单内的免费模型才允许调用;
- 未在白名单中的模型(含 glm-4.7-flashx 等收费模型)一律拒绝,
  绝不在限流/额度耗尽/不可用时静默切换到付费模型;
- 新增平台时只需在此登记默认地址与免费模型,无需改动调用方代码。
"""
from __future__ import annotations

from typing import Dict, FrozenSet

# 各平台官方 OpenAI 兼容地址与默认免费模型。
# 注意:base_url 必须是平台官方地址,不能写成 OpenAI 官方地址。
PROVIDER_DEFAULTS: Dict[str, Dict[str, str]] = {
    "zhipu": {
        "base_url": "https://open.bigmodel.cn/api/paas/v4/",
        "model": "glm-4.7-flash",
    },
}

# 免费模型白名单(按 provider 分组)。
FREE_MODEL_WHITELIST: Dict[str, FrozenSet[str]] = {
    "zhipu": frozenset({"glm-4.7-flash"}),
}

# 显式标注的收费/不可用模型:命中时给出清晰提示,便于排查误配置。
PAID_MODEL_DENYLIST: FrozenSet[str] = frozenset(
    {
        "glm-4.7-flashx",  # 与免费模型仅一个字母之差,必须显式拦截
        "glm-4.7",
        "glm-4.6",
        "glm-4-plus",
        "glm-4.5",
        "glm-4-air",
        "gpt-4o",
        "gpt-4o-mini",
        "claude-3-5-sonnet",
        "gemini-1.5-pro",
    }
)


def normalize_provider(provider: str) -> str:
    """把常见别名归一化为白名单中的 provider 名称。"""
    value = (provider or "").strip().lower()
    return {"glm": "zhipu", "zhipuai": "zhipu", "bigmodel": "zhipu"}.get(value, value)


def provider_default(provider: str, key: str) -> str:
    return PROVIDER_DEFAULTS.get(normalize_provider(provider), {}).get(key, "")


def free_models(provider: str) -> FrozenSet[str]:
    return FREE_MODEL_WHITELIST.get(normalize_provider(provider), frozenset())


def is_free_model(provider: str, model: str) -> bool:
    return (model or "").strip() in free_models(provider)


def is_paid_model(model: str) -> bool:
    return (model or "").strip().lower() in PAID_MODEL_DENYLIST


def has_free_models(provider: str) -> bool:
    return bool(free_models(provider))
