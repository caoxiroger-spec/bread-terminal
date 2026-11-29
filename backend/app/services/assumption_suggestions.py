"""Assumption-suggestion framework: locate cells, persist cards, never auto-write the workbook."""
from __future__ import annotations

import re
import threading
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, Integer, JSON, String, Table, select, insert, update

from app.services import workbook_workspace as workspace
from app.services import guidance_extract, macro_rates

LABELS = {
    "rf": r"^无风险利率",
    "kd": r"^税前债务成本",
    "debt_weight": r"^债务权重",
    "growth_fy1": r"^FY\+1\s*收入增长率",
    "gross_margin": r"^毛利率",
    "tax_rate": r"^有效税率",
    "wacc": r"^WACC",
}
WRITABLE = {"rf", "kd", "growth_fy1", "gross_margin", "tax_rate"}
DISPLAY_ONLY = {"wacc", "debt_weight"}
MACRO_TTL = 3600
GUIDANCE_TTL = 6 * 3600

suggestions = Table(
    "assumption_suggestions",
    workspace.metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("suggestion_id", String(64), nullable=False, unique=True),
    Column("ticker", String(24), nullable=False),
    Column("producer", String(64), nullable=False),
    Column("cell_key", String(80)),
    Column("event_key", String(240), nullable=False),
    Column("status", String(24), nullable=False),
    Column("payload", JSON, nullable=False),
    Column("updated_at", String(40), nullable=False),
)
runs = Table(
    "assumption_suggestion_runs",
    workspace.metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ticker", String(24), nullable=False),
    Column("started_at", String(40), nullable=False),
    Column("finished_at", String(40)),
    Column("payload", JSON),
)

_busy = set()
_busy_lock = threading.Lock()


def _now():
    return datetime.now(timezone.utc).isoformat()


def locate(source, key: str, writable: bool | None = None) -> dict:
    """Find a unique numeric B-column cell on the assumptions sheet by its A-column label."""
    pattern = LABELS.get(key)
    if not pattern:
        return {"ok": False, "gap": f"数据不可用：未知假设标签 {key}"}
    sheet = workspace.role(source, "assumptions")
    matches = []
    for cell in source["cells"].values():
        if cell["sheet"] != sheet or cell["column"] != 2:
            continue
        if re.search(pattern, str(cell.get("label") or ""), re.I):
            matches.append(cell)
    if not matches:
        return {"ok": False, "gap": f"数据不可用：未找到标签 {key}"}
    if len(matches) > 1:
        return {"ok": False, "gap": f"数据不可用：标签 {key} 命中多处", "matches": [cell["key"] for cell in matches]}
    cell = matches[0]
    must_write = WRITABLE.__contains__(key) if writable is None else writable
    if cell.get("formula"):
        return {"ok": False, "gap": f"数据不可用：{cell['key']} 为公式单元格，不写入", "cell": cell}
    if key in DISPLAY_ONLY and must_write:
        return {"ok": False, "gap": f"数据不可用：{key} 仅供展示，不写入", "cell": cell}
    raw = cell.get("raw")
    if not isinstance(raw, (int, float)) or isinstance(raw, bool):
        return {"ok": False, "gap": f"数据不可用：{cell['key']} 不是数字", "cell": cell}
    return {"ok": True, "cell": cell, "value": float(raw), "format": cell.get("format") or ""}


