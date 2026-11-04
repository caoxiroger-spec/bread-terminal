"""Shared quote checks for workbook monitoring and formal price alerts."""
from datetime import datetime, timezone
from math import isfinite

MAX_QUOTE_AGE_SECONDS = 24 * 60 * 60
MAX_FUTURE_SKEW_SECONDS = 60


def quote_error(data, *, now=None):
    """Return why a quote cannot be used, or None when it is verifiable.

    Match the overview's conservative 24h/60s policy. This is an age bound,
    not a trading calendar or a guarantee of real-time prices. Older closes
    remain reference-only, including weekends/holidays. Never refresh their
    age using fetch/cache timestamps. ``now`` permits exact boundary tests.
    """
    price = data.get("price")
    if (data.get("data_available") is not True or data.get("is_demo")
            or (data.get("source") or {}).get("provider") == "mock"):
        return "行情不可用或为模拟数据，暂停价格预警"
    if isinstance(price, bool) or not isinstance(price, (int, float)) or not isfinite(price) or price <= 0:
        return "行情价格无效，暂停价格预警"
    try:
        timestamp = data.get("market_time")
        if isinstance(timestamp, str):
            timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if not isinstance(timestamp, datetime) or timestamp.utcoffset() is None:
            raise ValueError("行情时间缺失")
        age = ((now if now is not None else datetime.now(timezone.utc)) - timestamp).total_seconds()
        if age > MAX_QUOTE_AGE_SECONDS or age < -MAX_FUTURE_SKEW_SECONDS:
            raise ValueError("行情时间过旧或异常")
    except (ValueError, TypeError, OverflowError):
        return "行情时间不可核验或已过期，暂停价格预警"
    return None
