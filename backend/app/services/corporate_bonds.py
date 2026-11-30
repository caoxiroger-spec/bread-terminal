"""Watchlist issuer corporate bonds from official public exchange pages.

Prices and exchange yields come from Deutsche Boerse / Boerse Frankfurt public
JSON used by the official bond datasheet. FINRA TRACE pages returned 403 and
are recorded as an unavailable source, not bypassed. This module never writes
Excel workbooks or assumption revisions.
"""
from __future__ import annotations

import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from urllib.parse import quote

import httpx

from app.config import settings

CACHE_PATH = settings.resolved_data_dir() / "corporate_bonds.json"
TTL = 300
_stop = threading.Event()
SEARCH_URL = "https://api.live.deutsche-boerse.com/v1/tradingview/search"
PRICE_URL = "https://api.live.deutsche-boerse.com/v1/data/price_information/single"
BOND_DATA_URL = "https://api.live.deutsche-boerse.com/v1/bonds/api/v1/data"
BOND_PAGE_BASE = "https://live.deutsche-boerse.com/bond"
USER_AGENT = "Mozilla/5.0 Bread-terminal public financial research"
ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
EXCLUDE_RE = re.compile(
    r"\b(ETP|ETF|Zertifikat|Certificate|Warrant|Option|IncomeShares|Leverage Shares|CDR|Notes Linked|Structured)\b",
    re.I,
)

WORKBOOK_UNIVERSE = ["AAPL", "ARM", "BRK.B", "GLW", "GOOG", "MRVL", "MSFT", "MU", "NVDA", "PDD", "TSLA", "TSM"]

