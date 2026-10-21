"""公式审计模块:对 DCF 估值工作簿执行四项一致性检查。

审计项(见 TECHNICAL_DESIGN §7.6):
    1. Formula Check    — 关键指标公式/数据完整性
    2. Balance Check    — 资产负债表平衡 (资产 = 负债 + 权益)
    3. DCF Check        — DCF 逻辑自洽 (PV/终值/EV 桥接)
    4. Sensitivity Check— 敏感性网格合理性
"""
from __future__ import annotations

from math import isclose, isfinite
from typing import Any, Dict, List

from app.dcf.engine import compute_enterprise_value

from app.excel.models import ExcelModel, safe_num


class AuditItem:
    __slots__ = ("check", "status", "message", "details")

    def __init__(self, check: str, status: str, message: str, details: str = ""):
        self.check = check
        self.status = status  # pass | warn | fail | info
        self.message = message
        self.details = details

    def to_dict(self) -> Dict[str, str]:
        return {
            "check": self.check,
            "status": self.status,
            "message": self.message,
            "details": self.details,
        }


def run_audit(model: ExcelModel) -> Dict[str, Any]:
    """执行全部四项审计,返回 {items: [...], summary: {pass,warn,fail}}"""
    items: List[AuditItem] = []
    items += _formula_check(model)
    items += _balance_check(model)
    items += _dcf_check(model)
    items += _sensitivity_check(model)

    summary = {"pass": 0, "warn": 0, "fail": 0, "info": 0}
    for it in items:
        summary[it.status] = summary.get(it.status, 0) + 1

    return {"items": [it.to_dict() for it in items], "summary": summary}


# ----------------------------------------------------------------------
# 1. Formula Check
# ----------------------------------------------------------------------
def _formula_check(model: ExcelModel) -> List[AuditItem]:
    items = []
    a = model.assumptions or {}
    base = model.dcf_result.get("base") or {}

    # 关键假设存在性
    required = {
        "wacc": "WACC",
        "terminal_growth": "终值增长率",
        "forecast_years": "预测年限",
    }
    for key, label in required.items():
        v = a.get(key)
        if key == "wacc":
            v = v if v is not None else base.get("wacc")
        if v is None:
            items.append(AuditItem("Formula", "warn", f"{label} 缺失", "无法核对有效输入"))
        elif not isfinite(float(v)) or (key == "wacc" and float(v) <= 0) or (key == "terminal_growth" and float(v) <= -1):
            items.append(AuditItem("Formula", "fail", f"{label} 无效", f"value={v}"))

    # 预测系列非空
    fcff = base.get("fcff_series") or {}
    if not fcff:
        items.append(AuditItem("Formula", "warn", "FCFF 预测系列为空", "无法进行 DCF 折现"))
    else:
        # 检查是否存在异常突刺(>3x 首年)
        vals = [safe_num(fcff[k]) for k in fcff if str(k).removeprefix("y").isdigit() and safe_num(fcff[k]) > 0]
        if vals:
            first = vals[0]
            spikes = [v for v in vals[1:] if v > first * 3.0]
            if spikes:
                items.append(AuditItem(
                    "Formula", "warn", "FCFF 预测存在异常突刺",
                    f"首年={first:.0f}, 异常值={[round(s,0) for s in spikes][:3]}"))

    # 若未发现异常,给出通过项
    if not items:
        items.append(AuditItem("Formula", "pass", "关键假设完整,FCFF 预测系列存在",
                               f"WACC={a.get('wacc') or base.get('wacc')}, forecast_years={a.get('forecast_years')}"))
    return items


# ----------------------------------------------------------------------
# 2. Balance Check
# ----------------------------------------------------------------------
def _balance_check(model: ExcelModel) -> List[AuditItem]:
    items = []
    # 从历史财务中找 balance sheet 行
    bal = None
    for f in model.financials or []:
        data = f.get("data") or f
        if data.get("total_assets") is not None and data.get("total_equity") is not None:
            bal = data
            break
    if bal is None:
        items.append(AuditItem("Balance", "info", "无资产负债表数据,跳过平衡检查", "依赖 balance 数据行"))
        return items

    ta = safe_num(bal.get("total_assets"))
    te = safe_num(bal.get("total_equity"))
    tl = safe_num(bal.get("total_liabilities"))
    if tl <= 0:
        # 无完整负债口径:用 权益 + 债务近似,若差异过大仅告警(数据可能不完整)
        debt = safe_num(bal.get("total_debt"))
        tl = te + debt
        diff = ta - tl
        tolerance = max(ta, tl, 1.0) * 0.10  # 10%,partial 数据放宽
        if abs(diff) <= tolerance:
            items.append(AuditItem("Balance", "pass", "资产负债表基本平衡 (资产≈负债+权益, 简化口径)",
                                   f"总资产={ta:.0f}, 负债+权益={tl:.0f}, 差异={diff:.0f}"))
        else:
            items.append(AuditItem("Balance", "warn",
                                   "资产负债表不平衡(可能缺负债明细)",
                                   f"总资产={ta:.0f}, 负债+权益={tl:.0f}, 差异={diff:.0f}"))
        return items

    tl += te
    diff = ta - tl
    tolerance = max(ta, tl, 1.0) * 0.05  # 5%
    if abs(diff) <= tolerance:
        items.append(AuditItem("Balance", "pass", "资产负债表平衡 (资产≈负债+权益)",
                               f"总资产={ta:.0f}, 负债+权益={tl:.0f}, 差异={diff:.0f}"))
    else:
        items.append(AuditItem("Balance", "fail", "资产负债表不平衡",
                               f"总资产={ta:.0f}, 负债+权益={tl:.0f}, 差异={diff:.0f}"))
    return items


