"""Forward P/E from management EPS, derived guidance, consensus, or the workbook base case."""
from __future__ import annotations

from app.services import guidance_extract
from app.services import workbook_workspace as workspace
from app.services.assumption_suggestions import catalog_info, locate_income
from app.services.market_quote import quote_error


def _locate_eps(source, fy1_column: int | None) -> dict:
    sheet = workspace.role(source, "income")
    matches = [cell for cell in source["cells"].values()
               if cell["sheet"] == sheet and cell["column"] == 1
               and __import__("re").search(r"^基本EPS$", str(cell.get("raw") or cell.get("label") or ""))]
    if not matches:
        # Also accept the label on the same row as the value (A-column label field).
        matches = [cell for cell in source["cells"].values()
                   if cell["sheet"] == sheet and cell["column"] == (fy1_column or 2)
                   and __import__("re").search(r"^基本EPS$", str(cell.get("label") or ""))]
        if len(matches) == 1:
            return {"ok": True, "cell": matches[0], "value": _numeric(matches[0])}
        return {"ok": False, "gap": "数据不可用：利润表未找到「基本EPS」"}
    if len(matches) > 1:
        return {"ok": False, "gap": "数据不可用：标签 基本EPS 命中多处"}
    row = matches[0]["row"]
    if fy1_column:
        cell = next((item for item in source["cells"].values()
                     if item["sheet"] == sheet and item["row"] == row and item["column"] == fy1_column), None)
        if cell:
            return {"ok": True, "cell": cell, "value": _numeric(cell)}
    return {"ok": False, "gap": "数据不可用：未找到 FY+1 基本EPS 单元格"}


def _numeric(cell):
    raw = cell.get("raw")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    return None


def _shares(source) -> dict:
    """Diluted shares if labeled; otherwise a gap."""
    import re
    _sheet = workspace.role(source, "assumptions") or workspace.role(source, "summary")
    for cell in source["cells"].values():
        if cell["column"] != 2:
            continue
        if re.search(r"稀释股本|稀释后股本|ADS|流通股本", str(cell.get("label") or ""), re.I):
            raw = cell.get("raw")
            if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
                return {"ok": True, "cell": cell, "value": float(raw), "label": cell.get("label")}
    return {"ok": False, "gap": "数据不可用：未找到稀释股本"}


def _valid_price(ticker: str, currency: str) -> dict:
    from app.services import workbook_monitor
    market = workbook_monitor.quote(ticker, currency)
    error = market.get("quote_error") or quote_error(market)
    price = market.get("valuation_price")
    if error or price is None or not isinstance(price, (int, float)) or price <= 0:
        return {"ok": False, "gap": error or "数据不可用：现价不可信，未计算 Forward P/E", "market": market}
    return {"ok": True, "price": float(price), "market": market, "currency": market.get("valuation_currency") or currency}


def _currency_mismatch(eps_currency, price_currency, info) -> str | None:
    if eps_currency and price_currency and eps_currency.upper() != str(price_currency).upper():
        return f"不适用：EPS 币种 {eps_currency} 与股价币种 {price_currency} 不一致"
    # ADS vs common-share mismatch (e.g. PDD) when the model notes a different quoting unit.
    unit = str(info.get("share_unit") or info.get("quote_unit") or "")
    if unit and "ADS" in unit.upper() and "share" in unit.lower():
        return "不适用：ADS 与普通股口径不一致"
    _name = str(info.get("company_name") or "")
    if info.get("ads_mismatch"):
        return "不适用：ADS 与普通股口径不一致"
    return None


def _tier(name, eps, source, note=None, currency=None, expired=False, gap=None):
    return {
        "name": name,
        "eps": None if expired or (eps is not None and eps <= 0) else eps,
        "source": source,
        "note": note,
        "currency": currency,
        "expired": expired,
        "gap": gap or ("不适用：EPS 为负或为零" if eps is not None and eps <= 0 else None),
    }


