"""Read the user's active Excel DCF workbooks.

The supported workbook templates provide assumptions and projection conventions.
Their valuation delegates to the same input adapter and engine as the API;
unsupported formulas fail closed instead of trusting stale Excel caches.
"""
from __future__ import annotations

import logging
import re
import threading
from contextlib import closing
from copy import deepcopy
from math import isfinite
from datetime import datetime, timezone
from pathlib import Path
from app.services.fx import infer_quote_currency
from typing import Any, Dict, Iterable, Optional

from app.config import settings

log = logging.getLogger(__name__)

_CACHE: Dict[str, tuple[tuple[str, int, int], Dict[str, Any]]] = {}
_LOCK = threading.Lock()


def _number(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if isfinite(result) else None


def _text(value: Any) -> Optional[str]:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _ticker_folder(ticker: str) -> str:
    return _canonical_ticker(ticker).replace(".", "_")


_BACKUP_MARKERS = ("_pre_", "backup", "备份", "旧版")


def _canonical_ticker(ticker: str) -> str:
    """目录名 / 文件名里的 `_` 还原为交易所后缀的 `.`:BRK_B → BRK.B,002998_SZ → 002998.SZ。"""
    ticker = ticker.strip().upper()
    if ticker in {"BRK_B", "BRK-B"}:
        return "BRK.B"
    match = re.fullmatch(r"(\d{4,6})[_-](SZ|SH|HK|BJ)", ticker)
    return f"{match.group(1)}.{match.group(2)}" if match else ticker


def _workbook_path(ticker: str) -> Optional[Path]:
    if not settings.excel_model_enabled:
        return None
    root = settings.excel_model_dir()
    folder = _ticker_folder(ticker)
    directory = root / folder
    if not directory.is_dir():
        return None
    active = directory / f"DCF_{folder}_估值模型.xlsx"
    if active.is_file():
        return active
    # The root workbook is the active version.  Ignore monitor backups and
    # the pre_* snapshots so an old workbook cannot silently win.
    candidates = [p for p in directory.glob("DCF_*.xlsx")
                  if not any(marker in p.name.lower() for marker in _BACKUP_MARKERS)]
    if not candidates:
        return None
    exact = [p for p in candidates if p.stem.lower().startswith(f"dcf_{folder.lower()}_")]
    return sorted(exact or candidates, key=lambda p: p.stat().st_mtime, reverse=True)[0]


def _sheet(wb: Any, index: int) -> Any:
    try:
        return wb.worksheets[index]
    except (IndexError, AttributeError):
        return None


def _cell(ws: Any, address: str, numeric: bool = True) -> Any:
    if ws is None:
        return None
    try:
        value = ws[address].value
    except (KeyError, TypeError):
        return None
    return _number(value) if numeric else value


def _forecast_non_operating(income: Any, formula_income: Any) -> tuple[Optional[float], Optional[str]]:
    """利息及其他非经营(净)在预测期的取值,与工作簿 利润表!G10 同口径。

    模板写法是 G10=F10(基准年常数延续)或 G10=0(如 PDD 不延续);
    其它写法引擎无法复现:返回 None 并说明原因,估值阶段据此拒绝而不是算出一个看似合理的值。
    """
    forecast = _cell(formula_income, "G10", numeric=False)
    if forecast is None:
        return 0.0, None
    if isinstance(forecast, str) and forecast.startswith("="):
        if forecast.replace("$", "").replace(" ", "").upper() != "=F10":
            return None, f"利润表!G10 公式 {forecast} 不是模板写法(=F10),引擎无法复现非经营项"
        return _cell(income, "F10") or 0.0, None
    value = _number(forecast)
    if value is None:
        return None, "利润表!G10 必须是数值或 =F10"
    return value, None


def _wacc(values: Dict[str, Optional[float]]) -> Optional[float]:
    rf = values.get("risk_free_rate")
    erp = values.get("erp")
    beta = values.get("beta")
    kd = values.get("cost_of_debt")
    debt_weight = values.get("debt_weight")
    tax = values.get("tax_rate")
    if None in (rf, erp, beta, kd, debt_weight, tax):
        return None
    ke = rf + beta * erp
    return ke * (1.0 - debt_weight) + kd * (1.0 - tax) * debt_weight



def model_to_request(model: Dict[str, Any]) -> Dict[str, Any]:
    """Canonical request: raw model-currency amounts and raw shares/ADS."""
    a = model["assumptions"]
    for key in ("wacc", "terminal_growth", "shares_100m"):
        if _number(a.get(key)) is None:
            raise ValueError(f"Missing or non-finite workbook assumption: {key}")
    holding = model["model_type"] == "HOLDING"
    scale = float(model.get("unit_scale") or 1e8)
    rev = _number(model["historical"].get("base_revenue_100m"))
    rev = rev * scale if rev is not None else 0.0
    non_operating = _number(model["historical"].get("non_operating_expense_100m"))
    if non_operating is None and not holding:
        raise ValueError("Non-operating forecast line (利润表!G10) is not reproducible by the engine")
    asm = {
        "non_operating_expense": non_operating * scale if not holding else None,
        "wacc": a.get("wacc"), "terminal_growth": a.get("terminal_growth"),
        "diluted_shares": float(a["shares_100m"]) * scale,
        "tax_rate": a.get("tax_rate"), "ebit_margin": a.get("ebit_margin"),
        "da_pct_revenue": a.get("da_pct_revenue"),
        "capex_pct_revenue": a.get("capex_pct_revenue"),
        "nwc_pct_revenue": a.get("nwc_pct_revenue"),
        "risk_free_rate": a.get("risk_free_rate"), "erp": a.get("erp"),
        "beta": a.get("beta"), "pre_tax_cost_of_debt": a.get("cost_of_debt"),
        "debt_weight": a.get("debt_weight"),
    }
    asm.update({f"revenue_growth_y{i+1}": g for i, g in enumerate(a["growth"])})
    if holding:
        asm.update(
            operating_profit_base=float(a["operating_profit_base_100m"]) * scale,
            portfolio_value=float(a["portfolio_value_100m"]) * scale,
            holding_discount=a["holding_discount"],
        )
    else:
        net_debt = float(a["net_debt_100m"]) * scale
        asm.update(cash=max(0.0, -net_debt), debt=max(0.0, net_debt))
    return {
        "ticker": model["ticker"], "currency": model["currency"], "unit": "raw",
        "forecast_years": 5, "model_type": model["model_type"],
        "discount_convention": "mid_year",
        "holding_projection_method": model.get("holding_projection_method", "compound"),
        "base_revenue": rev,
        "base_ebit": rev * float(a.get("ebit_margin") or 0.0),
        "base_da": rev * float(a.get("da_pct_revenue") or 0.0),
        "base_capex": rev * float(a.get("capex_pct_revenue") or 0.0),
        "base_nwc_change": rev * float(a.get("nwc_pct_revenue") or 0.0),
        "assumptions": [{"key": key, "value": value, "source": "auto"}
                        for key, value in asm.items() if value is not None],
    }


def _calc_valuation(model: Dict[str, Any]) -> Dict[str, Any]:
    from app.dcf.engine import run_dcf, validate_inputs
    from app.schemas.dcf import DCFCalculateRequest
    from app.services.dcf_service import _assumption_map, _build_inputs

    try:
        if model["model_type"] == "OPERATING":
            for key in ("ebit_margin", "tax_rate", "da_pct_revenue", "capex_pct_revenue", "nwc_pct_revenue"):
                if model["assumptions"].get(key) is None:
                    raise ValueError(f"Missing operating assumption: {key}")
        req = DCFCalculateRequest(**model_to_request(model))
        inputs = _build_inputs(req, _assumption_map(req))
        validate_inputs(inputs)
        out = run_dcf(inputs)
        if not out.valid:
            raise ValueError("Invalid workbook valuation")
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        return {"data_available": False, "reason": str(exc)}
    price = _number(model["assumptions"].get("model_current_price"))
    return {
        "data_available": True,
        "enterprise_value_100m": out.enterprise_value / 1e8,
        "equity_value_100m": out.equity_value / 1e8,
        "pv_explicit_100m": out.sum_pv_fcff / 1e8,
        "pv_terminal_100m": out.pv_terminal_value / 1e8,
        "terminal_value_100m": out.terminal_value / 1e8,
        "forecast_fcf_100m": [f / 1e8 for f in out.fcff_series],
        "intrinsic_per_share": out.intrinsic_per_share,
        "model_upside": out.intrinsic_per_share / price - 1 if price is not None and price > 0 else None,
    }


def _read_uncached(ticker: str, path: Path) -> Dict[str, Any]:
    from openpyxl import load_workbook

    with closing(load_workbook(path, data_only=True, read_only=True)) as data_wb, \
            closing(load_workbook(path, data_only=False, read_only=True)) as formula_wb:
        return _parse_workbooks(ticker, path, data_wb, formula_wb)


_SHEET_ROLES = {"summary": (("估值摘要", "summary"), 0), "assumptions": (("估值假设",), 1),
                "income": (("利润表", "income"), 2), "dcf": (("DCF计算", "dcf"), 5)}
_UNIT_SCALES = (("亿", 1e8), ("百万", 1e6), ("万", 1e4))


def _named_sheet(wb: Any, role: str) -> Any:
    """按表名定位工作表;找不到再退回模板的固定位置(A 股模板多插了"业绩预测"表,索引会错位)。"""
    names, index = _SHEET_ROLES[role]
    for title in getattr(wb, "sheetnames", []) or []:
        if any(name.lower() in title.lower() for name in names):
            try:
                return wb[title]
            except KeyError:
                break
    return _sheet(wb, index)


def _label_rows(ws: Any) -> list:
    """(行号, A 列标签, B 列原始内容) 列表;用公式工作簿读取,公式单元格才不会因无缓存而丢失。"""
    rows = []
    if ws is None:
        return rows
    for row in ws.iter_rows(min_row=1, max_row=200, min_col=1, max_col=2):
        label = row[0].value
        value = row[1].value if len(row) > 1 else None
        if isinstance(label, str) and label.strip() and value is not None:
            rows.append((row[0].row, label.strip(), value))
    return rows


def _unit_scale(*texts: Any) -> Optional[float]:
    for text in texts:
        if not isinstance(text, str):
            continue
        for marker, scale in _UNIT_SCALES:
            if marker in text:
                return scale
    return None


def _parse_workbooks(ticker: str, path: Path, data_wb: Any, formula_wb: Any) -> Dict[str, Any]:
    summary = _named_sheet(formula_wb, "summary")
    assumption = _named_sheet(data_wb, "assumptions")
    income = _named_sheet(data_wb, "income")
    formula_assumption = _named_sheet(formula_wb, "assumptions")
    formula_income = _named_sheet(formula_wb, "income")
    labels = _label_rows(formula_assumption)
    warnings: list = []

    def locate(pattern: str) -> Optional[tuple]:
        for row, label, raw in labels:
            if re.search(pattern, label, re.I):
                return row, label, raw
        return None

    def number_at(pattern: str, fallback: str) -> Optional[float]:
        hit = locate(pattern)
        return _cell(assumption, f"B{hit[0]}" if hit else fallback)

    def formula_at(pattern: str, fallback: str) -> Any:
        hit = locate(pattern)
        return _cell(formula_assumption, f"B{hit[0]}" if hit else fallback, numeric=False)

    def normalized(formula: Any) -> str:
        return str(formula).replace("$", "").replace(" ", "").upper()

    type_hit = locate(r"模型类型")
    raw_type = type_hit[2] if type_hit else _cell(assumption, "B40", numeric=False)
    model_type = "OPERATING" if raw_type is None or _number(raw_type) is not None else _text(raw_type).upper()
    if model_type not in {"OPERATING", "HOLDING"}:
        raise ValueError(f"Unsupported workbook model type: {raw_type}")

    values: Dict[str, Optional[float]] = {
        "tax_rate": number_at(r"^有效税率", "B18"),
        "da_pct_revenue": number_at(r"折旧摊销/收入|D&A/收入", "B19"),
        "capex_pct_revenue": number_at(r"资本支出/收入|CAPEX/收入", "B20"),
        "nwc_pct_revenue": number_at(r"营运资本变动/收入", "B21"),
        "risk_free_rate": number_at(r"无风险利率", "B25"),
        "erp": number_at(r"股权风险溢价", "B26"),
        "beta": number_at(r"^BETA", "B27"),
        "cost_of_debt": number_at(r"税前债务成本", "B29"),
        "debt_weight": number_at(r"债务权重", "B30"),
    }
    for key, pattern in (("da_pct_revenue", r"折旧摊销"), ("capex_pct_revenue", r"资本支出")):
        hit = locate(pattern)
        if values[key] is None and hit and "/收入" not in hit[1]:
            warnings.append(f"{hit[1]} 为逐年绝对值而非收入占比,引擎无法复现,估值仅由工作簿公式计算")

    wacc_formula = formula_at(r"^WACC", "B31")
    if isinstance(wacc_formula, str) and wacc_formula.startswith("="):
        if normalized(wacc_formula) == "=B28*(1-B30)+B29*(1-B18)*B30":
            wacc = _wacc(values)
        else:
            wacc = None
            warnings.append("WACC 公式不是模板写法,引擎不复用无缓存的 Excel 值;估值仅由工作簿公式计算")
    else:
        wacc = _number(wacc_formula)

    growth = [number_at(rf"FY\+{i}\s*收入增长率", f"B{i + 4}") for i in range(1, 6)]
    growth = [float(value) for value in growth if value is not None]
    if len(growth) != 5:
        raise ValueError("Excel model must contain five growth assumptions (FY+1..FY+5)")
    gross_margin = number_at(r"^毛利率", "B12")
    rd_pct = number_at(r"研发费用率", "B13")
    sga_pct = number_at(r"销售管理费用率", "B14")
    if sga_pct is None and locate(r"^销售费用率") and locate(r"^管理费用率"):
        sales, admin = number_at(r"^销售费用率", "B13"), number_at(r"^管理费用率", "B14")
        sga_pct = sales + admin if None not in (sales, admin) else None
    ebit_margin = number_at(r"营业利润率", "B15")
    margin_formula = formula_at(r"营业利润率", "B15")
    if isinstance(margin_formula, str) and margin_formula.startswith("="):
        if normalized(margin_formula) != "=B12-B13-B14":
            warnings.append("营业利润率公式不是模板写法,引擎按毛利率-费用率推算或留空")
        ebit_margin = None
    if ebit_margin is None and None not in (gross_margin, rd_pct, sga_pct):
        ebit_margin = gross_margin - rd_pct - sga_pct
    values.update({"gross_margin": gross_margin, "rd_pct": rd_pct, "sga_pct": sga_pct})
    values["wacc"] = wacc
    values["terminal_growth"] = number_at(r"永续增长率", "B34")
    values["model_current_price"] = number_at(r"^当前股价", "B37")
    values["shares_100m"] = number_at(r"流通股本|总股本", "B38")
    values["net_debt_100m"] = number_at(r"^净债务", "B39")
    values["portfolio_value_100m"] = number_at(r"投资.*组合市值", "B42")
    values["operating_profit_base_100m"] = number_at(r"经营利润.*基", "B43")
    values["holding_discount"] = number_at(r"控股.*折扣|综合折扣", "B44")

    non_operating, non_operating_warning = _forecast_non_operating(income, formula_income)
    if non_operating_warning:
        warnings.append(non_operating_warning)
    heading = str(_cell(summary, "A2", numeric=False) or "")
    currency_match = re.search(r"币种\s*[:：]\s*(人民币|美元|CNY|USD)", heading, re.I)
    if not currency_match:
        raise ValueError("Workbook currency must be declared in summary A2")
    currency = "CNY" if currency_match.group(1).upper() in {"人民币", "CNY"} else "USD"
    shares_hit = locate(r"流通股本|总股本")
    unit_scale = _unit_scale(shares_hit[1] if shares_hit else None,
                             _cell(formula_income, "A1", numeric=False),
                             _cell(formula_assumption, "A2", numeric=False)) or 1e8
    unit_name = {1e8: "亿", 1e6: "百万", 1e4: "万"}[unit_scale]
    projection_method = "compound"
    if model_type == "HOLDING":
        dcf_sheet = _named_sheet(formula_wb, "dcf")
        formulas = [str(_cell(dcf_sheet, f"{col}9", numeric=False)).replace("'", "").replace("$", "").replace(" ", "") for col in "BCDEF"]
        expected = ["=估值假设!B43"] + [f"=B9*(1+估值假设!B{i})" for i in range(5, 9)]
        compound = ["=估值假设!B43*(1+估值假设!B5)"] + [f"={col}9*(1+估值假设!B{i})" for col, i in zip("BCDE", range(6, 10))]
        if formulas == expected:
            projection_method = "base_relative"
            warnings.append("BRK workbook B9:F9 uses first-year base and non-compounding growth_y1:y4; growth_y5 is unused. This differs from the monitor's compound projection.")
        elif formulas != compound:
            raise ValueError("Unsupported HOLDING projection formulas in DCF B9:F9")
    model: Dict[str, Any] = {
        "ticker": _canonical_ticker(ticker),
        "available": True,
        "workbook_path": str(path),
        "workbook_name": path.name,
        "last_modified": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(),
        "sheet_names": list(formula_wb.sheetnames),
        "model_type": model_type,
        "forecast_years": 5,
        "discount_convention": "mid_year",
        "holding_projection_method": projection_method,
        "currency": currency,
        # `*_100m` 字段按工作簿自身单位记录;unit_scale 给出换算到原始币种金额的倍数(亿=1e8,万=1e4)。
        "unit_scale": unit_scale,
        "unit_label": f"{unit_name}{'人民币' if currency == 'CNY' else '美元'}",
        "assumptions": {
            "growth": growth,
            "gross_margin": gross_margin,
            "rd_pct": rd_pct,
            "sga_pct": sga_pct,
            "ebit_margin": ebit_margin,
            **values,
        },
        "historical": {
            "base_year": _text(_cell(income, "F3", numeric=False)),
            "base_revenue_100m": _cell(income, "F4"),
            "non_operating_expense_100m": non_operating,
        },
        "audit": {
            "warnings": warnings,
            "source": "excel_model",
            "source_type": "user_workbook",
            "formula_examples": {
                "wacc": wacc_formula,
                "ebit_margin": margin_formula,
            },
        },
    }
    model["valuation"] = _calc_valuation(model)
    if not model["valuation"]["data_available"]:
        model.update(available=False, error=model["valuation"]["reason"])
    return model

def load_model(ticker: str) -> Optional[Dict[str, Any]]:
    """Return the active workbook model, cached by file modification time."""
    ticker = _canonical_ticker(ticker)
    path = _workbook_path(ticker)
    if path is None:
        return None
    try:
        stat = path.stat()
        stamp = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return None
    with _LOCK:
        cached = _CACHE.get(ticker)
        if cached and cached[0] == stamp:
            return deepcopy(cached[1])
    try:
        model = _read_uncached(ticker, path)
    except Exception as exc:
        log.warning("Excel model read failed for %s: %s", ticker, exc)
        return {"ticker": ticker, "available": False, "workbook_path": str(path), "error": str(exc)}
    with _LOCK:
        _CACHE[ticker] = (stamp, deepcopy(model))
    return model


def list_models() -> list[Dict[str, Any]]:
    """股票池:原始目录下每个可识别的工作簿一行。

    引擎复现不了的工作簿(A 股模板、非模板 WACC 公式等)也列出,但 engine_available=False
    并给出原因;它们仍可在 Workbench 中用工作簿自身公式计算。
    """
    root = settings.excel_model_dir()
    if not root.is_dir() or not settings.excel_model_enabled:
        return []
    output = []
    for directory in sorted(p for p in root.iterdir() if p.is_dir()):
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,15}", _canonical_ticker(directory.name)):
            continue
        model = load_model(directory.name)
        if not model:
            continue
        available = bool(model.get("available"))
        output.append({
            "ticker": model["ticker"],
            "workbook_name": model.get("workbook_name") or Path(model["workbook_path"]).name,
            "workbook_path": model["workbook_path"],
            "last_modified": model.get("last_modified"),
            "model_type": model.get("model_type"),
            "currency": model.get("currency"),
            "unit_scale": model.get("unit_scale"),
            "engine_available": available,
            "error": None if available else model.get("error"),
            "warnings": model.get("audit", {}).get("warnings", []),
            "valuation": model.get("valuation") or {"data_available": False, "reason": model.get("error")},
        })
    return output