def locate_income(source, unit_scale: float | None = None) -> dict:
    """Base year = last non-formula numeric revenue column; FY+1 = first formula column."""
    sheet = workspace.role(source, "income")
    header_rows = [cell for cell in source["cells"].values()
                   if cell["sheet"] == sheet and cell["column"] == 1 and re.search(r"^财年", str(cell.get("label") or cell.get("raw") or ""))]
    # Header row is the row whose A-column (or the cell itself) is 财年
    year_row = None
    for cell in source["cells"].values():
        if cell["sheet"] != sheet or cell["column"] != 1:
            continue
        text = str(cell.get("raw") or cell.get("label") or "")
        if re.search(r"^财年$", text.strip()):
            year_row = cell["row"]
            break
    revenue_row = None
    for cell in source["cells"].values():
        if cell["sheet"] != sheet or cell["column"] != 1:
            continue
        text = str(cell.get("raw") or cell.get("label") or "")
        if re.search(r"^营业收入$", text.strip()):
            revenue_row = cell["row"]
            break
    if year_row is None or revenue_row is None:
        return {"ok": False, "gap": "数据不可用：利润表未找到「财年」或「营业收入」行"}
    years, revenues = [], []
    for cell in source["cells"].values():
        if cell["sheet"] != sheet:
            continue
        if cell["row"] == year_row and cell["column"] >= 2:
            years.append(cell)
        if cell["row"] == revenue_row and cell["column"] >= 2:
            revenues.append(cell)
    years.sort(key=lambda item: item["column"])
    revenues.sort(key=lambda item: item["column"])
    by_col = {cell["column"]: cell for cell in revenues}
    base = None
    fy1 = None
    for header in years:
        revenue = by_col.get(header["column"])
        if not revenue:
            continue
        raw = revenue.get("raw")
        if not revenue.get("formula") and isinstance(raw, (int, float)) and not isinstance(raw, bool):
            base = {"header": header, "cell": revenue, "value": float(raw)}
        elif revenue.get("formula") and fy1 is None:
            fy1 = {"header": header, "cell": revenue}
    if base is None:
        return {"ok": False, "gap": "数据不可用：利润表没有可作为基准年的非公式收入数字"}
    scale = unit_scale or 1
    return {
        "ok": True,
        "base": base,
        "fy1": fy1,
        "base_revenue_raw_units": base["value"] * scale,
        "unit_scale": scale,
        "base_label": str(base["header"].get("raw") or base["header"].get("label") or ""),
        "fy1_label": str((fy1 or {}).get("header", {}).get("raw") or (fy1 or {}).get("header", {}).get("label") or ""),
    }


def catalog_info(ticker: str) -> dict:
    try:
        for row in workspace.list_models():
            if row.get("ticker") == ticker:
                return row
    except Exception:
        pass
    return {"ticker": ticker, "currency": "USD", "unit_scale": 1e8}


def applied_ids(document: dict) -> set[str]:
    found = set()
    for edits in (document.get("cases") or {}).values():
        if not isinstance(edits, dict):
            continue
        for edit in edits.values():
            if isinstance(edit, dict) and edit.get("suggestion_id"):
                found.add(str(edit["suggestion_id"]))
    return found


def _row_status(row, applied: set[str], conflicts: set[str]) -> str:
    payload = row["payload"] or {}
    sid = row["suggestion_id"]
    status = row["status"]
    if sid in applied:
        return "applied"
    if status == "applied":
        return "applied"
    if payload.get("cell_key") in conflicts or row.get("cell_key") in conflicts:
        return "expired"
    return status


def list_suggestions(ticker: str) -> dict:
    ticker = workspace.canonical(ticker)
    workspace._tables()
    document = workspace.get_document(ticker)
    applied = applied_ids(document)
    conflicts = set(document.get("source_conflicts") or [])
    with workspace.engine.connect() as connection:
        rows = list(connection.execute(select(suggestions).where(suggestions.c.ticker == ticker).order_by(suggestions.c.id.desc())).mappings())
        latest_run = connection.execute(
            select(runs).where(runs.c.ticker == ticker).order_by(runs.c.id.desc())
        ).mappings().first()
    items = []
    for row in rows:
        status = _row_status(row, applied, conflicts)
        item = {**(row["payload"] or {}), "id": row["id"], "suggestion_id": row["suggestion_id"],
                "status": status, "producer": row["producer"], "cell_key": row["cell_key"],
                "event_key": row["event_key"], "updated_at": row["updated_at"]}
        items.append(item)
    return {
        "ticker": ticker,
        "revision": document["revision"],
        "items": items,
        "run": dict(latest_run) if latest_run else None,
    }