def compute(ticker: str, *, documents=None, facts=None, estimates=None, today=None) -> dict:
    ticker = workspace.canonical(ticker)
    source = workspace.template(ticker)
    info = catalog_info(ticker)
    currency = info.get("currency") or "USD"
    price = _valid_price(ticker, currency)
    extracted = facts if facts is not None else guidance_extract.extract_ticker(ticker, documents=documents)
    guidance_facts = extracted.get("facts") if isinstance(extracted, dict) else extracted
    guidance_facts = guidance_facts or []

    tiers = []
    # 1. Management EPS guidance
    eps_facts = [fact for fact in guidance_facts if fact.get("metric") == "eps"]
    fy_eps = next((fact for fact in eps_facts if fact.get("period") == "fiscal_year"), None)
    q_eps = next((fact for fact in eps_facts if fact.get("period") == "next_quarter"), None)
    expired = bool(fy_eps and guidance_extract.guidance_expired(fy_eps.get("filed"), today=today))
    expired = expired or bool(q_eps and guidance_extract.guidance_expired(q_eps.get("filed"), today=today))
    if fy_eps and fy_eps.get("mid") is not None:
        tiers.append(_tier("management_eps", fy_eps["mid"], fy_eps, "全年管理层 EPS 指引", fy_eps.get("currency"), expired))
    elif q_eps and q_eps.get("mid") is not None:
        annualized = q_eps["mid"] * 4
        tiers.append(_tier("management_eps", annualized, q_eps, "单季指引按四季度年化运行率", q_eps.get("currency"), expired))
    else:
        tiers.append(_tier("management_eps", None, None, None, None, False, "数据不可用：没有管理层 EPS 指引"))

    # 2. Derived from revenue / margin / opex / tax / shares
    shares = _shares(source)
    income = locate_income(source, info.get("unit_scale") or 1e8)
    revenue = next((fact for fact in guidance_facts if fact.get("metric") == "revenue"), None)
    margin = next((fact for fact in guidance_facts if fact.get("metric") == "gross_margin"), None)
    opex = next((fact for fact in guidance_facts if fact.get("metric") == "operating_expenses"), None)
    tax = next((fact for fact in guidance_facts if fact.get("metric") == "tax_rate" and fact.get("period") == "fiscal_year"),
               next((fact for fact in guidance_facts if fact.get("metric") == "tax_rate"), None))
    # Annualize quarterly revenue / opex when needed
    rev_amt = opex_amt = None
    note = "由收入、毛利率、费用、税率和稀释股本倒推"
    if revenue and revenue.get("mid") is not None:
        rev_amt = revenue["mid"] * (4 if revenue.get("period") == "next_quarter" else 1)
        if revenue.get("period") == "next_quarter":
            note += "（收入与费用按单季指引年化）"
    if opex and opex.get("mid") is not None:
        opex_amt = opex["mid"] * (4 if opex.get("period") == "next_quarter" else 1)
    derived = guidance_extract.derive_eps(
        rev_amt,
        margin.get("mid") if margin else None,
        opex_amt,
        tax.get("mid") if tax else None,
        shares.get("value") if shares.get("ok") else None,
    )
    derived_expired = any(guidance_extract.guidance_expired((fact or {}).get("filed"), today=today)
                          for fact in (revenue, margin, opex, tax) if fact)
    if derived.get("value") is not None:
        tiers.append(_tier("derived_eps", derived["value"], {"revenue": revenue, "margin": margin, "opex": opex, "tax": tax, "shares": shares},
                           note, (revenue or {}).get("currency") or currency, derived_expired))
    else:
        tiers.append(_tier("derived_eps", None, derived, note, currency, False, derived.get("gap")))

    # 3. Consensus FY+1 EPS
    consensus = None
    if estimates is None:
        try:
            from app.services import market_opinions
            estimates = market_opinions.get_opinions(ticker).get("estimates") or {}
        except Exception as exc:
            estimates = {"data_available": False, "error": type(exc).__name__}
    consensus = _consensus_eps(estimates)
    if consensus is not None:
        tiers.append(_tier("consensus_eps", consensus["value"], consensus, "市场一致预期下一财年 EPS", consensus.get("currency") or currency))
    else:
        tiers.append(_tier("consensus_eps", None, estimates, "市场一致预期下一财年 EPS", currency, False,
                           "数据不可用：没有市场一致预期 FY+1 EPS"))

    # 4. Workbook Base FY+1 基本EPS
    fy1_column = (income.get("fy1") or {}).get("cell", {}).get("column") if income.get("ok") else None
    workbook_eps = _locate_eps(source, fy1_column)
    # The raw cell may be a formula; prefer a calculated Base case value when possible.
    value = workbook_eps.get("value")
    if workbook_eps.get("ok") and value is None:
        try:
            document = workspace.get_document(ticker)
            calculated = workspace.calculate(ticker, document["cases"])
            values = calculated["cases"]["base"].get("values") or {}
            key = workbook_eps["cell"]["key"]
            raw = values.get(key)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                value = float(raw)
        except Exception:
            value = None
    if value is not None:
        tiers.append(_tier("workbook_eps", value, workbook_eps, "工作簿 Base 情景 FY+1 基本EPS", currency))
    else:
        tiers.append(_tier("workbook_eps", value, workbook_eps, "工作簿 Base 情景 FY+1 基本EPS", currency, False,
                           workbook_eps.get("gap") or "数据不可用：工作簿 FY+1 基本EPS 无法计算"))

    chosen = None
    for tier in tiers:
        if tier["eps"] is not None and not tier["expired"] and not tier["gap"]:
            chosen = tier
            break

    pe = None
    reason = None
    if not price["ok"]:
        reason = price["gap"]
    elif chosen is None:
        reason = next((tier["gap"] for tier in tiers if tier["gap"]), "数据不可用：没有可用的 EPS")
        if any(tier.get("expired") and tier.get("source") for tier in tiers[:2]):
            reason = "不适用：指引已经过期"
    else:
        mismatch = _currency_mismatch(chosen.get("currency"), price.get("currency"), info)
        if mismatch:
            reason = mismatch
            chosen = None
        elif chosen["eps"] <= 0:
            reason = "不适用：EPS 为负或为零"
            chosen = None
        else:
            pe = price["price"] / chosen["eps"]

    return {
        "ticker": ticker,
        "price": price.get("price") if price.get("ok") else None,
        "price_currency": price.get("currency"),
        "quote": price.get("market"),
        "forward_pe": pe,
        "selected": chosen["name"] if chosen else None,
        "tiers": tiers,
        "reason": reason,
    }


