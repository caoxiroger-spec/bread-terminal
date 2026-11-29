"""社交讨论聚合 Provider(真实数据,不限于 X)。

从公开、无需鉴权的社交/网络数据源抓取真实股票讨论:
  - StockTwits:公开 symbol stream API(已验证可用,主力来源)。
  - 雪球(Xueqiu):中文投资社区,匿名搜索接口(国内网络可用性好)。
  - Google News:稳定 RSS 资讯。
  - Reddit:公开 search JSON(尽力而为,默认关闭,可用 SOCIAL_REDDIT_ENABLED 打开)。

严格数据诚实原则:
  - 所有帖子 is_demo=False,并标注来源类别(category=stocktwits/xueqiu/news/reddit)。
  - 绝不把真实帖子伪装为演示数据。
  - 任一数据源失败不影响其他源(尽力聚合)。
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
from app.utils import safe_xml
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Dict, List, Optional

import urllib.request
import urllib.error

from app.providers.base import XProvider, ProviderUnavailableError

_UA = "dcf-terminal/1.0 (research terminal; contact: research)"
# 雪球对非浏览器 UA 会直接拒绝,使用常规浏览器 UA
_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
_XUEQIU_API = "https://xueqiu.com/query/v1/search/status.json"

# Reddit 经常被限流/超时,默认关闭;只 StockTwits 也能提供真实数据。
# 需要 Reddit 时设置环境变量 SOCIAL_REDDIT_ENABLED=true
_REDDIT_ENABLED = os.environ.get("SOCIAL_REDDIT_ENABLED", "false").lower() in ("1", "true", "yes")


def _http_get(url: str, timeout: int = 6, retries: int = 0) -> bytes:
    """短超时轻请求,避免一个慢源阻塞整个 API。"""
    last_err: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # 含网络错误与 4xx/5xx,统一重试(限流时可能仍失败)
            last_err = e
            if attempt < retries:
                time.sleep(0.3 * (attempt + 1))
    raise last_err if last_err else ProviderUnavailableError("社交数据源请求失败")


def _to_ts(value: Any) -> float:
    """将 created_at 统一为 epoch 秒。

    支持:epoch 秒/毫秒、ISO 字符串(带 Z 或 +hh:mm)、RFC2822("Wed Sep 02 12:00:00 +0800 2026")。
    解析失败返回 0.0。
    """
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        # 雪球等源常返回毫秒级时间戳(> 1e12)
        return float(value) / 1000.0 if abs(value) >= 1e12 else float(value)
    s = str(value).strip()
    if not s:
        return 0.0
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.timestamp()
    except Exception:
        pass
    try:
        return float(s)
    except Exception:
        pass
    try:
        # email.utils 支持数值时区(+0800)
        return parsedate_to_datetime(s).timestamp()
    except Exception:
        return 0.0


class SocialAggregateProvider(XProvider):
    """聚合雪球 + StockTwits + Google News(+ 可选 Reddit)的真实股票讨论。"""

    name = "social"
    configured = True

    def is_configured(self) -> bool:
        return True

    def _fetch_google_news(self, ticker: str) -> List[Dict[str, Any]]:
        """Google News RSS:稳定、无需 API Key 的真实相关资讯 fallback。"""
        query = urllib.parse.quote_plus(f"{ticker} stock")
        url = f"https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
        try:
            # 5s 超时:该源被限流时快速失败,避免前端长时间等待
            raw = _http_get(url, timeout=5, retries=0)
            root = safe_xml.fromstring(raw)
        except Exception:
            return []
        items = root.findall(".//item")
        out: List[Dict[str, Any]] = []
        for it in items[:30]:
            title = (it.findtext("title") or "").strip()
            link = (it.findtext("link") or "").strip()
            pub = (it.findtext("pubDate") or "").strip()
            if not title:
                continue
            created_at: Optional[str] = None
            if pub:
                try:
                    created_at = parsedate_to_datetime(pub).isoformat()
                except Exception:
                    created_at = None
            out.append({
                "id": f"gn_{abs(hash(title + link)) % (10 ** 10)}",
                "text": title,
                "created_at": created_at,
                "url": link,
                "author": {
                    "handle": "Google News",
                    "name": "Google News",
                    "verified": False,
                    "followers": 0,
                    "category": "news",
                },
                "public_metrics": {},
                "is_demo": False,
            })
        return out

    def get_recent_posts(
        self,
        query: str,
        max_results: int = 50,
        since_minutes: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        ticker = (query or "").upper().replace("$", "").strip()
        if not ticker:
            return []

        posts: List[Dict[str, Any]] = []

        # 并发抓取;雪球(中文)+ StockTwits(英文)互补,Google News 作为稳定 fallback。
        jobs: Dict[str, Callable[[str], List[Dict[str, Any]]]] = {
            "xueqiu": self._fetch_xueqiu,
            "stocktwits": self._fetch_stocktwits,
            "google_news": self._fetch_google_news,
        }
        if _REDDIT_ENABLED:
            jobs["reddit"] = self._fetch_reddit

        with ThreadPoolExecutor(max_workers=max(len(jobs), 1)) as ex:
            futures = {ex.submit(fn, ticker): name for name, fn in jobs.items()}
            for fut in as_completed(futures):
                name = futures[fut]
                try:
                    posts.extend(fut.result())
                except Exception:
                    # 单源失败不应阻塞整体
                    pass

        if not posts:
            raise ProviderUnavailableError("无可用的社交数据源(雪球/StockTwits/Reddit/Google News 均不可达)")

        # 去重(按 id)
        seen = set()
        out: List[Dict[str, Any]] = []
        for p in posts:
            pid = p.get("id")
            if pid in seen:
                continue
            seen.add(pid)
            out.append(p)

        # 时间过滤
        if since_minutes is not None:
            cutoff = time.time() - since_minutes * 60
            out = [p for p in out if _to_ts(p.get("created_at")) >= cutoff]

        # 按时间倒序
        out.sort(key=lambda p: _to_ts(p.get("created_at")), reverse=True)
        return out[:max_results]

    def _fetch_stocktwits(self, ticker: str) -> List[Dict[str, Any]]:
        url = f"https://api.stocktwits.com/api/2/streams/symbol/{ticker}.json"
        raw = _http_get(url)
        data = json.loads(raw.decode("utf-8", "ignore"))
        msgs = data.get("messages", [])
        out: List[Dict[str, Any]] = []
        for m in msgs:
            u = m.get("user", {})
            out.append({
                "id": f"st_{m['id']}",
                "text": (m.get("body") or "").strip(),
                "created_at": m.get("created_at"),
                "url": f"https://stocktwits.com/message/{m['id']}",
                "author": {
                    "handle": u.get("username"),
                    "name": u.get("name"),
                    "verified": bool(u.get("official", False)),
                    "followers": u.get("followers") or 0,
                    "category": "stocktwits",
                },
                "public_metrics": {"like_count": 0, "retweet_count": 0, "reply_count": 0},
                "is_demo": False,
            })
        return out

    def _fetch_reddit(self, ticker: str) -> List[Dict[str, Any]]:
        subs = ["stocks", "wallstreetbets", ticker]
        out: List[Dict[str, Any]] = []
        for sub in subs:
            url = (
                f"https://www.reddit.com/r/{sub}/search.json"
                f"?q={ticker}&restrict_sr=1&sort=new&limit=15&t=month"
            )
            try:
                raw = _http_get(url, timeout=4, retries=0)
                data = json.loads(raw.decode("utf-8", "ignore"))
            except Exception:
                continue
            for c in data.get("data", {}).get("children", []):
                d = c.get("data", {})
                text = f"{d.get('title', '')} {d.get('selftext', '')}".strip()
                if not text:
                    continue
                out.append({
                    "id": f"rd_{d.get('id')}",
                    "text": text,
                    "created_at": d.get("created_utc"),
                    "url": f"https://www.reddit.com{d.get('permalink', '')}",
                    "author": {
                        "handle": d.get("author"),
                        "name": d.get("author"),
                        "verified": False,
                        "followers": 0,
                        "category": "reddit",
                    },
                    "public_metrics": {
                        "like_count": d.get("ups", 0) or 0,
                        "retweet_count": 0,
                        "reply_count": d.get("num_comments", 0) or 0,
                    },
                    "is_demo": False,
                })
        return out

    def _fetch_xueqiu(self, ticker: str) -> List[Dict[str, Any]]:
        """雪球(中文投资社区)匿名抓取。

        雪球搜索接口要求先访问首页种下匿名 cookie(xq_a_token 等),
        再携带浏览器 UA + Referer 调用 query/v1/search/status.json。
        任一环节失败都返回空列表,不阻塞其他源。
        """
        try:
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
            # 1) 种 cookie(首页失败不影响后续尝试)
            try:
                req0 = urllib.request.Request(
                    "https://xueqiu.com/", headers={"User-Agent": _BROWSER_UA}
                )
                with opener.open(req0, timeout=5) as _:
                    pass
            except Exception:
                pass
            # 2) 搜索最近讨论
            params = urllib.parse.urlencode({
                "count": 10,
                "comment": 0,
                "symbol": ticker,
                "hl": 0,
                "source": "all",
                "sort": "time",
                "page": 1,
                "q": ticker,
            })
            req = urllib.request.Request(
                f"{_XUEQIU_API}?{params}",
                headers={
                    "User-Agent": _BROWSER_UA,
                    "Accept": "application/json, text/plain, */*",
                    "Referer": f"https://xueqiu.com/k?q={urllib.parse.quote(ticker)}",
                    "X-Requested-With": "XMLHttpRequest",
                },
            )
            with opener.open(req, timeout=6) as r:
                data = json.loads(r.read().decode("utf-8", "ignore"))
        except Exception:
            return []

        items = data.get("list") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return []

        out: List[Dict[str, Any]] = []
        for it in items[:30]:
            if not isinstance(it, dict):
                continue
            sid = it.get("id")
            text = (
                it.get("text")
                or it.get("description")
                or it.get("title")
                or ""
            ).strip()
            if not text or not sid:
                continue
            u = it.get("user")
            u = u if isinstance(u, dict) else {}
            screen = u.get("screen_name") or u.get("name") or "雪球用户"
            uid = u.get("id")
            created = _to_ts(it.get("created_at"))
            out.append({
                "id": f"xq_{sid}",
                "text": text,
                "created_at": created if created > 0 else None,
                "url": (
                    f"https://xueqiu.com/{uid}/{sid}"
                    if uid
                    else f"https://xueqiu.com/S/{ticker}"
                ),
                "author": {
                    "handle": screen,
                    "name": screen,
                    "verified": bool(u.get("verified") or u.get("status") == "verified"),
                    "followers": int(u.get("followers_count") or u.get("followers") or 0),
                    "category": "xueqiu",
                },
                "public_metrics": {
                    "like_count": int(it.get("like_count") or it.get("likes") or 0),
                    "retweet_count": int(it.get("retweet_count") or it.get("share_count") or 0),
                    "reply_count": int(it.get("reply_count") or it.get("comment_count") or 0),
                },
                "is_demo": False,
            })
        return out
