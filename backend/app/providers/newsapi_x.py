"""NewsAPI → XPost 适配器。

将 NewsAPI 的头条/所有新闻转换为 XPost 结构,作为官方 X API 的免费替代真实数据源。
免费账户:100 requests/day;商业账户额度更高。
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

import httpx

from app.providers.base import ProviderUnavailableError, XProvider


class NewsApiXProvider(XProvider):
    """NewsAPI Everything 端点,返回真实市场新闻(标记 is_demo=False)。"""

    name = "newsapi"
    configured = True
    BASE = "https://newsapi.org/v2/everything"

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or ""
        self.configured = bool(self.api_key)

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def get_recent_posts(
        self,
        query: str,
        max_results: int = 50,
        since_minutes: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        if not self.api_key:
            raise ProviderUnavailableError("NewsAPI Key 未配置")

        params: Dict[str, Any] = {
            "q": query,
            "language": "en",
            "sortBy": "publishedAt",
            "pageSize": min(max_results, 100),
            "apiKey": self.api_key,
        }
        if since_minutes is not None:
            # NewsAPI 接受 from 参数 ISO 8601
            from datetime import datetime, timedelta, timezone
            params["from"] = (datetime.now(timezone.utc) - timedelta(minutes=since_minutes)).isoformat()

        try:
            with httpx.Client(timeout=15) as client:
                resp = client.get(self.BASE, params=params)
        except httpx.TimeoutException:
            raise ProviderUnavailableError("NewsAPI 请求超时")

        if resp.status_code == 401:
            raise ProviderUnavailableError("NewsAPI 认证失败(Key 无效)")
        if resp.status_code == 429:
            raise ProviderUnavailableError("NewsAPI 限流,请稍后重试")
        resp.raise_for_status()

        data = resp.json()
        if data.get("status") != "ok":
            raise ProviderUnavailableError(f"NewsAPI 错误: {data.get('message', 'unknown')}")

        articles = data.get("articles", []) or []
        out = []
        for a in articles:
            source = a.get("source") or {}
            title = (a.get("title") or "").strip()
            desc = (a.get("description") or "").strip()
            text = f"{title}{' - ' if title and desc else ''}{desc}".strip()
            if not text:
                continue
            url = a.get("url") or ""
            uid = hashlib.md5(url.encode()).hexdigest()[:16] if url else f"newsapi_{len(out)}"
            out.append(
                {
                    "id": uid,
                    "text": text,
                    "created_at": a.get("publishedAt"),
                    "url": url,
                    "author": {
                        "handle": source.get("name", "NewsAPI"),
                        "name": source.get("name", "NewsAPI"),
                        "verified": False,
                        "followers": None,
                        "category": "news",
                    },
                    "public_metrics": {
                        "like_count": None,
                        "retweet_count": None,
                    },
                    "is_demo": False,
                    "source_name": source.get("name", "NewsAPI"),
                }
            )
        return out