# Conservative issuer identity. Related financing subsidiaries are included only
# when the listed name or ISIN prefix matches, and the relationship is labelled
# as name-based identification, not a verified guarantee.
ISSUER_PROFILES = {
    "AAPL": {
        "stock_name": "Apple Inc.",
        "legal_names": ["Apple Inc."],
        "search": ["Apple Inc.", "US037833"],
        "isin_prefixes": ["US037833"],
        "related": [],
    },
    "ARM": {
        "stock_name": "Arm Holdings plc",
        "legal_names": ["Arm Holdings plc", "Arm Holdings", "ARM Holdings"],
        "search": ["Arm Holdings", "ARM Holdings", "US042068"],
        "isin_prefixes": ["US042068"],
        "related": [],
    },
    "BRK.B": {
        "stock_name": "Berkshire Hathaway Inc.",
        "legal_names": ["Berkshire Hathaway Inc."],
        "search": ["Berkshire Hathaway", "US084670", "US084664", "US084659"],
        "isin_prefixes": ["US084670"],
        "related": [
            {"name": "Berkshire Hathaway Finance Corp.", "isin_prefixes": ["US084664"], "relation": "名称可识别的融资子公司/关联发行人；本页未核验对母公司的担保，不视为与 Berkshire Hathaway Inc. 同一发行人"},
            {"name": "Berkshire Hathaway Energy Co.", "isin_prefixes": ["US084659"], "relation": "名称可识别的能源子公司/关联发行人；本页未核验对母公司的担保，不视为与 Berkshire Hathaway Inc. 同一发行人"},
        ],
    },
    "GLW": {
        "stock_name": "Corning Incorporated",
        "legal_names": ["Corning Inc.", "Corning Incorporated"],
        "search": ["Corning Inc.", "US219350"],
        "isin_prefixes": ["US219350"],
        "related": [],
    },
    "GOOG": {
        "stock_name": "Alphabet Inc.",
        "legal_names": ["Alphabet Inc."],
        "search": ["Alphabet Inc.", "Google LLC", "US02079K", "US38259P"],
        "isin_prefixes": ["US02079K"],
        "related": [
            {"name": "Google LLC", "isin_prefixes": ["US38259P"], "relation": "名称可识别的营运子公司；股票代码 GOOG 对应母公司 Alphabet Inc.，本页未核验担保"},
        ],
    },
    "MRVL": {
        "stock_name": "Marvell Technology, Inc.",
        "legal_names": ["Marvell Technology Inc.", "Marvell Technology, Inc."],
        "search": ["Marvell Technology", "US573874"],
        "isin_prefixes": ["US573874"],
        "related": [],
    },
    "MSFT": {
        "stock_name": "Microsoft Corporation",
        "legal_names": ["Microsoft Corp.", "Microsoft Corporation"],
        "search": ["Microsoft Corp", "US594918"],
        "isin_prefixes": ["US594918"],
        "related": [],
    },
    "MU": {
        "stock_name": "Micron Technology, Inc.",
        "legal_names": ["Micron Technology Inc.", "Micron Technology, Inc."],
        "search": ["Micron Technology", "US595112"],
        "isin_prefixes": ["US595112"],
        "related": [],
    },
    "NVDA": {
        "stock_name": "NVIDIA Corporation",
        "legal_names": ["NVIDIA Corp.", "NVIDIA Corporation", "NVIDIA Corp"],
        "search": ["NVIDIA Corp", "US67066G"],
        "isin_prefixes": ["US67066G"],
        "related": [],
    },
    "PDD": {
        "stock_name": "PDD Holdings Inc.",
        "legal_names": ["PDD Holdings Inc.", "PDD Holdings", "Pinduoduo"],
        "search": ["PDD Holdings", "Pinduoduo", "US722304"],
        "isin_prefixes": ["US722304", "US69318W"],
        "related": [],
    },
    "TSLA": {
        "stock_name": "Tesla, Inc.",
        "legal_names": ["Tesla Inc.", "Tesla, Inc."],
        "search": ["Tesla Inc.", "Tesla, Inc", "US88160R"],
        "isin_prefixes": ["US88160R"],
        "related": [],
    },
    "TSM": {
        "stock_name": "Taiwan Semiconductor Manufacturing Company Limited",
        "legal_names": ["Taiwan Semiconductor Manufacturing", "Taiwan Semiconductor Manufacturing Co.", "TSMC Ltd.", "TSMC Limited"],
        "search": ["TSMC Global", "TSMC Arizona", "Taiwan Semiconductor", "USG91139", "US872898"],
        "isin_prefixes": [],
        "related": [
            {"name": "TSMC Global Ltd.", "isin_prefixes": ["USG91139"], "relation": "名称可识别的融资子公司；股票 TSM 为上市主体/ADR，本页未核验担保，不把子公司债当作母公司直接发行"},
            {"name": "TSMC Arizona Corp.", "isin_prefixes": ["US872898"], "relation": "名称可识别的子公司；股票 TSM 为上市主体/ADR，本页未核验担保"},
        ],
    },
}

_cache = {}
_lock = threading.RLock()
_loaded = False
_warming = False
_refresh_state = {"status": "idle", "started_at": None, "finished_at": None, "error": None}


def now():
    return datetime.now(timezone.utc).isoformat()


def canonical_ticker(ticker):
    text = (ticker or "").strip().upper().replace("_", ".")
    if text in {"GOOGL"}:
        return "GOOG"
    return text


def norm_name(value):
    text = (value or "").lower().replace("&", " and ")
    text = text.replace("corporation", "corp").replace("incorporated", "inc")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def extract_isin(symbol, fallback=None):
    raw = (symbol or fallback or "").strip()
    if ":" in raw:
        raw = raw.split(":")[-1]
    raw = raw.strip().upper()
    return raw if ISIN_RE.match(raw) else None


def extract_mic(symbol, fallback="XFRA"):
    raw = (symbol or "").strip()
    if ":" in raw:
        return raw.split(":", 1)[0].upper()
    return fallback


def bond_page_url(isin, name):
    slug_source = f"{isin} {name or ''}"
    slug = re.sub(r"[^a-z0-9]+", "-", slug_source.lower()).strip("-")
    return f"{BOND_PAGE_BASE}/{slug}"


def name_matches(bond_name, legal):
    bond, legal_n = norm_name(bond_name), norm_name(legal)
    if not bond or not legal_n:
        return False
    return bond == legal_n or bond.startswith(legal_n + " ")


