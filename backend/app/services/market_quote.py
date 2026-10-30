"""Shared quote checks for workbook monitoring and formal price alerts."""
from datetime import datetime, timezone
from math import isfinite


def quote_error(data):
    """Return why a quote cannot be used, or None when it is verifiable.

    Keep the workbook monitor's five-day allowance for weekends/market holidays
    and five-minute clock tolerance. Fetch/cache timestamps are not quote times.
    """
    price = data.get("price")
    if not data.get("data_available") or data.get("is_demo"):
        return "行情不可用或为模拟数据，暂停价格预警"
    if isinstance(price, bool) or not isinstance(price, (int, float)) or not isfinite(price) or price <= 0:
        return "行情价格无效，暂停价格预警"
    try:
        timestamp = data.get("market_time")
        if isinstance(timestamp, str):
            timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if not isinstance(timestamp, datetime) or timestamp.utcoffset() is None:
            raise ValueError("行情时间缺失")
        age = (datetime.now(timezone.utc) - timestamp).total_seconds()
        if age > 5 * 86400 or age < -300:
            raise ValueError("行情时间过旧或异常")
    except (ValueError, TypeError, OverflowError):
        return "行情时间不可核验或已过期，暂停价格预警"
    return None