def _consensus_eps(estimates: dict) -> dict | None:
    if not estimates or not estimates.get("data_available") and not estimates.get("earnings"):
        # Try common shapes
        pass
    earnings = estimates.get("earnings") or estimates.get("eps") or {}
    if isinstance(earnings, dict):
        # public_estimates style: earnings[avg][FY+1] or similar
        for key in ("fy1", "FY+1", "next_year", "avg"):
            node = earnings.get(key)
            if isinstance(node, (int, float)):
                return {"value": float(node), "path": key}
            if isinstance(node, dict):
                for sub in ("avg", "mean", "median", "FY+1", "fy1"):
                    if isinstance(node.get(sub), (int, float)):
                        return {"value": float(node[sub]), "path": f"{key}.{sub}"}
        # Flatten year keys
        for key, node in earnings.items():
            if re_fy1(key) and isinstance(node, (int, float)):
                return {"value": float(node), "path": key}
            if isinstance(node, dict) and re_fy1(key):
                for sub in ("avg", "mean", "median"):
                    if isinstance(node.get(sub), (int, float)):
                        return {"value": float(node[sub]), "path": f"{key}.{sub}"}
    if isinstance(estimates.get("eps_fy1"), (int, float)):
        return {"value": float(estimates["eps_fy1"]), "path": "eps_fy1"}
    return None


def re_fy1(key: str) -> bool:
    text = str(key).lower()
    return "fy+1" in text or "fy1" in text or "next" in text