def classify_hit(profile, description, isin):
    if not description or EXCLUDE_RE.search(description):
        return None
    related = sorted(profile.get("related") or [], key=lambda row: len(norm_name(row.get("name") or "")), reverse=True)
    for row in related:
        prefixes = [p.upper() for p in row.get("isin_prefixes") or []]
        if name_matches(description, row.get("name")) or (isin and any(isin.startswith(p) for p in prefixes)):
            if prefixes and isin and not any(isin.startswith(p) for p in prefixes) and not name_matches(description, row.get("name")):
                continue
            return {
                "issuer_name": row.get("name"),
                "issuer_kind": "related",
                "relationship": row.get("relation"),
                "match_basis": "related_name_or_isin_prefix",
            }
    for legal in profile.get("legal_names") or []:
        if name_matches(description, legal):
            return {
                "issuer_name": legal,
                "issuer_kind": "parent",
                "relationship": "与关注股票同一上市主体/直接发行人（按债券名称匹配）",
                "match_basis": "parent_legal_name",
            }
    if isin and any(isin.startswith(p.upper()) for p in profile.get("isin_prefixes") or []):
        family = norm_name((profile.get("legal_names") or [""])[0]).split(" ")[0]
        if family and norm_name(description).startswith(family):
            return {
                "issuer_name": (profile.get("legal_names") or [None])[0],
                "issuer_kind": "parent",
                "relationship": "ISIN 发行人前缀与债券名称族称同时匹配；仍以债券名称中的发行人为准",
                "match_basis": "isin_prefix_and_family_name",
            }
    return None


def coupon_type(name, coupon, cycle):
    text = name or ""
    if re.search(r"\b(FRN|floating|float|SOFR|SONIA|EURIBOR|LIBOR)\b", text, re.I):
        return "浮动"
    if re.search(r"\b(perpetual|perp)\b", text, re.I):
        return "永续/特殊（类型待核）"
    if coupon is None:
        return None
    if cycle == 1:
        return "固定（每年1次）"
    if cycle == 2:
        return "固定（每年2次）"
    if cycle == 4:
        return "固定（每季）"
    return "固定"


def number(value):
    if value is None or value == "":
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def load_cache():
    global _loaded
    with _lock:
        if _loaded:
            return
        try:
            _cache.update(json.loads(CACHE_PATH.read_text()))
        except (OSError, ValueError, TypeError):
            pass
        _loaded = True


def persist_cache():
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = CACHE_PATH.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with _lock:
            payload = json.dumps(_cache, ensure_ascii=False, allow_nan=False)
        temporary.write_text(payload)
        temporary.replace(CACHE_PATH)
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def cache_get(key):
    load_cache()
    with _lock:
        value = _cache.get(key)
    return dict(value) if isinstance(value, dict) else None


def cache_put(key, payload, persist=True):
    load_cache()
    with _lock:
        _cache[key] = payload
    if persist:
        persist_cache()
    return dict(payload)


def cache_fresh(entry, refresh=False):
    if not entry or refresh:
        return False
    try:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(entry["last_checked_at"])).total_seconds()
    except (ValueError, KeyError, TypeError):
        return False
    return 0 <= age < TTL and not entry.get("stale")


def http_get(url, params=None):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    response = httpx.get(url, headers=headers, params=params, timeout=httpx.Timeout(18, connect=5), follow_redirects=True)
    response.raise_for_status()
    return response.json()


def fetch_search(query, limit=100):
    data = http_get(SEARCH_URL, {"query": query, "limit": limit})
    if not isinstance(data, list):
        raise ValueError(f"债券搜索未返回列表：{query}")
    return data


def fetch_price(isin, mic="XFRA"):
    data = http_get(PRICE_URL, {"isin": isin, "mic": mic})
    if not isinstance(data, dict):
        raise ValueError("价格接口未返回对象")
    return data


def fetch_bond_data(isin):
    data = http_get(BOND_DATA_URL, {"isin": isin})
    if not isinstance(data, dict):
        raise ValueError("债券条款/收益率接口未返回对象")
    return data


