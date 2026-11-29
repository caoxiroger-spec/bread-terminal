"""App-owned price monitoring of the saved workbook cases, never UI drafts."""
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from fastapi.encoders import jsonable_encoder
from sqlalchemy import insert, select, update

from app.models.workbook import workbook_price_events as events
from app.models.workbook import workbook_price_states as states
from app.services import company_service
from app.services import fx as fx_service
from app.services import workbook_workspace as workspace
from app.services.market_quote import quote_error as validate_quote

_stop = threading.Event()
_thread = None
_research_thread = None
_alert_thread = None
_snapshots = {}
_lock = threading.Lock()
_filing_checks = {}
_CORE_FIELDS = (
    "ticker", "revision", "currency", "price", "quote_currency",
    "valuation_price", "base", "bear", "bull", "below_base",
    "last_valid_below", "source", "fx_rate", "error", "wacc",
    "pe_ratio", "market_time",
)


def _core_fields(payload):
    payload = payload or {}
    return {name: payload.get(name) for name in _CORE_FIELDS}


def quote(ticker, currency=None):
    ticker = workspace.canonical(ticker)
    data = company_service.get_market(ticker)
    price = data.get("price")
    quote_error = validate_quote(data)
    valid = quote_error is None
    source_ccy = data.get("currency")
    target_ccy = currency or source_ccy
    converted = None
    fx = None
    fx_error = None
    if valid and price is not None:
        if currency is None or source_ccy == currency:
            converted = price
            fx = 1.0 if source_ccy == currency else None
        else:
            converted_quote = fx_service.convert(price, source_ccy, currency)
            converted = converted_quote["value"]
            fx = converted_quote["rate"]
            fx_error = converted_quote["error"]
    quote_error = quote_error or fx_error
    return {
        **data,
        "valuation_price": converted,
        "valuation_currency": target_ccy,
        "fx_rate": fx,
        "quote_error": quote_error,
    }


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
        elif _core_fields(previous) != _core_fields(snapshot):
            connection.execute(
                update(states).where(states.c.ticker == ticker).values(payload=snapshot)
            )
        else:
            snapshot = previous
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
        if os.environ.get("ASSUMPTION_SUGGESTIONS_ENABLED", "1") != "0":
            try:
                from app.services import assumption_suggestions
                assumption_suggestions.scan_model(model["ticker"])
            except Exception:
                logging.getLogger(__name__).exception("Assumption suggestion scan failed for %s", model["ticker"])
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
    for worker in (_thread, _research_thread, _alert_thread):
        if worker is not None and worker.is_alive():
            worker.join(timeout=5)


def overview():
    with _lock:
        rows = list(_snapshots.values())
    return {"running": bool(_thread and _thread.is_alive()), "rows": rows, "scope": "saved_workbook_models"}


def recent_events():
    workspace._tables()
    with workspace.engine.connect() as connection:
        return [{"id": row.id, **row.payload} for row in connection.execute(select(events).order_by(events.c.id.desc()).limit(100))]