def dismiss(ticker: str, suggestion_id: str, note: str = "") -> dict:
    ticker = workspace.canonical(ticker)
    if note and len(note) > 500:
        raise ValueError("说明不能超过 500 字")
    workspace._tables()
    with workspace.engine.begin() as connection:
        row = _fetch(connection, ticker, suggestion_id)
        if row["status"] not in {"new", "expired"} and row["suggestion_id"] not in applied_ids(workspace.get_document(ticker)):
            if row["status"] in {"applied", "superseded"}:
                raise ValueError("该建议不可关闭")
        if row["status"] == "applied":
            raise ValueError("该建议不可关闭")
        payload = {**(row["payload"] or {}), "dismiss_note": note}
        connection.execute(
            update(suggestions).where(suggestions.c.id == row["id"]).values(
                status="dismissed", payload=payload, updated_at=_now()
            )
        )
    return list_suggestions(ticker)


def restore(ticker: str, suggestion_id: str) -> dict:
    ticker = workspace.canonical(ticker)
    workspace._tables()
    with workspace.engine.begin() as connection:
        row = _fetch(connection, ticker, suggestion_id)
        if row["status"] != "dismissed":
            raise ValueError("只有已忽略的建议可以恢复")
        connection.execute(
            update(suggestions).where(suggestions.c.id == row["id"]).values(status="new", updated_at=_now())
        )
    return list_suggestions(ticker)


def _fetch(connection, ticker, suggestion_id):
    row = connection.execute(
        select(suggestions).where(suggestions.c.ticker == ticker).where(
            (suggestions.c.suggestion_id == str(suggestion_id)) | (suggestions.c.id == _as_int(suggestion_id))
        )
    ).mappings().first()
    if not row:
        raise FileNotFoundError("未找到该建议")
    return row


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1


def refresh(ticker: str, ai: bool = False, force: bool = True) -> dict:
    ticker = workspace.canonical(ticker)
    with _busy_lock:
        if ticker in _busy:
            raise workspace.Conflict("已有扫描正在进行")
        _busy.add(ticker)
    try:
        return _refresh(ticker, ai=ai, force=force)
    finally:
        with _busy_lock:
            _busy.discard(ticker)


def scan_model(ticker: str) -> dict | None:
    """Background hook. Respects producer TTLs; never writes the workbook."""
    ticker = workspace.canonical(ticker)
    workspace._tables()
    with workspace.engine.connect() as connection:
        latest = connection.execute(
            select(runs).where(runs.c.ticker == ticker).order_by(runs.c.id.desc())
        ).mappings().first()
    if latest and latest.get("finished_at"):
        try:
            finished = datetime.fromisoformat(latest["finished_at"])
            age = (datetime.now(timezone.utc) - finished).total_seconds()
            if age < MACRO_TTL:
                return None
        except ValueError:
            pass
    try:
        return refresh(ticker, ai=False, force=False)
    except workspace.Conflict:
        return None


def _refresh(ticker: str, ai: bool, force: bool) -> dict:
    workspace._tables()
    started = _now()
    with workspace.engine.begin() as connection:
        open_run = connection.execute(
            select(runs).where(runs.c.ticker == ticker, runs.c.finished_at.is_(None))
        ).mappings().first()
        if open_run and not force:
            raise workspace.Conflict("已有扫描正在进行")
        if open_run:
            connection.execute(update(runs).where(runs.c.id == open_run["id"]).values(
                finished_at=started, payload={"error": "superseded by a new refresh"}
            ))
        result = connection.execute(insert(runs).values(ticker=ticker, started_at=started, finished_at=None, payload=None))
        run_id = result.inserted_primary_key[0]

    document = workspace.get_document(ticker)
    source = workspace.template(ticker)
    info = catalog_info(ticker)
    currency = (info.get("currency") or "USD")
    revision = document["revision"]
    conflicts = set(document.get("source_conflicts") or [])
    produced = []
    errors = []

    try:
        produced.extend(_produce_macro(source, currency, revision, document, force))
    except Exception as exc:
        errors.append(f"宏观扫描失败: {type(exc).__name__}")
    try:
        produced.extend(_produce_guidance(ticker, source, info, revision, document, ai, force))
    except Exception as exc:
        errors.append(f"指引扫描失败: {type(exc).__name__}")

    persisted = _persist(ticker, produced, document, conflicts)
    finished = _now()
    with workspace.engine.begin() as connection:
        connection.execute(update(runs).where(runs.c.id == run_id).values(
            finished_at=finished, payload={"count": len(persisted), "errors": errors, "ai": ai}
        ))
    result = list_suggestions(ticker)
    result["errors"] = errors
    return result