# ----------------------------------------------------------------------
# 3. DCF Check
# ----------------------------------------------------------------------
def _dcf_check(model: ExcelModel) -> List[AuditItem]:
    items = []
    a = model.assumptions
    for name in ("base", "bull", "bear"):
        result = model.dcf_result.get(name) or {}
        if not result:
            error = (model.dcf_result.get("scenario_errors") or {}).get(name)
            if error:
                items.append(AuditItem("DCF", "warn", f"{name}: {error}"))
            continue
        wacc, growth = result.get("wacc"), result.get("terminal_growth")
        if name == "base":
            wacc = a.get("wacc", wacc)
            growth = a.get("terminal_growth", growth)
        if (wacc is None or growth is None or not isfinite(wacc) or not isfinite(growth)
                or wacc <= 0 or not -1 < growth < wacc):
            items.append(AuditItem("DCF", "fail", f"{name}: 永续增长参数无效", f"WACC={wacc}, g={growth}"))
            continue
        items.append(AuditItem("DCF", "pass", f"{name}: 终值增长率 < WACC,永续增长合理"))
        fcff = result.get("fcff_series") or {}
        if not fcff:
            continue
        values = [fcff[key] for key in sorted(fcff, key=lambda k: int(str(k).removeprefix("y")))]
        forecast = (model.scenario_series.get(name) or {}).get("fcff") or {}
        if forecast:
            reported = [forecast[key] for key in sorted(forecast, key=lambda k: int(str(k).removeprefix("y")))]
            if len(values) != len(reported) or any(not isclose(x, y, rel_tol=1e-9, abs_tol=1e-6)
                                                   for x, y in zip(values, reported)):
                items.append(AuditItem("DCF", "fail", f"{name}: Forecast FCFF differs from DCF"))
        calc = compute_enterprise_value(values, wacc, growth,
                                        model.dcf_result.get("discount_convention", "mid_year"))
        ev = calc["enterprise_value"]
        if model.dcf_result.get("model_type") == "HOLDING":
            ev += a.get("portfolio_value", 0)
            equity = ev * (1 - a.get("holding_discount", 0))
        else:
            equity = ev + a.get("cash", 0) + a.get("investments", 0) - a.get("debt", 0) - a.get("minority_interest", 0)
        expected = {"ev": ev, "equity_value": equity, "terminal_value": calc["terminal_value"]}
        shares = a.get("diluted_shares")
        if shares is not None and shares > 0:
            expected["intrinsic_per_share"] = equity / shares
        for key, value in expected.items():
            actual = result.get(key)
            ok = actual is not None and isfinite(actual) and isclose(actual, value, rel_tol=1e-9, abs_tol=1e-6)
            items.append(AuditItem("DCF", "pass" if ok else "fail", f"{name}: {key} reconciliation",
                                   f"expected={value}, actual={actual}"))
        price, upside = model.market.get("price"), result.get("upside")
        if price is not None and price > 0 and upside is not None:
            same_currency = model.market.get("currency") == model.currency
            expected_upside = (result["intrinsic_per_share"] / price - 1) * 100
            ok = same_currency and isclose(upside, expected_upside, rel_tol=1e-9, abs_tol=1e-6)
            items.append(AuditItem("DCF", "pass" if ok else "fail", f"{name}: price/currency reconciliation"))
    return items


def _sensitivity_check(model: ExcelModel) -> List[AuditItem]:
    items = []
    sens = model.sensitivity or {}
    grid = sens.get("grid") or []
    x_values = sens.get("x_values") or []
    y_values = sens.get("y_values") or []
    if not grid:
        items.append(AuditItem("Sensitivity", "info", "无敏感性网格数据", "跳过"))
        return items

    # 尺寸
    if len(grid) != len(y_values) or any(len(row) != len(x_values) for row in grid):
        items.append(AuditItem("Sensitivity", "fail", "敏感性网格尺寸与坐标不匹配",
                               f"grid={len(grid)}x{len(grid[0]) if grid else 0}, x={len(x_values)}, y={len(y_values)}"))
    else:
        items.append(AuditItem("Sensitivity", "pass", "敏感性网格尺寸正确",
                               f"{len(y_values)} 行 × {len(x_values)} 列"))

    # 单调性: 内在价值应随 WACC 递减(若 x_axis=wacc)
    if sens.get("x_axis") == "wacc" and len(x_values) > 1 and grid:
        # 取中间行检查
        mid = grid[len(grid) // 2]
        vals = [safe_num(v) for v in mid]
        decreasing = all(vals[i] >= vals[i + 1] for i in range(len(vals) - 1))
        if not decreasing and any(v > 0 for v in vals):
            items.append(AuditItem("Sensitivity", "warn", "内在价值未随 WACC 递减(非单调)",
                                   f"行={[round(v,1) for v in vals]}"))
        else:
            items.append(AuditItem("Sensitivity", "pass", "内在价值随 WACC 单调递减(合理)"))

    # 网格含负数/异常
    flat = [safe_num(v) for row in grid for v in row if v is not None]
    if flat and min(flat) < 0:
        items.append(AuditItem("Sensitivity", "warn", "敏感性网格存在负值", f"min={min(flat):.1f}"))
    return items
