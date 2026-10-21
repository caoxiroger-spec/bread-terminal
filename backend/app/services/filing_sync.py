"""Explicit annual filing mappings with audited, conflict-aware synchronization."""
import math
import re
from copy import deepcopy
from datetime import datetime, timezone
from sqlalchemy import Table, Column, String, JSON, select, insert, update
from app.services import workbook_workspace as workspace, filing_facts

configs = Table("workbook_filing_sync", workspace.metadata, Column("ticker", String(24), primary_key=True), Column("payload", JSON))
LABELS = {"流动资产合计(实际)": "流动资产合计", "资产总计(实际)": "资产总计", "流动负债合计(实际)": "流动负债合计",
          "负债合计(实际)": "负债合计", "股东权益(实际)": "股东权益合计", "短期投资(流动)": "短期投资",
          "固定资产(净值)": "固定资产净值", "无形资产(不含商誉)": "无形资产净值"}


def configuration(ticker):
    workspace._tables()
    with workspace.engine.connect() as connection:
        return connection.execute(select(configs.c.payload).where(configs.c.ticker == ticker)).scalar() or {"enabled": False, "keys": []}


def set_configuration(ticker, enabled, keys):
    source = workspace.template(ticker)
    if any(key not in source["cells"] or source["cells"][key]["formula"] for key in keys):
        raise ValueError("同步只能映射原模型中的实际输入单元格")
    payload = {"enabled": bool(enabled), "keys": list(dict.fromkeys(keys))}
    workspace._tables()
    with workspace.engine.begin() as connection:
        exists = connection.execute(select(configs.c.ticker).where(configs.c.ticker == ticker)).scalar()
        statement = update(configs).where(configs.c.ticker == ticker).values(payload=payload) if exists else insert(configs).values(ticker=ticker, payload=payload)
        connection.execute(statement)
    return payload


def proposals(source, document, facts):
    rows, gaps = [], []
    original_cells = workspace.template(source["registration"]["template_ticker"])["cells"] if source.get("registration") else source["cells"]
    # Select annual endpoints from revenue durations, never from filing FY labels.
    endpoints = {}
    for fact in facts:
        if fact["metric"] == "营业收入" and fact["period_type"] == "annual":
            endpoints.setdefault(int(fact["end"][:4]), set()).add(fact["end"])
    for cell in source["cells"].values():
        if cell["sheet"] not in {"利润表", "资产负债表", "现金流量表"} or cell["formula"] or not cell["editable"]:
            continue
        header = next((item["raw"] for item in source["cells"].values() if item["sheet"] == cell["sheet"] and item["row"] == 3 and item["column"] == cell["column"]), "")
        match = re.fullmatch(r"FY(\d{2}|\d{4})", str(header), re.I)
        if not match:
            continue
        year = int(match[1]); year = year + 2000 if year < 100 else year
        title = source["cells"].get(f"{cell['sheet']}!A1", {}).get("raw", "")
        unit = "USD" if "亿美元" in title else "CNY" if "亿元" in title else None
        if cell["label"] == "基本EPS" and unit:
            unit += "/shares"
        label = LABELS.get(cell["label"], cell["label"])
        candidates = [fact for fact in facts if fact["metric"] == label and fact["unit"] == unit
                      and int(fact["end"][:4]) == year and fact["period_type"] in {"annual", "instant"}]
        if len(endpoints.get(year, [])) != 1:
            gaps.append({"cell": cell["key"], "reason": "财政年度终止日期不唯一或缺少年度收入事实"}); continue
        candidates = [fact for fact in candidates if fact["end"] in endpoints[year]]
        if not candidates:
            continue
        fact = max(candidates, key=lambda item: item.get("filed") or "")
        proposed = fact["value"] / (1 if unit.endswith("/shares") else 1e8)
        sign = 1
        if label == "资本支出":
            original = original_cells[cell["key"]]["raw"]
            if isinstance(original, (int, float)) and original < 0:
                sign = -1
                proposed *= sign
        if not math.isfinite(proposed):
            continue
        edits = [document["cases"][name].get(cell["key"], {}) for name in workspace.CASES]
        manual = any(edit.get("value") is not None and edit.get("source") != "sec_filing" for edit in edits)
        current = edits[1].get("value", cell["raw"])
        rows.append({"key": cell["key"], "label": cell["label"], "period": str(header), "current": current, "proposed": proposed,
                     "changed": not isinstance(current, (int, float)) or not math.isclose(current, proposed, rel_tol=1e-9, abs_tol=1e-9),
                     "manual_conflict": manual, "fact": fact, "sign_conversion": sign})
    return rows, gaps


def preview(ticker, refresh=False):
    document = workspace.get_document(ticker)
    facts = filing_facts.get_facts(ticker, refresh)
    rows, gaps = proposals(workspace.template(ticker), document, facts["rows"])
    return {"ticker": ticker, "revision": document["revision"], "data_available": facts["data_available"], "error": facts.get("error"),
            "rows": rows, "gaps": gaps, "facts": facts["rows"], "config": configuration(ticker), "retrieved_at": facts.get("retrieved_at")}


def synchronize(ticker, revision, keys):
    document = workspace.get_document(ticker)
    if document["revision"] != revision:
        raise workspace.Conflict("模型修订已变化，请重新核对财报映射")
    review = preview(ticker)
    eligible = {row["key"]: row for row in review["rows"] if not row["manual_conflict"]}
    if any(key not in eligible for key in keys):
        raise ValueError("存在未匹配事实或手工修改冲突；未覆盖任何输入")
    cases = deepcopy(document["cases"])
    changed = []
    for key in dict.fromkeys(keys):
        row = eligible[key]
        if not row["changed"]:
            continue
        fact = row["fact"]
        for case in workspace.CASES:
            cases[case][key] = {"value": row["proposed"], "source": "sec_filing", "accession": fact["accession"],
                                "reason": f"SEC {fact['form']} · {fact['start'] or ''} / {fact['end']} · {fact['tag']} · 原披露 {fact['unit']}，符号系数 {row['sign_conversion']} · {fact['url']}"}
        changed.append(key)
    if not changed:
        return {"revision": revision, "updated": [], "document": document}
    saved = workspace.save_document(ticker, revision, cases, f"SEC 财报同步：{len(changed)} 个实际数据单元格")
    return {"revision": saved["revision"], "updated": changed, "document": saved}


def auto_sync(ticker):
    config = configuration(ticker)
    if not config["enabled"] or not config["keys"]:
        return
    review = preview(ticker)
    allowed = [row["key"] for row in review["rows"] if row["key"] in config["keys"] and not row["manual_conflict"]]
    if allowed:
        synchronize(ticker, review["revision"], allowed)
