"""App-owned price monitoring of the saved workbook cases, never UI drafts."""
import os
import threading
import time
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from sqlalchemy import Table, Column, String, Integer, JSON, select, insert, update
from fastapi.encoders import jsonable_encoder
from app.services import workbook_workspace as workspace, company_service, excel_model_service
from app.providers.tencent import TencentMarketProvider

events = Table("workbook_price_events", workspace.metadata, Column("id", Integer, primary_key=True, autoincrement=True),
               Column("ticker", String(24)), Column("payload", JSON))
states = Table("workbook_price_states", workspace.metadata, Column("ticker", String(24), primary_key=True), Column("payload", JSON))
_stop = threading.Event()
_thread = None
_research_thread = None
_alert_thread = None
_snapshots = {}
_lock = threading.Lock()
_filing_checks = {}


def quote(ticker, currency=None):
    ticker = workspace.canonical(ticker)
    data = company_service.get_market(ticker)
    price = data.get("price")
    valid = data.get("data_available") and not data.get("is_demo") and isinstance(price, (int, float)) and price > 0
    quote_error = None
    try:
        timestamp = data.get("market_time")
        timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00")) if isinstance(timestamp, str) else timestamp
        if not isinstance(timestamp, datetime) or timestamp.tzinfo is None:
            raise ValueError("行情时间缺失")
        age = (datetime.now(timezone.utc) - timestamp).total_seconds()
        if age > 5 * 86400 or age < -300:
            raise ValueError("行情时间过旧或异常")
    except (ValueError, TypeError):
        valid = False
        quote_error = "行情时间不可核验或已过期，暂停价格预警"
    converted = price if valid and (currency is None or data.get("currency") == currency) else None
    fx = None
    if valid and currency == "CNY" and data.get("currency") == "USD":
        from app.services import cache
        fx = cache.get_or_set("workbook:USDCNY", 300, TencentMarketProvider().get_usdcny)
        if fx:
            converted = price * fx
    return {**data, "valuation_price": converted, "valuation_currency": currency or data.get("currency"), "fx_rate": fx, "quote_error": quote_error}


def process_model(model):
    workspace._tables()
    ticker = model["ticker"]
    document = workspace.get_document(ticker)
    result = workspace.calculate(ticker, document["cases"])
    market = quote(ticker, model["currency"])
    base = result["cases"]["base"]
    price = market["valuation_price"]
    intrinsic = base["metrics"]["intrinsic"] if base["valid"] and not document["source_conflicts"] else None
    below = price is not None and intrinsic is not None and price < intrinsic
    now = datetime.now(timezone.utc).isoformat()
    snapshot = {"ticker": ticker, "revision": document["revision"], "currency": model["currency"],
                "price": market.get("price"), "quote_currency": market.get("currency"), "valuation_price": price,
                "base": intrinsic, "bear": result["cases"]["bear"]["metrics"]["intrinsic"],
                "bull": result["cases"]["bull"]["metrics"]["intrinsic"], "below_base": below,
                "market_time": market.get("market_time"), "updated_at": now, "source": market.get("source"),
                "fx_rate": market.get("fx_rate"), "error": "原模型计算无效或存在来源冲突" if intrinsic is None else market.get("quote_error") or "行情或换汇价格不可用，暂停价格判断" if price is None else None}
    snapshot["wacc"] = base["metrics"].get("wacc")
    snapshot["pe_ratio"] = market.get("pe_ratio")
    snapshot = jsonable_encoder(snapshot)
    with workspace.engine.begin() as connection:
        previous = connection.execute(select(states.c.payload).where(states.c.ticker == ticker)).scalar()
        last_below = previous.get("last_valid_below", previous.get("below_base")) if previous else False
        snapshot["last_valid_below"] = below if price is not None and intrinsic is not None else last_below
        if below and (not last_below or not previous or previous.get("revision") != document["revision"]):
            connection.execute(insert(events).values(ticker=ticker, payload=snapshot))
        if previous is None:
            connection.execute(insert(states).values(ticker=ticker, payload=snapshot))
        else:
            connection.execute(update(states).where(states.c.ticker == ticker).values(payload=snapshot))
    with _lock:
        _snapshots[ticker] = snapshot
    return snapshot


def _safe_process(model):
    try:
        if time.monotonic() - _filing_checks.get(model["ticker"], -3600) >= 900:
            _filing_checks[model["ticker"]] = time.monotonic()
            try:
                from app.services.filing_sync import auto_sync
                auto_sync(model["ticker"])
            except Exception:
                logging.getLogger(__name__).exception("Filing synchronization failed for %s", model["ticker"])
        return process_model(model)
    except Exception as exc:
        with _lock:
            _snapshots[model["ticker"]] = {"ticker": model["ticker"], "error": str(exc)}


def _loop():
    workspace._tables()
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="model-monitor") as executor:
        while not _stop.is_set():
            try:
                models = workspace.list_models()
                list(executor.map(_safe_process, models))
            except Exception:
                logging.getLogger(__name__).exception("Workbook monitoring cycle failed")
            _stop.wait(15)


def _research_loop():
    from app.services import workbook_news_monitor
    def scan(model):
        try:
            workbook_news_monitor.scan(model["ticker"])
        except Exception:
            logging.getLogger(__name__).exception("News monitoring failed for %s", model["ticker"])
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="news-monitor") as executor:
        while not _stop.is_set():
            try:
                list(executor.map(scan, workspace.list_models()))
            except Exception:
                logging.getLogger(__name__).exception("News monitoring cycle failed")
            _stop.wait(300)


def _alert_loop():
    """价格预警后台检查:终端运行期间每 ALERT_MONITOR_INTERVAL 秒一轮;关闭终端后不再检查。"""
    from app.services import alert_service
    interval = max(15, int(os.environ.get("ALERT_MONITOR_INTERVAL", "60")))
    while not _stop.is_set():
        alert_service.run_cycle()
        _stop.wait(interval)


def start():
    global _thread, _research_thread, _alert_thread
    if os.environ.get("WORKBOOK_MONITOR_ENABLED", "1") == "0" or os.environ.get("PYTEST_CURRENT_TEST"):
        return
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="workbook-monitor", daemon=True)
    _thread.start()
    _research_thread = threading.Thread(target=_research_loop, name="workbook-news-monitor", daemon=True)
    _research_thread.start()
    if os.environ.get("ALERT_MONITOR_ENABLED", "1") != "0":
        _alert_thread = threading.Thread(target=_alert_loop, name="alert-monitor", daemon=True)
        _alert_thread.start()


def stop():
    _stop.set()


def overview():
    with _lock:
        rows = list(_snapshots.values())
    return {"running": bool(_thread and _thread.is_alive()), "rows": rows, "scope": "saved_workbook_models"}


def recent_events():
    workspace._tables()
    with workspace.engine.connect() as connection:
        return [{"id": row.id, **row.payload} for row in connection.execute(select(events).order_by(events.c.id.desc()).limit(100))]