def pick_hits(profile, search_rows):
    chosen = {}
    rejected = []
    for row in search_rows or []:
        kind = str(row.get("type") or "")
        if kind.lower() not in {"anleihe", "bond"}:
            continue
        description = (row.get("description") or row.get("name") or "").strip()
        isin = extract_isin(row.get("symbol") or row.get("full_name"))
        if not isin:
            rejected.append({"name": description, "reason": "无有效 ISIN，已忽略以免误配"})
            continue
        classification = classify_hit(profile, description, isin)
        if not classification:
            rejected.append({"name": description, "isin": isin, "reason": "名称或标识无法可靠对应此关注股票发行人"})
            continue
        mic = extract_mic(row.get("symbol") or row.get("full_name"))
        current = chosen.get(isin)
        # Prefer Frankfurt official venue when the same ISIN is listed twice.
        if current and current.get("mic") == "XFRA" and mic != "XFRA":
            continue
        chosen[isin] = {
            **classification,
            "isin": isin,
            "name": description,
            "mic": mic,
            "exchange": row.get("exchange") or ("Frankfurt" if mic == "XFRA" else mic),
            "search_symbol": row.get("symbol"),
        }
    return list(chosen.values()), rejected


def price_block(price, retrieved_at, source_url):
    if not price:
        return {
            "available": False,
            "gap": "公开源未返回该券价格",
        }
    last = number(price.get("lastPrice"))
    currency = ((price.get("currency") or {}) if isinstance(price.get("currency"), dict) else {})
    currency_code = currency.get("originalValue")
    traded_in_percent = bool(price.get("tradedInPercent"))
    if last is None:
        return {
            "available": False,
            "currency": currency_code,
            "traded_in_percent": traded_in_percent,
            "quote_time": price.get("timestampLastPrice"),
            "gap": "交易所未给出可用最新价",
            "source_url": source_url,
            "source": "Deutsche Boerse price_information",
        }
    return {
        "available": True,
        "last_price": last,
        "bid": number(price.get("bid")),
        "ask": number(price.get("ask")),
        "currency": currency_code,
        "unit": "每100面值" if traded_in_percent else (f"价格（{currency_code or '未标明单位'}）"),
        "quotation": "净价口径需与条款接口的 cleanPrice 对照；本字段为交易所 lastPrice",
        "traded_in_percent": traded_in_percent,
        "price_fixings": price.get("priceFixings"),
        "quote_time": price.get("timestampLastPrice"),
        "day_high": number(price.get("dayHigh")),
        "day_low": number(price.get("dayLow")),
        "previous_close": number(price.get("closingPricePrevTradingDay")),
        "mic": price.get("mic"),
        "source": "Deutsche Boerse / Boerse Frankfurt official price_information",
        "source_url": source_url,
        "frequency": "交易时段内随交易所更新；无成交时可能沿用上次定价",
        "retrieved_at": retrieved_at,
    }