def _cell_values(source, names):
    values = {}
    for name in names:
        found = locate(source, name, writable=False)
        values[name] = found
    return values


def _produce_macro(source, currency, revision, document, force) -> list[dict]:
    located = _cell_values(source, ["rf", "kd", "debt_weight"])
    rates = macro_rates.get_rates(currency, refresh=force)
    events = macro_rates.get_events(refresh=force)
    payloads = macro_rates.macro_suggestions(
        rf=(located["rf"].get("value") if located["rf"].get("ok") else None),
        kd=(located["kd"].get("value") if located["kd"].get("ok") else None),
        debt_weight=(located["debt_weight"].get("value") if located["debt_weight"].get("ok") else None),
        rf_format=located["rf"].get("format") or "",
        kd_format=located["kd"].get("format") or "",
        currency=currency,
        rates=rates,
        events=events,
        revision=revision,
    )
    out = []
    for payload in payloads:
        name = payload.get("cell_key_name")
        if name:
            found = locate(source, name, writable=True)
            if not found.get("ok"):
                payload = {**payload, "after": None, "gap": found.get("gap"), "cell_key": (found.get("cell") or {}).get("key")}
            else:
                payload = {**payload, "cell_key": found["cell"]["key"], "label": found["cell"].get("label"),
                           "before": found["value"] if payload.get("before") is None else payload["before"]}
        out.append(payload)
    return out