def model_to_defaults(model: Dict[str, Any], market: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Legacy display fields plus a lossless calculate request."""
    if not model.get("valuation", {}).get("data_available"):
        raise ValueError(model.get("valuation", {}).get("reason", "Workbook valuation unavailable"))
    a = model["assumptions"]
    scale = float(model.get("unit_scale") or 1e8)
    req = model_to_request(model)
    base = {
        "wacc": a["wacc"], "tgr": a["terminal_growth"],
        "growth": a["growth"][0], "growth_years": list(a["growth"]),
        "tax_rate": a["tax_rate"], "margin": a["ebit_margin"],
        "rev": req["base_revenue"] / 1e9, "ebit": req["base_ebit"] / 1e9,
        "da": req["base_da"] / 1e9, "capex": req["base_capex"] / 1e9,
        "nwc": req["base_nwc_change"] / 1e9,
        "shares": float(a["shares_100m"]) * scale,
        "currentPrice": a["model_current_price"],
    }
    holding = model["model_type"] == "HOLDING"
    if holding:
        base.update(operating_profit_base=float(a["operating_profit_base_100m"]) * scale,
                    portfolio_value=float(a["portfolio_value_100m"]) * scale,
                    holding_discount=a["holding_discount"])
    scenarios = {"base": base}
    for name, gf, mf, wd, gd in [("bear", 0.5, 0.7, 0.015, -0.01), ("bull", 1.5, 1.3, -0.015, 0.01)]:
        scenarios[name] = {
            **base, "growth": base["growth"] * gf,
            "growth_years": [g * gf for g in base["growth_years"]],
            "margin": base["margin"] if holding else base["margin"] * mf,
            "wacc": base["wacc"] + wd, "tgr": base["tgr"] + gd,
        }
    asm = {item["key"]: item["value"] for item in req["assumptions"]}
    market = market or {}
    live_price = _number(market.get("price"))
    same_currency = market.get("currency") == model["currency"]
    price = live_price if same_currency and live_price is not None and live_price > 0 else a["model_current_price"]
    for scenario in scenarios.values():
        scenario["currentPrice"] = price
    metadata = {key: req[key] for key in
                ("forecast_years", "model_type", "discount_convention", "holding_projection_method", "currency")}
    return {
        "ticker": model["ticker"], "available": True, **metadata,
        "quote_currency": infer_quote_currency(
            model.get("ticker"), market.get("currency") or model.get("currency")
        ),
        "current_price": price, "dcf_request": req,
        "assumptions": scenarios,
        "base_intrinsic": model["valuation"]["intrinsic_per_share"],
        "balance_sheet": {
            "cash": asm.get("cash", 0.0), "investments": 0.0, "debt": asm.get("debt", 0.0),
            "minority_interest": 0.0,
            "market_cap": _number(market.get("market_cap")) if same_currency else None,
            "beta": a.get("beta"),
        },
        "model": {
            "workbook_name": model["workbook_name"], "workbook_path": model["workbook_path"],
            "last_modified": model["last_modified"], **metadata,
            "unit_label": model["unit_label"], "base_year": model["historical"].get("base_year"),
            "tax_rate": a.get("tax_rate"), "shares_100m": a.get("shares_100m"),
            "net_debt_100m": a.get("net_debt_100m"), "valuation": model["valuation"],
            "warnings": model.get("audit", {}).get("warnings", []),
        },
        "meta": {
            "source": "excel_model", "source_type": "user_workbook",
            "provider_attempted": "excel_model", "workbook_path": model["workbook_path"],
            "model_type": model["model_type"], "model_current_price": a["model_current_price"],
            "tax_rate": a.get("tax_rate"), "wacc_auto": a.get("wacc"),
            "base_year": model["historical"].get("base_year"),
            "live_market_price": live_price, "live_market_currency": market.get("currency"),
        },
    }