def assemble_bond(hit, price, terms, retrieved_at, check_at, errors):
    isin = hit["isin"]
    page = bond_page_url(isin, hit.get("name"))
    price_url = f"{PRICE_URL}?isin={quote(isin)}&mic={quote(hit.get('mic') or 'XFRA')}"
    terms_url = f"{BOND_DATA_URL}?isin={quote(isin)}"
    name = (terms or {}).get("name") or hit.get("name")
    coupon = number((terms or {}).get("coupon"))
    # Exchange coupon is in percent units (2.85 = 2.85%).
    cycle = (terms or {}).get("interestPaymentCycle")
    try:
        cycle = int(cycle) if cycle is not None else None
    except (TypeError, ValueError):
        cycle = None
    clean = number((terms or {}).get("cleanPrice"))
    dirty = number((terms or {}).get("dirtyPrice"))
    yield_pa = number((terms or {}).get("yieldPa"))
    price_info = price_block(price, retrieved_at, price_url)
    last_price = price_info.get("last_price") if price_info.get("available") else None
    display_clean = clean if clean is not None else (last_price if price_info.get("traded_in_percent") else None)
    gaps = []
    if errors:
        gaps.extend(errors)
    if display_clean is None and last_price is None:
        gaps.append("无可用公开价格，因此不展示虚构行情，也不计算或转述到期收益率")
    if yield_pa is None:
        gaps.append("交易所未给出官方年收益率（yieldPa）；本页不把票息当作收益率，也不在条款/结算约定不清时自行估算")
    cusip = isin[2:11] if isin.startswith("US") and len(isin) == 12 else None
    bond = {
        "isin": isin,
        "cusip": cusip,
        "name": name,
        "ticker": hit.get("ticker"),
        "stock_name": hit.get("stock_name"),
        "issuer_name": hit.get("issuer_name") or name,
        "issuer_kind": hit.get("issuer_kind"),
        "relationship": hit.get("relationship"),
        "match_basis": hit.get("match_basis"),
        "mic": (price or {}).get("mic") or hit.get("mic"),
        "exchange": hit.get("exchange"),
        "currency": price_info.get("currency") or None,
        "coupon_percent": coupon,
        "coupon_unit": "percent" if coupon is not None else None,
        "coupon_type": coupon_type(name, coupon, cycle),
        "interest_payment_cycle": cycle,
        "first_interest_date": (terms or {}).get("firstInterestDate"),
        "next_interest_date": (terms or {}).get("nextInterestDate"),
        "interest_run_from": (terms or {}).get("interestRunFrom"),
        "maturity": (terms or {}).get("maturity"),
        "term_to_maturity_years": number((terms or {}).get("termToMaturity")),
        "issue_volume": None,
        "outstanding_amount": None,
        "callable": None,
        "seniority": None,
        "rating": None,
        "price": price_info,
        "clean_price": display_clean,
        "dirty_price": dirty,
        "accrued_interest": number((terms or {}).get("accruedInterest")),
        "accrued_interest_days": (terms or {}).get("accruedInterestDays"),
        "price_unit": "每100面值",
        "yield_pa_percent": yield_pa,
        "yield_label": "交易所按最新净价计算的年收益率（yieldPa）" if yield_pa is not None else None,
        "yield_kind": "exchange_official_yield_pa" if yield_pa is not None else None,
        "yield_is_ytm": None if yield_pa is None else False,
        "yield_disclaimer": "该值来自法兰克福交易所债券数据表官方计算，不是票息。来源未单独标注是到期收益率（YTM）还是最差收益率（YTW）；若债券可赎回，该值不一定等于到期收益率。本页不把该值自动写入模型融资成本。" if yield_pa is not None else None,
        "ytw": None,
        "ytc": None,
        "duration": number((terms or {}).get("duration")),
        "modified_duration": number((terms or {}).get("modifiedDuration")),
        "trading_day": (terms or {}).get("tradingDay"),
        "settlement_date": (terms or {}).get("valuta"),
        "quote_time": price_info.get("quote_time"),
        "retrieved_at": retrieved_at,
        "last_checked_at": check_at,
        "source_name": "Deutsche Boerse / Boerse Frankfurt official public API",
        "source_url": page,
        "terms_source_url": terms_url,
        "price_source_url": price_url,
        "frequency": "交易日随交易所更新；进入页面或手动刷新时按5分钟缓存重新确认",
        "stale": False,
        "gaps": gaps,
        "model_write": False,
    }
    if yield_pa is not None and coupon is not None and abs(yield_pa - coupon) < 1e-9:
        bond["gaps"].append("官方年收益率与票息数值相同，已原样展示但请人工核对，不把票息当作已验证的到期收益率")
    return bond


def enrich_hit(hit):
    checked = now()
    errors = []
    price = None
    terms = None
    try:
        price = fetch_price(hit["isin"], hit.get("mic") or "XFRA")
    except Exception as exc:
        errors.append(f"价格读取失败：{type(exc).__name__}: {str(exc)[:160]}")
    try:
        terms = fetch_bond_data(hit["isin"])
        if terms == {}:
            terms = None
            errors.append("条款/官方收益率接口返回空对象")
    except Exception as exc:
        errors.append(f"条款或官方收益率读取失败：{type(exc).__name__}: {str(exc)[:160]}")
    retrieved = now() if (price or terms) else None
    bond = assemble_bond(hit, price, terms, retrieved or checked, checked, errors)
    if not price and not terms:
        bond["stale"] = False
    return bond