def _produce_guidance(ticker, source, info, revision, document, ai, force) -> list[dict]:
    extracted = guidance_extract.extract_ticker(ticker, documents=getattr(_produce_guidance, "documents", None))
    facts = list(extracted.get("facts") or [])
    if ai:
        from app.services import ai_service
        blocker = None
        if hasattr(ai_service, "_configuration_blocker"):
            try:
                blocker = ai_service._configuration_blocker()
            except Exception:
                blocker = "unavailable"
        if blocker or not getattr(ai_service, "LLM_API_KEY", True):
            extracted["ai"] = {"available": False}
        else:
            extracted["ai"] = {"available": False, "reason": "第一期仅在调用方注入校验后的抽取时启用"}
    income = locate_income(source, info.get("unit_scale") or 1e8)
    out = []
    # Growth
    growth_loc = locate(source, "growth_fy1", writable=True)
    revenue_facts = [fact for fact in facts if fact["metric"] == "revenue"]
    if not revenue_facts:
        out.append(_guidance_gap("growth_fy1", growth_loc, "数据不可用：官方新闻稿没有可用的量化收入指引", revision, extracted))
    elif not income.get("ok"):
        out.append(_guidance_gap("growth_fy1", growth_loc, income.get("gap"), revision, extracted))
    else:
        guided = next((fact for fact in revenue_facts if fact.get("period") == "next_quarter"), revenue_facts[0])
        reported = []
        try:
            from app.services import filing_facts
            bundle = filing_facts.get_facts(ticker)
            fy_end = None
            # Use the latest annual end as a calendar anchor when present.
            annual = [row for row in bundle.get("rows") or [] if row.get("period_type") == "annual" and row.get("metric") == "营业收入"]
            if annual:
                fy_end = max(row["end"] for row in annual if row.get("end"))
            if fy_end:
                reported = guidance_extract.quarterly_reported_revenues(bundle.get("rows") or [], fy_end)
        except Exception:
            reported = []
        result = guidance_extract.revenue_runrate_growth(
            base_revenue=income["base_revenue_raw_units"],
            reported_quarters=reported,
            guidance=guided,
        )
        payload = {
            "producer": "guidance.official",
            "rule": "guidance.revenue_runrate.v1",
            "cell_key_name": "growth_fy1",
            "event_key": f"guidance.revenue:{guided.get('filed')}:{guided.get('period_label')}:{guided.get('mid')}",
            "before": growth_loc.get("value") if growth_loc.get("ok") else None,
            "after": None if result.get("gap") or result.get("value") is None else result["value"],
            "formula": None if result.get("gap") else (
                f"FY+1 收入 {result['coverage']['fy_revenue']:.4g} / 基准年 {result['coverage']['base_revenue']:.4g} - 1"
                f"（已报 {result['coverage']['reported']} / 已指引 {result['coverage']['guided']} / 外推 {result['coverage']['extrapolated']}）"
            ),
            "gap": result.get("gap") or (growth_loc.get("gap") if not growth_loc.get("ok") else None),
            "evidence": {"fact": guided, "coverage": result.get("coverage"), "documents": extracted.get("documents")},
            "revision": revision,
        }
        if growth_loc.get("ok"):
            payload["cell_key"] = growth_loc["cell"]["key"]
            payload["label"] = growth_loc["cell"].get("label")
        out.append(payload)

    # Gross margin
    margin_loc = locate(source, "gross_margin", writable=True)
    margin_facts = [fact for fact in facts if fact["metric"] == "gross_margin"]
    if not margin_facts:
        out.append(_guidance_gap("gross_margin", margin_loc, "数据不可用：官方新闻稿没有可用的毛利率指引", revision, extracted))
    else:
        fact = _preferred_period(margin_facts)
        model = margin_loc.get("value") if margin_loc.get("ok") else None
        # Guidance mid is already a decimal rate
        target = guidance_extract.gross_margin_target(model, fact)
        payload = {
            "producer": "guidance.official",
            "rule": "guidance.gross_margin.v1",
            "cell_key_name": "gross_margin",
            "event_key": f"guidance.gross_margin:{fact.get('filed')}:{fact.get('low')}:{fact.get('high')}",
            "before": model,
            "after": target.get("value"),
            "formula": None if target.get("value") is None else f"将模型毛利率调入指引区间 [{fact.get('low')}, {fact.get('high')}]",
            "gap": target.get("gap") or (margin_loc.get("gap") if not margin_loc.get("ok") else None),
            "inside_range": target.get("inside_range"),
            "evidence": {"fact": fact, "documents": extracted.get("documents")},
            "revision": revision,
        }
        if margin_loc.get("ok"):
            payload["cell_key"] = margin_loc["cell"]["key"]
            payload["label"] = margin_loc["cell"].get("label")
        out.append(payload)

    # Tax
    tax_loc = locate(source, "tax_rate", writable=True)
    tax_facts = [fact for fact in facts if fact["metric"] == "tax_rate"]
    fy_tax = next((fact for fact in tax_facts if fact.get("period") == "fiscal_year"), None)
    if not fy_tax:
        out.append(_guidance_gap("tax_rate", tax_loc, "数据不可用：没有与 FY+1 匹配的全年税率指引", revision, extracted))
    else:
        model = tax_loc.get("value") if tax_loc.get("ok") else None
        target = guidance_extract.tax_rate_target(model, fy_tax, fy_tax.get("period"))
        payload = {
            "producer": "guidance.official",
            "rule": "guidance.tax_rate.v1",
            "cell_key_name": "tax_rate",
            "event_key": f"guidance.tax_rate:{fy_tax.get('filed')}:{fy_tax.get('low')}:{fy_tax.get('high')}",
            "before": model,
            "after": target.get("value"),
            "formula": None if target.get("value") is None else f"税率夹到全年指引区间 [{fy_tax.get('low')}, {fy_tax.get('high')}]",
            "gap": target.get("gap") or (tax_loc.get("gap") if not tax_loc.get("ok") else None),
            "inside_range": target.get("inside_range"),
            "evidence": {"fact": fy_tax, "documents": extracted.get("documents")},
            "revision": revision,
        }
        if tax_loc.get("ok"):
            payload["cell_key"] = tax_loc["cell"]["key"]
            payload["label"] = tax_loc["cell"].get("label")
        out.append(payload)

    # Opex / capex only when a matching writable label exists (none in the v1 table besides known keys)
    return out


