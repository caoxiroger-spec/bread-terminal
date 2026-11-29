"""Central-bank-led discount assumptions. Scanning writes suggestions only, never models."""
from __future__ import annotations

import re
from copy import deepcopy
from datetime import date, datetime, timezone

from app.services import assumption_suggestions as suggestions
from app.services import macro_rates
from app.services import workbook_workspace as workspace

PATTERN = re.compile(r"无风险|股权风险|ERP|Beta|β|WACC|股权成本|债务成本|债务权重|股权权重|所得税率|有效税率|有息负债市值|股权市值|永续|终值增长|资本结构|折现率|贴现率", re.I)


def discount_cells(source):
    """Actual B-column inputs/formulas, plus WACC/terminal sections; never invented rows."""
    sheet = workspace.role(source, "assumptions")
    cells = list(source["cells"].values())
    selected = {}
    section = False
    for cell in sorted((c for c in cells if c["sheet"] == sheet and c["column"] == 1), key=lambda c: c["row"]):
        label = str(cell.get("raw") or cell.get("label") or "")
        if re.match(r"^[一二三四五六七八九十]+[、.]", label):
            section = bool(re.search(r"WACC|终值|折现|贴现|资本成本", label, re.I))
        for candidate in cells:
            if candidate["sheet"] == sheet and candidate["row"] == cell["row"] and candidate["column"] == 2:
                if (section or PATTERN.search(label)) and (candidate.get("formula") or isinstance(candidate.get("raw"), (int, float))):
                    selected[candidate["key"]] = candidate
    return sorted(selected.values(), key=lambda c: c["row"])



FIELD_PATTERNS = [
    ("tax_rate", r"^有效税率|^所得税率", re.compile(r"有效税率|所得税率|税率|税负|所得税|税收|(?<![a-z])tax(?![a-z])", re.I)),
    ("rf", r"^无风险利率", re.compile(r"无风险|国债|DGS10|联邦基金|(?<!税)利率", re.I)),
    ("erp", r"^股权风险溢价", re.compile(r"股权风险|风险溢价|ERP|Damodaran", re.I)),
    ("beta", r"^Beta", re.compile(r"Beta|β|波动率|周度回归", re.I)),
    ("ke", r"^股权成本", re.compile(r"股权成本|(?<![A-Za-z])Ke(?![A-Za-z])", re.I)),
    ("kd", r"^税前债务成本", re.compile(r"债务成本|信用利差|(?<![A-Za-z])Kd(?![A-Za-z])", re.I)),
    ("debt_weight", r"^债务权重|^有息负债|^股权市值", re.compile(r"债务权重|资本结构|有息负债|股权市值", re.I)),
    ("wacc", r"^WACC", re.compile(r"WACC|加权平均资本成本", re.I)),
    ("g", r"^永续增长率", re.compile(r"永续|终值|名义GDP|(?<![A-Za-z0-9])g(?![A-Za-z0-9])", re.I)),
    ("growth", r"收入增长|营收增长", re.compile(r"营收|收入增长|增长率|一致预期|CAGR|增速|FY\+1", re.I)),
    ("gross_margin", r"^毛利率", re.compile(r"毛利率|gross\s*margin", re.I)),
    ("opex", r"费用率", re.compile(r"费用率|销管|研发费用", re.I)),
    ("capex", r"资本支出", re.compile(r"资本支出|CapEx|D&A", re.I)),
]
CLAUSE_SPLIT = re.compile(r"[。；;！？\n]+|[，,]")
SOURCE_PREFIX = re.compile(r"^(管理层指引|一致预期|最新季度|依据)")


def field_key(label: str) -> str | None:
    for key, pattern, _ in FIELD_PATTERNS:
        if re.search(pattern, label or "", re.I):
            return key
    return None


def _clauses(text: str) -> list[str]:
    return [part.strip(" ：:") for part in CLAUSE_SPLIT.split(text or "") if part.strip(" ：:")]


def _matches(key: str, text: str) -> bool:
    for name, _, pattern in FIELD_PATTERNS:
        if name == key and pattern.search(text or ""):
            return True
    return False


def field_basis(label: str, reason: str = "", evidence: str = "", formula: str | None = None) -> dict:
    """Keep only excerpts that belong to this assumption; never pad with other fields' guidance."""
    key = field_key(label)
    reason = str(reason or "").strip()
    evidence = str(evidence or "").strip()
    kept, other, generic = [], [], []
    for clause in _clauses(reason):
        own = bool(key and _matches(key, clause))
        foreign = any(name != key and pattern.search(clause) for name, _, pattern in FIELD_PATTERNS)
        if own:
            kept.append(clause)
        elif foreign:
            other.append(clause)
        else:
            generic.append(clause)
    if kept:
        # If the C note also contains other fields, drop leftover generic fragments
        # such as "考虑产能制约）" after splitting a mixed sentence.
        excerpts = kept if other else kept + generic
        gap = None
        omitted = bool(other)
    elif other:
        excerpts = []
        gap = "原模型C列是综合指引摘要，未包含本字段的独立依据；已省略与本字段无关的营收、毛利率等表述，不以其他假设的理由凑数。"
        omitted = True
    else:
        excerpts = generic
        omitted = False
        if excerpts:
            gap = None
        elif formula:
            gap = "此为公式单元格，由相关折现组件按原模型公式计算，无独立市场依据。"
        else:
            gap = "原模型未填写本字段的独立依据，需人工确认。"
    attribution = None
    prefix = SOURCE_PREFIX.match(reason or "")
    if excerpts and prefix:
        attribution = f"出处：{prefix.group(1)}（原模型C列中与本字段直接相关的摘录）"
    elif excerpts:
        attribution = "出处：原模型C列中与本字段直接相关的摘录"
    elif evidence:
        attribution = "出处：原模型该行D列（历史或补充说明）"
    return {
        "field_key": key,
        "relevant_reason": "；".join(excerpts) if excerpts else "",
        "relevant_evidence": evidence,
        "attribution": attribution,
        "gap": gap,
        "omitted_unrelated": omitted,
    }