def issuer_gap_message(ticker, profile, hits, search_errors):
    if search_errors and not hits:
        return f"公开债券搜索失败，未写入任何虚构债券记录。{'；'.join(search_errors)}"
    if hits:
        return None
    return (
        f"在可合法读取的法兰克福交易所公开搜索中，未找到可核验且能匹配 {ticker} / {profile.get('stock_name')} 发行人的公司债券。"
        "这不表示该公司一定无债，只表示当前来源没有可核对的上市债券记录。FINRA TRACE 公开页对本环境返回 403，未绕过、也未编造替代数据。"
    )


def snapshot_issuer(ticker, refresh=False, persist=True):
    ticker = canonical_ticker(ticker)
    profile = ISSUER_PROFILES.get(ticker) or default_profile(ticker)
    key = f"issuer:{ticker}"
    previous = cache_get(key)
    if cache_fresh(previous, refresh=refresh):
        return {**previous, "cache_confirmed": True}
    checked = now()
    search_rows = []
    search_errors = []
    seen_queries = []
    for query in profile.get("search") or [ticker]:
        try:
            rows = fetch_search(query)
            search_rows.extend(rows)
            seen_queries.append(query)
        except Exception as exc:
            search_errors.append(f"{query}: {type(exc).__name__}: {str(exc)[:160]}")
    hits, rejected = pick_hits(profile, search_rows)
    for hit in hits:
        hit["ticker"] = ticker
        hit["stock_name"] = profile.get("stock_name")
    bonds = []
    if hits:
        workers = min(6, len(hits))
        if _stop.is_set():
            return previous or {
                "ticker": ticker,
                "bonds": [],
                "issuer_gap": "刷新已停止，未编造债券记录",
                "stale": True,
                "last_checked_at": checked,
                "model_write": False,
            }
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix=f"bonds-{ticker}") as pool:
            futures = {pool.submit(enrich_hit, hit): hit["isin"] for hit in hits}
            for future in as_completed(futures):
                try:
                    bonds.append(future.result())
                except Exception as exc:
                    isin = futures[future]
                    bonds.append({
                        "isin": isin,
                        "name": next((h["name"] for h in hits if h["isin"] == isin), isin),
                        "ticker": ticker,
                        "gaps": [f"详情组装失败：{type(exc).__name__}: {str(exc)[:160]}"],
                        "model_write": False,
                        "retrieved_at": None,
                        "last_checked_at": checked,
                    })
    bonds.sort(key=lambda row: (row.get("maturity") or "9999", row.get("isin") or ""))
    gap = issuer_gap_message(ticker, profile, hits, search_errors)
    payload = {
        "ticker": ticker,
        "stock_name": profile.get("stock_name"),
        "queries": seen_queries,
        "bonds": bonds,
        "rejected_unmatched": rejected[:30],
        "unmatched_count": len(rejected),
        "issuer_gap": gap,
        "source_name": "Deutsche Boerse / Boerse Frankfurt official public API",
        "source_urls": {
            "search": SEARCH_URL,
            "price": PRICE_URL,
            "terms_and_yield": BOND_DATA_URL,
            "bond_pages": BOND_PAGE_BASE,
        },
        "unavailable_sources": [
            {"name": "FINRA TRACE / Fixed Income Security Lookup", "status": "本环境请求返回 403，未绕过挑战或付费墙，因此未使用"}
        ],
        "model_write": False,
        "retrieved_at": checked if bonds or gap else None,
        "last_checked_at": checked,
        "stale": False,
        "error": "; ".join(search_errors) if search_errors and not bonds else None,
    }
    if not bonds and previous and previous.get("bonds"):
        retained = payload.get("error")
        payload = {**previous, "last_checked_at": checked, "stale": True, "error": "本次刷新失败，已保留上次成功结果" + (f"：{retained}" if retained else "")}
    return cache_put(key, payload, persist=persist)


def default_profile(ticker):
    name = ticker
    try:
        from app.services import company_service
        profile = company_service.get_profile(ticker) or {}
        name = profile.get("name") or ticker
    except Exception:
        pass
    return {
        "stock_name": name,
        "legal_names": [name] if name else [],
        "search": [name, ticker] if name else [ticker],
        "isin_prefixes": [],
        "related": [],
    }


