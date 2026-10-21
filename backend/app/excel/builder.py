"""Excel 工作簿构建器:13 个 Sheet,保留全精度模型计算快照。

色彩约定(见 TECHNICAL_DESIGN §7.4):
    蓝色 = Hardcoded Input(可修改输入) / 黑色 = Formula / 绿色 = External Data / 灰色 = Historical
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
import re
from urllib.parse import urlsplit
from typing import Any, Dict, List

from openpyxl import Workbook
from openpyxl.styles import Alignment

from app.dcf.engine import compute_enterprise_value
from openpyxl.utils import get_column_letter

from app.excel.formats import (
    set_row_height,
    set_widths,
    write_cell,
)
from app.excel.models import ExcelModel, safe_num

# 数字格式
FMT_NUM = "#,##0"
FMT_NUM_2 = "#,##0.00"
FMT_PCT = "0.0%"
FMT_PCT_2 = "0.00%"

# Raw currency amounts to display units.
_MILLION = 1_000_000.0
_BILLION = 1_000_000_000.0


def _money(v: float, unit: str) -> float:
    """Raw currency amounts to display units; per-share values are not scaled."""
    if unit == "billions":
        return v / _BILLION
    if unit == "millions":
        return v / _MILLION
    return v


def _val(model: ExcelModel, v: float) -> float:
    return _money(safe_num(v), model.unit)


def _series_years(series: Dict[str, Any]) -> List[int]:
    """从序列 dict 中提取预测期序号(兼容 'y1','1',或实际年份 '2026')。

    返回按 1 开始的预测期索引 [1,2,3,...],便于与 base_year 对齐。
    """
    idx = []
    for k in series.keys():
        if k is None:
            continue
        s = str(k)
        if s.startswith("y") and s[1:].isdigit():
            idx.append(int(s[1:]))
        elif s.isdigit():
            idx.append(int(s))
    return sorted(set(idx))


def _series_value(series: Dict[str, Any], period: int) -> Any:
    """从序列 dict 按预测期序号取值(兼容 yN / N / 实际年份键)。"""
    if not series:
        return None
    for key in (f"y{period}", str(period)):
        if key in series:
            return series.get(key)
    # 兜底:匹配数值键
    return series.get(period)


def _base_fiscal_year(model: ExcelModel) -> int:
    """最近一个真实历史年(取最后一个 is_actual 或倒数第二个,避免取到 estimate)。"""
    fin = model.financials or []
    if not fin:
        return 0
    for f in reversed(fin):
        data = f.get("data") or f
        if not (data.get("is_actual") is False or f.get("is_actual") is False):
            label = str(f.get("fiscal_year") or "")
            match = re.fullmatch(r"(?:FY)?(\d{4}|\d{2})", label, re.IGNORECASE)
            if match:
                year = int(match.group(1))
                return 2000 + year if year < 100 else year
    return 0


class SheetBuilder:
    """按 sheet 名组织各页构建逻辑。"""

    def __init__(self, model: ExcelModel):
        self.model = model
        self.wb = Workbook()
        self.wb.remove(self.wb.active)

    # ------------------------------------------------------------------
    def build(self) -> Workbook:
        self.cover()
        self.summary()
        self.assumptions()
        self.historical()
        self.forecast()
        self.dcf()
        self.wacc_sheet()
        self.sensitivity()
        self.scenarios()
        self.valuation()
        self.market_data()
        self.stock_news()
        self.sources()
        return self.wb

    # ------------------------------------------------------------------
    # 1. Cover
    # ------------------------------------------------------------------
    def cover(self):
        ws = self.wb.create_sheet("Cover")
        set_widths(ws, {1: 4, 2: 28, 3: 50})
        m = self.model
        comp = m.company or {}
        r = 2
        write_cell(ws, r, 2, "DCF 估值模型", "title")
        set_row_height(ws, r, 28)
        r += 1
        write_cell(ws, r, 2, f"{comp.get('name', m.ticker)} ({m.ticker})", "section")
        r += 2

        rows = [
            ("交易所", comp.get("exchange", "")),
            ("行业", comp.get("industry", "")),
            ("板块", comp.get("sector", "")),
            ("国家/地区", comp.get("country", "")),
            ("币种", m.currency),
            ("单位", m.unit),
            ("生成时间", m.generated_at or datetime.now().strftime("%Y-%m-%d %H:%M")),
            ("情景", m.scenario),
            ("数据源", "Mock/Demo" if self._is_demo() else comp.get("source", "Model")),
        ]
        for label, val in rows:
            write_cell(ws, r, 2, label, "label")
            write_cell(ws, r, 3, val, "external")
            r += 1
        r += 1
        write_cell(ws, r, 2, "说明", "section")
        r += 1
        notes = [
            "本工作簿由投研终端自动生成,用于 DCF 估值分析。",
            "色彩约定: 蓝=输入快照 | 黑=模型计算结果 | 绿=来源数据 | 灰=原始基准。",
            "模型计算结果为导出时快照；输入来源和 override 见 Assumptions / Sources。",
        ]
        if self._is_demo():
            notes.append("【警告】当前为演示数据(Mock),并非真实财务数据,请勿用于投资决策。")
        for n in notes:
            write_cell(ws, r, 2, "•", "text")
            write_cell(ws, r, 3, n, "note")
            r += 1

    def _is_demo(self) -> bool:
        comp = self.model.company or {}
        return bool(comp.get("is_mock") or self.model.market.get("is_mock"))

    # ------------------------------------------------------------------
    # 2. Summary
    # ------------------------------------------------------------------
    def summary(self):
        ws = self.wb.create_sheet("Summary")
        set_widths(ws, {1: 4, 2: 34, 3: 22, 4: 22, 5: 22})
        m = self.model
        r = 2
        write_cell(ws, r, 2, "估值摘要", "title")
        r += 2

        # 关键结果
        base = m.dcf_result.get("base") or {}
        prob = m.dcf_result.get("probability_weighted_intrinsic")
        headers = ["指标", "Base", "Bull", "Bear"]
        for c, h in enumerate(headers, start=2):
            write_cell(ws, r, c, h, "header")
        r += 1
        intrinsic = {
            "base": (m.dcf_result.get("base") or {}).get("intrinsic_per_share"),
            "bull": (m.dcf_result.get("bull") or {}).get("intrinsic_per_share"),
            "bear": (m.dcf_result.get("bear") or {}).get("intrinsic_per_share"),
        }
        rows = [
            ("内在价值/股", intrinsic, FMT_NUM_2),
            ("EV", {name: (m.dcf_result.get(name) or {}).get("ev") for name in intrinsic}, FMT_NUM),
            ("股权价值", {name: (m.dcf_result.get(name) or {}).get("equity_value") for name in intrinsic}, FMT_NUM),
            ("终值", {name: (m.dcf_result.get(name) or {}).get("terminal_value") for name in intrinsic}, FMT_NUM),
        ]
        for label, vals, fmt in rows:
            write_cell(ws, r, 2, label, "label")
            for i, k in enumerate(["base", "bull", "bear"]):
                v = vals.get(k)
                if v is not None and label != "内在价值/股":
                    v = _val(m, v)
                kind = "result" if v is not None else "text"
                write_cell(ws, r, 3 + i, v, kind, number_format=fmt)
            r += 1

        if prob is not None:
            write_cell(ws, r, 2, "概率加权内在价值/股", "label")
            write_cell(ws, r, 3, prob, "result", number_format=FMT_NUM_2)
            r += 1

        # 当前价 / 上行空间
        price = m.market.get("price")
        if price is not None:
            write_cell(ws, r, 2, f"参考股价 ({m.market.get('currency') or 'unknown'})", "label")
            write_cell(ws, r, 3, price, "external", number_format=FMT_NUM_2)
            r += 1
            upside = base.get("upside")
            if upside is not None:
                write_cell(ws, r, 2, "Base 上行空间", "label")
                write_cell(ws, r, 3, float(upside) / 100, "result", number_format=FMT_PCT_2)
                r += 1

        r += 1
        # 估值交叉验证
        write_cell(ws, r, 2, "估值交叉验证 (Cross Check)", "section")
        r += 1
        cc = m.cross_check
        methods = cc.get("methods", []) if isinstance(cc, dict) else []
        if not methods and cc.get("message"):
            write_cell(ws, r, 5, cc["message"], "note")
        write_cell(ws, r, 2, "方法", "header")
        write_cell(ws, r, 3, "隐含价/股", "header")
        write_cell(ws, r, 4, "上行空间", "header")
        r += 1
        for meth in methods:
            if isinstance(meth, dict):
                write_cell(ws, r, 2, meth.get("label", meth.get("method", "")), "label")
                write_cell(ws, r, 3, meth.get("implied_price"), "formula", number_format=FMT_NUM_2)
                write_cell(ws, r, 4, meth.get("upside"), "formula", number_format=FMT_PCT_2)
                r += 1
        med = cc.get("median_implied_price")
        if med is not None:
            write_cell(ws, r, 2, "中位数隐含价", "label")
            write_cell(ws, r, 3, round(float(med), 2), "result", number_format=FMT_NUM_2)
            r += 1

    # ------------------------------------------------------------------
    # 3. Assumptions
    # ------------------------------------------------------------------
    def assumptions(self):
        ws = self.wb.create_sheet("Assumptions")
        set_widths(ws, {1: 4, 2: 38, 3: 24, 4: 24, 5: 46})
        m = self.model
        write_cell(ws, 2, 2, "核心假设 (Effective Inputs)", "title")
        for col, label in enumerate(["参数", "值", "来源", "单位"], 2):
            write_cell(ws, 4, col, label, "header")
        first = ["forecast_years", "model_type", "discount_convention",
                 "holding_projection_method", "currency", "wacc", "terminal_growth"]
        keys = [k for k in first if k in m.assumptions]
        keys += [k for k in m.assumptions if k not in keys]
        amounts = {"base_revenue", "base_ebit", "base_da", "base_capex", "base_nwc_change",
                   "cash", "investments", "debt", "minority_interest", "operating_profit_base",
                   "portfolio_value", "market_cap"}
        rates = ("growth", "cagr", "margin", "tax_rate", "pct_revenue", "discount", "wacc",
                 "risk_free_rate", "erp", "cost_of_debt", "risk_premium", "weight", "prob_")
        for row, key in enumerate(keys, 5):
            value = m.assumptions[key]
            fmt, unit = FMT_NUM_2, ""
            if key in amounts:
                value = _val(m, value) if value is not None else None
                unit = f"{m.currency} {m.unit}"
            elif key == "diluted_shares":
                fmt, unit = FMT_NUM, "shares (raw)"
            elif key == "forecast_years":
                fmt, unit = FMT_NUM, "years"
            elif isinstance(value, (int, float)) and any(token in key for token in rates) and key != "wacc_mode":
                fmt, unit = FMT_PCT_2, "ratio"
            write_cell(ws, row, 2, key, "label")
            write_cell(ws, row, 3, value, "input" if isinstance(value, (int, float)) else "text",
                       number_format=fmt)
            write_cell(ws, row, 4, m.assumption_sources.get(key, "model"), "text")
            write_cell(ws, row, 5, unit, "text")
        ws.freeze_panes = "C5"

    def historical(self):
        ws = self.wb.create_sheet("Historical Financials")
        set_widths(ws, {1: 4, 2: 34})
        m = self.model
        write_cell(ws, 2, 2, "模型原始基准 (Source Base)", "title")
        write_cell(ws, 4, 2, "指标", "header")
        fields = [("营收", "revenue"), ("EBIT", "ebit"), ("折旧摊销 D&A", "da"),
                  ("资本开支", "capex"), ("营运资本变动", "nwc_change")]
        for col, entry in enumerate(m.financials, 3):
            ws.column_dimensions[get_column_letter(col)].width = 22
            write_cell(ws, 4, col, entry.get("period") or entry.get("fiscal_year") or "Model base", "header")
            for row, (label, key) in enumerate(fields, 5):
                write_cell(ws, row, 2, label, "label")
                value = (entry.get("data") or entry).get(key)
                write_cell(ws, row, col, _val(m, value) if value is not None else None,
                           "historical", number_format=FMT_NUM_2)
        write_cell(ws, 12, 2, f"单位: {m.currency} {m.unit}. 原始基准不含用户 override。", "note")

    def forecast(self):
        ws = self.wb.create_sheet("Forecast")
        set_widths(ws, {1: 4, 2: 34, 3: 22})
        m = self.model
        write_cell(ws, 2, 2, f"预测 (Forecast) - {m.scenario.title()}", "title")
        base_scn = m.scenario_series.get(m.scenario) or {}
        fcff = base_scn.get("fcff") or (m.dcf_result.get(m.scenario) or {}).get("fcff_series") or {}
        periods = _series_years(fcff)
        base_year = _base_fiscal_year(m)
        holding = m.dcf_result.get("model_type") == "HOLDING"
        rows = ([("经营利润", "operating_profit"), ("FCF", "fcff")] if holding else [
            ("营收 Revenue", "revenue"), ("EBIT", "ebit"), ("税率", "tax_rate"),
            ("税后 EBIT", "ebit_after_tax"), ("折旧摊销 D&A", "da"),
            ("资本开支 Capex", "capex"), ("营运资本变动", "nwc_change"), ("FCFF", "fcff")])
        write_cell(ws, 4, 2, "指标", "header")
        write_cell(ws, 4, 3, f"{base_year} 基准" if base_year else "Model base", "header")
        base_values = {key.removeprefix("base_"): value for key, value in m.dcf_request.items()
                       if key.startswith("base_")}
        if not base_values and m.financials:
            base_values = m.financials[-1].get("data") or m.financials[-1]
        base_values["tax_rate"] = m.assumptions.get("tax_rate")
        base_values["operating_profit"] = m.assumptions.get("operating_profit_base")
        for col, period in enumerate(periods, 4):
            ws.column_dimensions[get_column_letter(col)].width = 22
            write_cell(ws, 4, col, str(base_year + period) if base_year else f"Y{period}", "header")
        for row, (label, key) in enumerate(rows, 5):
            write_cell(ws, row, 2, label, "label")
            values = [base_values.get(key)] + [
                _series_value(base_scn.get(key) or (fcff if key == "fcff" else {}), p) for p in periods]
            for col, value in enumerate(values, 3):
                tax = key == "tax_rate"
                write_cell(ws, row, col, value if tax or value is None else _val(m, value),
                           "historical" if col == 3 else "formula",
                           number_format=FMT_PCT_2 if tax else FMT_NUM_2)
        write_cell(ws, 6 + len(rows), 2, f"模型计算快照. 单位: {m.currency} {m.unit}", "note")
        ws.freeze_panes = "D5"

    def dcf(self):
        ws = self.wb.create_sheet("DCF")
        set_widths(ws, {1: 4, 2: 40, 3: 24, 4: 24, 5: 24})
        m = self.model
        base = m.dcf_result.get(m.scenario) or {}
        write_cell(ws, 2, 2, f"DCF 估值 ({m.scenario.title()}) - {m.currency} {m.unit}", "title")
        if not base:
            write_cell(ws, 4, 2, (m.dcf_result.get("scenario_errors") or {}).get(m.scenario, "Scenario unavailable"), "note")
            return
        values = (m.scenario_series.get(m.scenario) or {}).get("fcff") or base.get("fcff_series") or {}
        periods = _series_years(values)
        wacc, growth = base["wacc"], base["terminal_growth"]
        if wacc <= 0 or not -1 < growth < wacc or not periods:
            raise ValueError("Invalid DCF rates or missing forecast; export cannot substitute assumptions")
        convention = m.dcf_result.get("discount_convention", "mid_year")
        cashflows = [_series_value(values, p) for p in periods]
        calculated = compute_enterprise_value(cashflows, wacc, growth, convention)
        base_year = _base_fiscal_year(m)
        for col, label in enumerate(["年度", "FCF", "折现因子", "PV(FCF)"], 2):
            write_cell(ws, 4, col, label, "header")
        for row, (period, cashflow, pv) in enumerate(zip(periods, cashflows, calculated["pv_fcffs"]), 5):
            t = period - (0.5 if convention == "mid_year" else 0)
            write_cell(ws, row, 2, str(base_year + period) if base_year else f"Y{period}", "label")
            write_cell(ws, row, 3, _val(m, cashflow), "formula", number_format=FMT_NUM_2)
            write_cell(ws, row, 4, (1 + wacc) ** -t, "formula", number_format="0.000000")
            write_cell(ws, row, 5, _val(m, pv), "formula", number_format=FMT_NUM_2)
        row = 5 + len(periods)
        write_cell(ws, row, 2, "PV of FCFF (sum)", "label")
        write_cell(ws, row, 5, _val(m, calculated["sum_pv_fcff"]), "result", number_format=FMT_NUM_2)
        details = [
            ("WACC", wacc, FMT_PCT_2), ("终值增长率 (g)", growth, FMT_PCT_2),
            ("折现方式", convention, None),
            ("终值 Terminal Value", _val(m, calculated["terminal_value"]), FMT_NUM_2),
            ("PV(TV)", _val(m, calculated["pv_terminal_value"]), FMT_NUM_2),
        ]
        holding = m.dcf_result.get("model_type") == "HOLDING"
        a = m.assumptions
        if holding:
            details.append(("Portfolio Value", _val(m, a["portfolio_value"]), FMT_NUM_2))
        details.append(("企业价值 (EV)", _val(m, base["ev"]), FMT_NUM_2))
        if holding:
            details.append(("Holding Discount", a["holding_discount"], FMT_PCT_2))
        else:
            details += [(label, _val(m, a.get(key, 0.0)), FMT_NUM_2)
                        for label, key in [("Cash", "cash"), ("Investments", "investments"),
                                           ("Debt", "debt"), ("Minority Interest", "minority_interest")]]
        details += [("股权价值 (Equity)", _val(m, base["equity_value"]), FMT_NUM_2),
                    ("Diluted Shares (raw)", a.get("diluted_shares"), FMT_NUM),
                    (f"内在价值/股 ({m.currency})", base["intrinsic_per_share"], FMT_NUM_2)]
        if base.get("upside") is not None:
            details.append(("上行空间", base["upside"] / 100, FMT_PCT_2))
        for row, (label, value, fmt) in enumerate(details, row + 1):
            write_cell(ws, row, 2, label, "label")
            write_cell(ws, row, 3, value, "formula" if fmt else "text", number_format=fmt)

    def wacc_sheet(self):
        ws = self.wb.create_sheet("WACC")
        set_widths(ws, {1: 4, 2: 36, 3: 22})
        m = self.model
        r = 2
        write_cell(ws, r, 2, "加权平均资本成本 (WACC)", "title")
        r += 2
        detail = m.dcf_result.get("wacc_detail") or {}
        if not detail:
            detail = m.assumptions.get("wacc_detail") or {}
        detail = dict(detail)
        for display, original in {"equity_risk_premium": "erp", "cost_of_debt": "pre_tax_cost_of_debt",
                                  "cost_of_debt_after_tax": "after_tax_cost_of_debt",
                                  "weight_equity": "equity_weight", "weight_debt": "debt_weight"}.items():
            if display not in detail:
                detail[display] = detail.get(original)

        rows = [
            ("无风险利率 (Rf)", "risk_free_rate", FMT_PCT_2),
            ("Beta (β)", "beta", FMT_NUM_2),
            ("股权风险溢价 (ERP)", "equity_risk_premium", FMT_PCT_2),
            ("股权成本 (Ke)", "cost_of_equity", FMT_PCT_2),
            ("债务成本 (Kd)", "cost_of_debt", FMT_PCT_2),
            ("税率 (T)", "tax_rate", FMT_PCT_2),
            ("税后债务成本", "cost_of_debt_after_tax", FMT_PCT_2),
            ("股权权重", "weight_equity", FMT_PCT_2),
            ("债务权重", "weight_debt", FMT_PCT_2),
            ("WACC", "wacc", FMT_PCT_2),
        ]
        for label, key, fmt in rows:
            write_cell(ws, r, 2, label, "label")
            v = detail.get(key)
            if v is not None:
                write_cell(ws, r, 3, v, "formula", number_format=fmt)
            else:
                write_cell(ws, r, 3, None, "formula")
            r += 1
        r += 1
        mode = detail.get("mode", m.assumptions.get("wacc_mode"))
        write_cell(ws, r, 2, "WACC 模式", "label")
        write_cell(ws, r, 3, ("手动 Manual" if mode in (1, "manual") else "输入 Input" if mode == "input" else "自动 Auto"), "text")
        r += 1
        notes = detail.get("notes") or detail.get("note")
        if notes:
            write_cell(ws, r, 2, "说明", "label")
            write_cell(ws, r, 3, notes, "note")

    # ------------------------------------------------------------------
    # 8. Sensitivity
    # ------------------------------------------------------------------
    def sensitivity(self):
        ws = self.wb.create_sheet("Sensitivity")
        m = self.model
        sens = m.sensitivity or {}
        x_values = sens.get("x_values") or []
        y_values = sens.get("y_values") or []
        grid = sens.get("grid") or []
        x_axis = sens.get("x_axis", "wacc")
        y_axis = sens.get("y_axis", "terminal_growth")

        r = 2
        write_cell(ws, r, 1, "", "header")
        write_cell(ws, r, 2, f"敏感性分析 ({y_axis} 行 × {x_axis} 列)", "title")
        r += 1
        # 表头 x 轴
        write_cell(ws, r, 2, f"\\  {y_axis}  ↓  {x_axis}  →", "header")
        for c, xv in enumerate(x_values):
            write_cell(ws, r, 3 + c, xv, "header", number_format=FMT_PCT_2)
        r += 1
        for ri, yv in enumerate(y_values):
            write_cell(ws, r, 2, yv, "header", number_format=FMT_PCT_2)
            row = grid[ri] if ri < len(grid) else []
            for c, cell in enumerate(row):
                if c < len(x_values):
                    write_cell(ws, r, 3 + c, cell, "formula", number_format=FMT_NUM_2)
            r += 1
        # 列宽
        set_widths(ws, {1: 4, 2: 24})
        for c in range(3, 3 + len(x_values)):
            ws.column_dimensions[get_column_letter(c)].width = 14

    # ------------------------------------------------------------------
    # 9. Bull/Base/Bear
    # ------------------------------------------------------------------
    def scenarios(self):
        ws = self.wb.create_sheet("Scenarios")
        set_widths(ws, {1: 4, 2: 34, 3: 22, 4: 22, 5: 22})
        m = self.model
        r = 2
        write_cell(ws, r, 2, "三情景对比 (Bull / Base / Bear)", "title")
        r += 2
        write_cell(ws, r, 2, "指标", "header")
        for c, name in enumerate(["Base", "Bull", "Bear"], start=3):
            write_cell(ws, r, c, name, "header")
        r += 1
        keys = [
            ("intrinsic_per_share", "内在价值/股", FMT_NUM_2),
            ("ev", "EV", FMT_NUM),
            ("equity_value", "股权价值", FMT_NUM),
            ("terminal_value", "终值", FMT_NUM),
            ("wacc", "WACC", FMT_PCT_2),
            ("terminal_growth", "终值增长率", FMT_PCT_2),
            ("upside", "上行空间", FMT_PCT_2),
        ]
        for key, label, fmt in keys:
            write_cell(ws, r, 2, label, "label")
            for c, name in enumerate(["base", "bull", "bear"], start=3):
                res = m.dcf_result.get(name) or {}
                v = res.get(key)
                if v is not None and key in {"ev", "equity_value", "terminal_value"}:
                    v = _val(m, v)
                elif v is not None and key == "upside":
                    v /= 100
                write_cell(ws, r, c, v, "formula", number_format=fmt)
            r += 1
        # 概率
        pw = (m.dcf_result.get("probability_weighting") or {}) if m.dcf_result else {}
        probs = pw.get("probabilities") or {}
        write_cell(ws, r, 2, "情景概率", "label")
        for c, name in enumerate(["base", "bull", "bear"], start=3):
            v = probs.get(name)
            write_cell(ws, r, c, v if v is not None else None, "input", number_format=FMT_PCT_2)
        r += 1
        weighted = m.dcf_result.get("probability_weighted_intrinsic")
        if weighted is not None:
            write_cell(ws, r, 2, "概率加权内在价值/股", "label")
            write_cell(ws, r, 3, weighted, "result", number_format=FMT_NUM_2)
        for name, error in (m.dcf_result.get("scenario_errors") or {}).items():
            r += 1
            write_cell(ws, r, 2, f"{name}: {error}", "note")

    # ------------------------------------------------------------------
    # 10. Valuation
    # ------------------------------------------------------------------
    def valuation(self):
        ws = self.wb.create_sheet("Valuation")
        set_widths(ws, {1: 4, 2: 40, 3: 22, 4: 22, 5: 40})
        m = self.model
        cc = m.cross_check or {}
        r = 2
        write_cell(ws, r, 2, "估值交叉验证 (Valuation Cross Check)", "title")
        r += 2
        write_cell(ws, r, 2, "方法", "header")
        write_cell(ws, r, 3, "隐含价/股", "header")
        write_cell(ws, r, 4, "上行空间", "header")
        write_cell(ws, r, 5, "备注", "header")
        r += 1
        methods = cc.get("methods") or []
        if not methods and cc.get("message"):
            write_cell(ws, r, 5, cc["message"], "note")
        for meth in methods:
            if isinstance(meth, dict):
                write_cell(ws, r, 2, meth.get("label", meth.get("method", "")), "label")
                write_cell(ws, r, 3, meth.get("implied_price"), "formula", number_format=FMT_NUM_2)
                write_cell(ws, r, 4, meth.get("upside"), "formula", number_format=FMT_PCT_2)
                write_cell(ws, r, 5, meth.get("note", ""), "text")
                r += 1
        med = cc.get("median_implied_price")
        if med is not None:
            write_cell(ws, r, 2, "中位数隐含价", "label")
            write_cell(ws, r, 3, round(float(med), 2), "result", number_format=FMT_NUM_2)
            r += 1
        cons = cc.get("consensus_implied_price")
        if cons is not None:
            write_cell(ws, r, 2, "均值隐含价", "label")
            write_cell(ws, r, 3, round(float(cons), 2), "result", number_format=FMT_NUM_2)
            r += 1
        price = cc.get("current_price")
        if price is not None:
            write_cell(ws, r, 2, "当前价", "label")
            write_cell(ws, r, 3, round(float(price), 2), "external", number_format=FMT_NUM_2)

    # ------------------------------------------------------------------
    # 11. Market Data
    # ------------------------------------------------------------------
    def market_data(self):
        ws = self.wb.create_sheet("Market Data")
        set_widths(ws, {1: 4, 2: 36, 3: 22, 4: 40})
        m = self.model
        market = m.market or {}
        r = 2
        write_cell(ws, r, 2, "市场数据 (Market Data)", "title")
        r += 2
        rows = [
            ("股价", "price", FMT_NUM_2),
            ("市值 (Market Cap)", "market_cap", FMT_NUM),
            ("企业价值 (EV)", "ev", FMT_NUM),
            ("PE (TTM)", "pe_ratio", FMT_NUM_2),
            ("Forward PE", "forward_pe", FMT_NUM_2),
            ("EV/EBITDA", "ev_ebitda", FMT_NUM_2),
            ("PS", "ps_ratio", FMT_NUM_2),
            ("EV/Sales", "ev_sales", FMT_NUM_2),
            ("FCF Yield", "fcf_yield", FMT_PCT_2),
            ("Beta", "beta", FMT_NUM_2),
            ("流通股本 (raw shares)", "shares_outstanding", FMT_NUM),
        ]
        for label, key, fmt in rows:
            write_cell(ws, r, 2, label, "label")
            v = market.get(key)
            if v is not None:
                val = float(v)
                # 市值/EV 等大额转单位
                if key in ("market_cap", "ev"):
                    val = _val(m, v)
                    fmt = FMT_NUM
                write_cell(ws, r, 3, val, "external", number_format=fmt)
            else:
                write_cell(ws, r, 3, None, "external")
            r += 1
        r += 1
        write_cell(ws, r, 2, "演示标记", "label")
        write_cell(ws, r, 3, ("是 (Demo)" if market.get("is_mock") else "否"), "external")
        for key in ("currency", "source", "as_of"):
            r += 1
            write_cell(ws, r, 2, key, "label")
            write_cell(ws, r, 3, market.get(key), "text")

    # ------------------------------------------------------------------
    # 12. Stock News
    # ------------------------------------------------------------------
    def stock_news(self):
        ws = self.wb.create_sheet("Stock News")
        set_widths(ws, {1: 4, 2: 48, 3: 76, 4: 25, 5: 25, 6: 22, 7: 60})
        news = self.model.stock_news or {}
        write_cell(ws, 2, 2, f"{self.model.ticker} 股票新闻 (Stock News)", "title")
        write_cell(ws, 3, 2, "获取时间 (UTC)", "label")
        write_cell(ws, 3, 3, news.get("retrieved_at"), "text")
        write_cell(ws, 4, 2, "缓存状态", "label")
        write_cell(ws, 4, 3, "stale" if news.get("stale") else "current" if news.get("data_available") else "unavailable", "text")
        write_cell(ws, 5, 2, news.get("message"), "note")
        for col, label in enumerate(["标题", "摘要", "来源", "发布时间 (UTC)", "摘要依据", "原文链接"], 2):
            write_cell(ws, 7, col, label, "header")
        articles = news.get("articles") or []
        for row, article in enumerate(articles, 8):
            stamp = article.get("published_at")
            if stamp:
                try:
                    stamp = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                    stamp = stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp
                    stamp = stamp.astimezone(timezone.utc).replace(tzinfo=None)
                except (ValueError, TypeError):
                    pass
            values = [article.get("title"), article.get("summary"), article.get("source"),
                      stamp, article.get("summary_basis"), article.get("url")]
            for col, value in enumerate(values, 2):
                cell = write_cell(ws, row, col, value, "text")
                if isinstance(value, str):
                    # Remote headlines and excerpts are data, never formulas.
                    cell.data_type = "s"
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                if col == 5 and isinstance(value, datetime):
                    cell.number_format = "yyyy-mm-dd hh:mm"
                if col == 7 and isinstance(value, str):
                    parts = urlsplit(value)
                    if parts.scheme in {"https", "http"} and parts.hostname and not parts.username:
                        cell.hyperlink = value
            lines = max(math.ceil(len(str(values[0] or "")) / 32),
                        math.ceil(len(str(values[1] or "")) / 48), 2)
            ws.row_dimensions[row].height = min(409, max(45, lines * 16))
        if not articles:
            write_cell(ws, 8, 2, "暂无可用新闻；未使用 X 或演示新闻替代。", "note")
        ws.freeze_panes = "B8"
        ws.auto_filter.ref = f"B7:G{max(7, 7 + len(articles))}"

    def sources(self):
        ws = self.wb.create_sheet("Sources")
        set_widths(ws, {1: 4, 2: 34, 3: 24, 4: 60})
        m = self.model
        r = 2
        write_cell(ws, r, 2, "资料来源 (Data Sources)", "title")
        r += 2
        write_cell(ws, r, 2, "数据类别", "header")
        write_cell(ws, r, 3, "来源", "header")
        write_cell(ws, r, 4, "说明", "header")
        r += 1
        srcs = m.sources or []
        if not srcs:
            # 依据是否 demo 生成默认
            rows = [
                ("公司信息", "Company Provider", "Mock/Demo" if self._is_demo() else "外部数据源"),
                ("财务数据", "Financial Provider", "Mock/Demo" if self._is_demo() else "外部数据源"),
                ("市场数据", "Market Provider", "Mock/Demo" if self._is_demo() else "外部数据源"),
                ("Stock News", "stock_news_service", "新闻来源与时间见 Stock News"),
            ]
            for a, b, c in rows:
                write_cell(ws, r, 2, a, "label")
                write_cell(ws, r, 3, b, "text")
                write_cell(ws, r, 4, c, "external")
                r += 1
        else:
            for s in srcs:
                if isinstance(s, dict):
                    write_cell(ws, r, 2, s.get("category", s.get("type", "")), "label")
                    write_cell(ws, r, 3, s.get("source", s.get("provider", "")), "text")
                    write_cell(ws, r, 4, s.get("note", s.get("description", "")), "external")
                    r += 1
        r += 1
        write_cell(ws, r, 2, "生成时间", "label")
        write_cell(ws, r, 3, m.generated_at or "", "external")


def build_workbook(model: ExcelModel) -> Workbook:
    """构建 13-sheet 工作簿。"""
    return SheetBuilder(model).build()