def revision_note(document: dict) -> dict:
    """Revision 0 originals have no saved timestamp; that is not a parse error."""
    updated = document.get("updated_at")
    revision = document.get("revision") or 0
    if updated:
        try:
            raw = str(updated).replace("Z", "+00:00")
            datetime.fromisoformat(raw)
            return {"updated_at": updated, "revision": revision, "available": True,
                    "display": f"最近保存修订时间见页面格式化结果（r{revision}）"}
        except ValueError:
            return {"updated_at": updated, "revision": revision, "available": False,
                    "display": f"修订时间无法解析：{updated}"}
    if revision == 0:
        return {"updated_at": None, "revision": 0, "available": False,
                "display": "尚无已保存修订，因此没有修订时间（当前为原模型 r0）"}
    return {"updated_at": None, "revision": revision, "available": False,
            "display": f"修订 r{revision} 没有记录保存时间"}


def annotate_rows(cells: list[dict]) -> list[dict]:
    rows = []
    for cell in cells:
        item = dict(cell)
        item["basis"] = field_basis(cell.get("label") or "", cell.get("reason") or "", cell.get("evidence") or "", cell.get("formula"))
        rows.append(item)
    return rows


def _fresh(point):
    try:
        age = (datetime.now(timezone.utc).date() - date.fromisoformat(str(point.get("date"))[:10])).days
        return 0 <= age <= 7
    except (TypeError, ValueError):
        return False


def get_foundation(ticker, refresh=False):
    ticker = workspace.canonical(ticker)
    document = workspace.get_document(ticker)
    source = workspace.template(ticker)
    currency = suggestions.catalog_info(ticker).get("currency") or "USD"
    rates = deepcopy(macro_rates.get_rates(currency, refresh=refresh))
    events = macro_rates.get_events(refresh=refresh)
    usable_rates = deepcopy(rates)
    if not _fresh(rates.get("ust10y") or {}):
        message = "数据不可用：10Y观测缺失、超过7天或日期在未来，不生成自动调整"
        rates["ust10y"] = {**(rates.get("ust10y") or {}), "error": message}
        usable_rates["ust10y"] = {"value": None, "error": message}
    produced = {}
    for scenario in workspace.CASES:
        scenario_source = {**source, "cells": {key: {**cell, "raw": document["cases"][scenario].get(key, {}).get("value", cell.get("raw"))} for key, cell in source["cells"].items()}}
        located = {name: suggestions.locate(scenario_source, name, writable=False) for name in ("rf", "kd", "debt_weight")}
        cards = macro_rates.macro_suggestions(
            rf=located["rf"].get("value"), kd=located["kd"].get("value"), debt_weight=located["debt_weight"].get("value"),
            rf_format=located["rf"].get("format", ""), kd_format=located["kd"].get("format", ""),
            currency=currency, rates=usable_rates, events=events, revision=document["revision"])
        for card in cards:
            name = card.get("cell_key_name")
            if name not in {"rf", "kd"} or card.get("after") is None:
                continue
            found = suggestions.locate(scenario_source, name, writable=True)
            if not found.get("ok"):
                continue
            key = found["cell"]["key"]
            # Limit pass-through debt repricing; a credit spread is not a policy rate.
            if name == "kd":
                delta = max(-.01, min(.01, card["after"] - card["before"]))
                card["after"] = card["before"] + delta
                if not 0 <= card["after"] <= .30:
                    continue
                card["formula"] += "；仅作固定信用利差假设，单次上限100bp，需人工确认"
            payload = produced.setdefault(key, {**card, "producer": "macro.foundation", "cell_key": key, "label": found["cell"]["label"], "event_key": f"foundation:{card['event_key']}:r{document['revision']}", "targets": {}})
            payload["targets"][scenario] = {"before": card["before"], "after": card["after"], "formula": card["formula"]}
    suggestions._persist(ticker, list(produced.values()), document, set(document.get("source_conflicts") or []))
    current_keys = set(p["event_key"] for p in produced.values())
    items = [item for item in suggestions.list_suggestions(ticker)["items"] if item.get("producer") == "macro.foundation" and item.get("event_key") in current_keys]
    from app.services import public_assumption_sources
    rows = public_assumption_sources.add_public_references(ticker, currency, annotate_rows(discount_cells(source)), rates, source, refresh)
    return {"ticker": ticker, "revision": document["revision"], "currency": currency,
            "rows": rows, "rates": rates, "events": events, "items": items,
            "revision_note": revision_note(document),
            "retrieved_at": datetime.now(timezone.utc).isoformat(), "ai_available": False,
            "policy_rule": "央行已实施决议与公开指引作主要政策依据；10Y反映市场利率路径，但不等于联邦基金目标。Rf偏离达到或超过10bp才建议；ERP/Beta/资本结构/g无可靠新证据时不自动调整。未接入市场隐含降息概率，不推测未来决议。"}