def watchlist_entries():
    try:
        from sqlalchemy import select

        from app.database.session import SessionLocal
        from app.models import Company, User, Watchlist
        with SessionLocal() as db:
            user = db.scalar(select(User).where(User.email == "demo@local"))
            if not user:
                return []
            items = (
                db.query(Watchlist, Company)
                .join(Company, Watchlist.company_id == Company.id)
                .filter(Watchlist.user_id == user.id)
                .order_by(Watchlist.sort_order.asc(), Watchlist.created_at.asc())
                .all()
            )
            return [{"ticker": canonical_ticker(company.ticker), "name": company.name} for _, company in items if company and company.ticker]
    except Exception:
        return []


def resolve_universe():
    entries = watchlist_entries()
    if entries:
        return {
            "source": "watchlist",
            "note": "观察宇宙取自当前关注列表（watchlist），不是全部市场债券。",
            "tickers": [row["ticker"] for row in entries],
            "names": {row["ticker"]: row.get("name") for row in entries},
        }
    return {
        "source": "workbook_catalog",
        "note": "关注列表为空，因此观察宇宙使用现有 12 个工作簿公司，并仅展示这些发行人：AAPL、ARM、BRK.B、GLW、GOOG、MRVL、MSFT、MU、NVDA、PDD、TSLA、TSM。未把其他市场债券编入本页。",
        "tickers": list(WORKBOOK_UNIVERSE),
        "names": {ticker: ISSUER_PROFILES[ticker]["stock_name"] for ticker in WORKBOOK_UNIVERSE},
    }


def summarize(issuers):
    bonds = [bond for item in issuers for bond in item.get("bonds") or []]
    with_price = sum(1 for bond in bonds if bond.get("clean_price") is not None or (bond.get("price") or {}).get("available"))
    with_yield = sum(1 for bond in bonds if bond.get("yield_pa_percent") is not None)
    return {
        "issuers": len(issuers),
        "bonds": len(bonds),
        "with_price": with_price,
        "with_official_yield": with_yield,
        "without_price": len(bonds) - with_price,
        "issuers_without_verified_bonds": sum(1 for item in issuers if not item.get("bonds")),
    }


def curve_points(issuer):
    points = []
    for bond in issuer.get("bonds") or []:
        if bond.get("issuer_kind") != "parent":
            continue
        if bond.get("yield_pa_percent") is None or not bond.get("maturity") or not bond.get("currency"):
            continue
        points.append({
            "isin": bond.get("isin"),
            "name": bond.get("name"),
            "maturity": bond.get("maturity"),
            "yield_pa_percent": bond.get("yield_pa_percent"),
            "currency": bond.get("currency"),
            "issuer_name": bond.get("issuer_name"),
        })
    groups = {}
    for point in points:
        groups.setdefault((point["issuer_name"], point["currency"]), []).append(point)
    curves = []
    for (issuer_name, currency), rows in groups.items():
        if len(rows) < 3:
            continue
        rows = sorted(rows, key=lambda row: row["maturity"])
        curves.append({
            "issuer_name": issuer_name,
            "currency": currency,
            "points": rows,
            "note": "仅用同一发行人、同一币种、且确有交易所官方年收益率的债券按到期日排序，未插值、未编造缺失点。",
        })
    return curves


LIMITATIONS = [
    "价格与官方年收益率来自法兰克福交易所公开接口，不是 FINRA TRACE 成交（TRACE 页返回 403，未绕过）。",
    "无可靠公开价格的债券只显示已核条款或明确缺口，不填写虚构行情。",
    "官方 yieldPa 按交易所计算展示，不把票息当作 YTM；来源未标注 YTW/YTC 时不混称。",
    "发行规模、未偿余额、评级、赎回权如来源未给出则留空，不猜测。",
    "融资子公司仅在名称或 ISIN 前缀可识别时列出，并标明未核验担保。",
    "本页数据只供观察，不自动改写假设基础条件中的整体融资成本 Kd，也不保存工作簿。",
]


