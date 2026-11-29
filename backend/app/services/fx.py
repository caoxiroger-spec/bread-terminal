"""Shared FX conversion for valuation quotes.

Supports USD <-> CNY in both directions and HKD via a USD cross.
Missing or invalid spots are reported, never invented.
"""
from __future__ import annotations

import math
import re
from typing import Optional

import httpx

from app.services import cache

_HEADERS = {"User-Agent": "Mozilla/5.0 Bread-terminal research"}
_TTL = 300
_PAIR_RE = re.compile(r"^[A-Z]{3}[A-Z]{3}$")


def infer_quote_currency(
    ticker: str | None = None,
    provider_currency: str | None = None,
) -> str:
    """Infer the quote currency from a ticker, else use the provider currency."""
    symbol = (ticker or "").strip().upper().replace("_", ".")
    suffix = symbol.rsplit(".", 1)[-1] if "." in symbol else ""
    if suffix in {"SH", "SZ", "BJ", "SS"}:
        return "CNY"
    if suffix in {"HK", "HKG"}:
        return "HKD"
    if suffix in {"KS", "KQ"}:
        return "KRW"
    if suffix in {"TW", "TWO"}:
        return "TWD"
    if suffix == "T":
        return "JPY"
    # Bare numeric tickers only: 6 digits are A-shares, 5 digits are Hong Kong.
    if symbol and "." not in symbol and symbol.isdigit():
        if len(symbol) == 6:
            return "CNY"
        if len(symbol) == 5:
            return "HKD"
    if provider_currency and str(provider_currency).strip():
        return str(provider_currency).strip().upper()
    return "USD"


def _parse_tencent_fx(text: str, pair: str) -> Optional[float]:
    match = re.search(r'v_fx' + re.escape(pair) + r'="([^"]*)"', text)
    if not match:
        return None
    parts = match.group(1).split("~")
    if len(parts) <= 3 or parts[2] != pair:
        return None
    try:
        value = float(parts[3])
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def spot_rate(pair: str) -> Optional[float]:
    """Return the public spot for a concatenated pair such as USDCNY or USDHKD."""
    pair = (pair or "").upper()
    if not _PAIR_RE.fullmatch(pair):
        return None

    def _fetch() -> Optional[float]:
        if pair == "USDCNY":
            from app.providers.tencent import TencentMarketProvider
            return TencentMarketProvider().get_usdcny()
        try:
            response = httpx.get(
                f"https://qt.gtimg.cn/q=fx{pair}",
                headers=_HEADERS,
                timeout=4.0,
            )
            response.raise_for_status()
            return _parse_tencent_fx(response.text, pair)
        except (httpx.HTTPError, OSError, ValueError):
            return None

    cached = cache.get_or_set(f"fx:spot:{pair}", _TTL, _fetch)
    if cached is None:
        return None
    try:
        value = float(cached)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value > 0 else None


def rate(base: str, quote: str) -> Optional[float]:
    """Units of quote currency per one unit of base currency."""
    base = (base or "").upper()
    quote = (quote or "").upper()
    if not base or not quote:
        return None
    if base == quote:
        return 1.0
    direct = spot_rate(f"{base}{quote}")
    if direct:
        return direct
    inverse = spot_rate(f"{quote}{base}")
    if inverse:
        return 1.0 / inverse
    if base != "USD" and quote != "USD":
        via_base = rate(base, "USD")
        via_quote = rate("USD", quote)
        if via_base and via_quote:
            return via_base * via_quote
    return None


def convert(amount: float, source: str, target: str) -> dict:
    """Convert amount from source to target. Never fabricates a rate."""
    source = (source or "").upper()
    target = (target or "").upper()
    result = {
        "value": None,
        "rate": None,
        "source_currency": source,
        "target_currency": target,
        "error": None,
    }
    try:
        value = float(amount)
    except (TypeError, ValueError):
        result["error"] = "amount is not a number"
        return result
    if not math.isfinite(value) or value <= 0:
        result["error"] = "amount must be finite and positive"
        return result
    fx = rate(source, target)
    if fx is None or not math.isfinite(fx) or fx <= 0:
        result["error"] = f"{source}/{target} rate unavailable"
        return result
    result["rate"] = fx
    result["value"] = value * fx
    return result