def _preferred_period(facts: list[dict]) -> dict:
    return next((fact for fact in facts if fact.get("period") == "fiscal_year"), facts[0])


def _guidance_gap(name, located, reason, revision, extracted):
    payload = {
        "producer": "guidance.official",
        "rule": "guidance.official.gap.v1",
        "cell_key_name": name,
        "event_key": f"guidance.gap:{name}:{reason}",
        "before": located.get("value") if located.get("ok") else None,
        "after": None,
        "formula": None,
        "gap": reason,
        "evidence": {"documents": extracted.get("documents")},
        "revision": revision,
    }
    if located.get("ok"):
        payload["cell_key"] = located["cell"]["key"]
        payload["label"] = located["cell"].get("label")
    return payload


def _persist(ticker, produced, document, conflicts) -> list[dict]:
    workspace._tables()
    applied = applied_ids(document)
    now = _now()
    saved = []
    with workspace.engine.begin() as connection:
        existing = list(connection.execute(select(suggestions).where(suggestions.c.ticker == ticker)).mappings())
        by_event = {row["event_key"]: row for row in existing}
        active = [row for row in existing if row["status"] == "new"]
        for payload in produced:
            event_key = payload["event_key"]
            cell_key = payload.get("cell_key")
            if cell_key in conflicts:
                payload = {**payload, "gap": payload.get("gap") or "原工作簿已变更", "after": None}
            status = "expired" if (cell_key in conflicts or (payload.get("after") is None and payload.get("notice") is None and payload.get("inside_range"))) else "new"
            if payload.get("inside_range") and payload.get("after") is None:
                status = "expired"
            if payload.get("notice") and payload.get("after") is None and not payload.get("gap"):
                status = "new"
            found = by_event.get(event_key)
            if found:
                # Idempotent in-place update; keep dismissed unless the event payload is only a touch.
                next_status = found["status"] if found["status"] in {"dismissed", "applied"} else status
                if found["suggestion_id"] in applied:
                    next_status = "applied"
                connection.execute(update(suggestions).where(suggestions.c.id == found["id"]).values(
                    payload={**payload, "cell_key": cell_key},
                    status=next_status,
                    cell_key=cell_key,
                    updated_at=now,
                ))
                saved.append(found["suggestion_id"])
                continue
            # Supersede older open cards for the same producer+cell
            if cell_key:
                for row in active:
                    if row["producer"] == payload["producer"] and row["cell_key"] == cell_key and row["event_key"] != event_key:
                        if row["suggestion_id"] in applied:
                            continue
                        sid = str(uuid.uuid4())
                        # suggestion_id of the new row not yet known; fill after insert
                        connection.execute(update(suggestions).where(suggestions.c.id == row["id"]).values(
                            status="superseded",
                            payload={**(row["payload"] or {}), "superseded_pending": event_key},
                            updated_at=now,
                        ))
            sid = str(uuid.uuid4())
            payload = {**payload, "suggestion_id": sid, "cell_key": cell_key}
            result = connection.execute(insert(suggestions).values(
                suggestion_id=sid, ticker=ticker, producer=payload["producer"], cell_key=cell_key,
                event_key=event_key, status=status, payload=payload, updated_at=now,
            ))
            if cell_key:
                # Attach superseded_by now that we have the new id/sid
                superseded = list(connection.execute(select(suggestions).where(
                    suggestions.c.ticker == ticker,
                    suggestions.c.producer == payload["producer"],
                    suggestions.c.cell_key == cell_key,
                    suggestions.c.status == "superseded",
                )).mappings())
                for row in superseded:
                    if (row["payload"] or {}).get("superseded_pending") == event_key or (row["payload"] or {}).get("superseded_by") is None:
                        connection.execute(update(suggestions).where(suggestions.c.id == row["id"]).values(
                            payload={**(row["payload"] or {}), "superseded_by": sid, "superseded_pending": None},
                            updated_at=now,
                        ))
            saved.append(sid)
    return saved
