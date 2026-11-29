"""Parse JSON objects from model output, including markdown fences."""
from __future__ import annotations

import json
from typing import Any, Optional, Tuple


def parse_llm_json_object(text: str) -> Tuple[Optional[dict], Optional[str]]:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    try:
        parsed = json.loads(cleaned)
    except Exception:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(cleaned[start:end + 1])
            except Exception:
                return None, "模型返回的不是合法 JSON,已保留原文。"
        else:
            return None, "模型返回的不是合法 JSON,已保留原文。"
    if not isinstance(parsed, dict):
        return None, "模型返回的 JSON 顶层不是对象,已保留原文。"
    return parsed, None