def store_snapshot(universe, issuers, partial=False, persist=True):
    checked = now()
    return cache_put("snapshot", {
        "universe": universe,
        "issuers": issuers,
        "summary": summarize(issuers),
        "curves": [curve for item in issuers for curve in curve_points(item)],
        "limitations": LIMITATIONS,
        "refresh": dict(_refresh_state),
        "cache_ttl_seconds": TTL,
        "retrieved_at": checked,
        "last_checked_at": checked,
        "partial": partial,
        "model_write": False,
    }, persist=persist)


def build_snapshot(refresh=False):
    universe = resolve_universe()
    issuers = []
    store_snapshot(universe, issuers, partial=True, persist=False)
    for ticker in universe["tickers"]:
        try:
            issuers.append(snapshot_issuer(ticker, refresh=refresh, persist=False))
        except Exception as exc:
            previous = cache_get(f"issuer:{canonical_ticker(ticker)}")
            if previous:
                issuers.append({**previous, "stale": True, "last_checked_at": now(), "error": f"刷新失败，已保留上次成功结果：{type(exc).__name__}: {str(exc)[:160]}"})
            else:
                issuers.append({
                    "ticker": canonical_ticker(ticker),
                    "stock_name": universe.get("names", {}).get(ticker),
                    "bonds": [],
                    "issuer_gap": f"公开源读取失败，未编造债券记录：{type(exc).__name__}: {str(exc)[:160]}",
                    "stale": True,
                    "last_checked_at": now(),
                    "model_write": False,
                })
        store_snapshot(universe, issuers, partial=True, persist=False)
    # Only replace the on-disk cache after every issuer has been assembled.
    # A stopped or incomplete refresh keeps the previous complete file.
    if _stop.is_set():
        return store_snapshot(universe, issuers, partial=True, persist=False)
    return store_snapshot(universe, issuers, partial=False, persist=True)


def current_snapshot(refresh=False, ticker=None):
    """Return the cached snapshot without starting a refresh or writing the cache file.

    The refresh argument is accepted for compatibility with GET ?refresh=true but
    is ignored. Refreshes start only from request_refresh() (backend startup or
    an explicit POST /api/bonds/refresh).
    """
    load_cache()
    snapshot = cache_get("snapshot") or {
        "universe": resolve_universe(),
        "issuers": [],
        "summary": summarize([]),
        "curves": [],
        "limitations": LIMITATIONS,
        "refresh": dict(_refresh_state),
        "partial": True,
        "model_write": False,
        "note": "正在后台从公开交易所拉取债券，尚未形成完整快照；不展示虚构记录。",
    }
    snapshot = {**snapshot, "refresh": dict(_refresh_state)}
    if ticker:
        wanted = canonical_ticker(ticker)
        issuers = [item for item in snapshot.get("issuers") or [] if item.get("ticker") == wanted]
        snapshot = {**snapshot, "issuers": issuers, "filtered_ticker": wanted, "summary": summarize(issuers), "curves": [curve for item in issuers for curve in curve_points(item)]}
    return snapshot


def stop():
    _stop.set()


def request_refresh(reason="manual"):
    global _warming
    _stop.clear()
    load_cache()
    with _lock:
        if _warming:
            return {"status": "already_running", "reason": reason, "model_write": False, "cache_ttl_seconds": TTL, **{k: _refresh_state.get(k) for k in ("started_at", "finished_at")}}
        _warming = True
        _refresh_state.update({"status": "running", "started_at": now(), "finished_at": None, "error": None, "reason": reason})

    def run():
        global _warming
        try:
            if _stop.is_set():
                return
            build_snapshot(refresh=True)
            with _lock:
                _refresh_state.update({"status": "idle", "finished_at": now(), "error": None})
        except Exception as exc:
            with _lock:
                _refresh_state.update({"status": "error", "finished_at": now(), "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        finally:
            with _lock:
                _warming = False

    threading.Thread(target=run, name="corporate-bonds-refresh", daemon=True).start()
    return {"status": "started", "reason": reason, "model_write": False, "cache_ttl_seconds": TTL, "started_at": _refresh_state.get("started_at")}
