"""核心持仓汇总:由各原始工作簿的 Workbench 计算结果生成,替代手工维护的 `DCF_估值模型_核心持仓.xlsx`。

每一行都来自 workbook_workspace.calculate(),即工作簿自身公式;不混入引擎近似值、
不输出加仓/减仓建议。引擎无法复现的模型(engine_available=False)同样列出,因为
Workbench 不依赖引擎。
"""
from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from app.services import excel_model_service
from app.services import workbook_workspace as workspace

CASES = ("bear", "base", "bull")
RATING_RULES = ((0.15, "低估"), (-0.10, "合理"), (None, "高估"))
COLUMNS = (
    "股票", "名称", "币种", "单位", "模型股价", "Bear", "Base", "Bull", "上行空间(Base)", "评级",
    "企业价值(Base)", "终值占EV", "WACC", "永续增长率", "Beta", "模型类型", "修订", "来源工作簿", "引擎口径", "备注",
)


def rating(upside: Optional[float]) -> Optional[str]:
    """与原工作簿 估值摘要!A26 的阈值一致:>15% 低估,-10%~15% 合理,否则高估。"""
    if upside is None:
        return None
    for threshold, label in RATING_RULES:
        if threshold is None or upside > threshold:
            return label
    return None


def _company_name(source: Dict[str, Any]) -> str:
    summary = workspace.role(source, "summary")
    title = str(source["cells"].get(f"{summary}!A1", {}).get("raw", ""))
    for separator in ("|", "—", "-"):
        if separator in title:
            return title.split(separator, 1)[0].strip()
    return title.strip()


def _labelled_value(source: Dict[str, Any], values: Dict[str, Any], sheet_marker: str, label_marker: str) -> Optional[float]:
    for cell in source["cells"].values():
        if sheet_marker in cell["sheet"] and cell["column"] == 2 and label_marker in cell["label"]:
            value = values.get(cell["key"])
            return value if isinstance(value, (int, float)) else None
    return None


def portfolio_rows() -> List[Dict[str, Any]]:
    rows = []
    for item in workspace.list_models():
        ticker = item["ticker"]
        model = excel_model_service.load_model(ticker) or {}
        assumptions = model.get("assumptions", {})
        row: Dict[str, Any] = {
            "ticker": ticker, "currency": item.get("currency") or model.get("currency"),
            "unit": model.get("unit_label"), "model_type": item.get("model_type") or model.get("model_type"),
            "workbook": item.get("workbook_name"), "beta": assumptions.get("beta"),
            "engine_available": bool(item.get("engine_available", model.get("available"))),
            "notes": list(item.get("warnings") or model.get("audit", {}).get("warnings", [])),
        }
        try:
            source = workspace.template(ticker)
            document = workspace.get_document(ticker)
            result = workspace.calculate(ticker, document["cases"])
        except (FileNotFoundError, ValueError, workspace.Conflict) as exc:
            row.update(error=str(exc), revision=None, name=None)
            rows.append(row)
            continue
        base = result["cases"]["base"]
        metrics = base["metrics"]
        row.update(
            name=_company_name(source), revision=document["revision"],
            price=metrics.get("model_price"), upside=metrics.get("upside"),
            enterprise_value=metrics.get("enterprise_value"), wacc=metrics.get("wacc"),
            terminal_growth=metrics.get("terminal_growth"),
            terminal_share=_labelled_value(source, base["values"], "DCF", "终值占EV"),
            rating=rating(metrics.get("upside")) if base["valid"] else None,
            valid=base["valid"], source_conflicts=document.get("source_conflicts", []),
        )
        for case in CASES:
            case_result = result["cases"][case]
            row[case] = case_result["metrics"].get("intrinsic") if case_result["valid"] else None
        if not base["valid"]:
            row["notes"].append("Base 情景公式未能完整计算:" + "; ".join(
                f"{err['cell']}: {err['error']}" for err in base["errors"]) if base["errors"] else "Base 情景存在未解析单元格")
        if document.get("source_conflicts"):
            row["notes"].append("原工作簿与已保存修订存在来源冲突")
        rows.append(row)
    return rows


def build_portfolio() -> bytes:
    rows = portfolio_rows()
    generated = datetime.now(timezone.utc)
    wb = Workbook()
    ws = wb.active
    ws.title = "估值汇总"
    ws["A1"] = "核心持仓 DCF 估值汇总(由各原始工作簿公式计算,Bread-terminal 自动生成)"
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = f"生成时间 {generated.isoformat(timespec='seconds')};各行为对应股票已保存修订的三情景结果,模型股价为工作簿内记录的价格,非实时行情。"
    header_fill = PatternFill("solid", fgColor="1F4E78")
    for col, label in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=4, column=col, value=label)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
    percent, money = "0.0%", "#,##0.00"
    for index, row in enumerate(rows, start=5):
        values = [
            row["ticker"], row.get("name"), row.get("currency"), row.get("unit"), row.get("price"),
            row.get("bear"), row.get("base"), row.get("bull"), row.get("upside"), row.get("rating"),
            row.get("enterprise_value"), row.get("terminal_share"), row.get("wacc"), row.get("terminal_growth"),
            row.get("beta"), row.get("model_type"), row.get("revision"), row.get("workbook"),
            "一致" if row["engine_available"] else "仅工作簿公式(引擎不复现)",
            "; ".join(row.get("notes", [])) + (f" 错误:{row['error']}" if row.get("error") else ""),
        ]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=index, column=col, value=value)
            if col in (9, 12, 13, 14):
                cell.number_format = percent
            elif col in (5, 6, 7, 8, 11):
                cell.number_format = money
    for col, label in enumerate(COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(col)].width = max(10, min(48, len(label) * 2 + 4))
    ws.freeze_panes = "B5"

    notes = wb.create_sheet("说明")
    lines = [
        "数据来源:每只股票的原始 DCF 工作簿(见「来源工作簿」列)及 Bread-terminal 中已保存的修订;数值由工作簿自身公式计算。",
        "评级阈值与原工作簿一致:Base 上行空间 > 15% 为低估,-10% ~ 15% 为合理,否则为高估。只描述估值相对位置,不构成投资建议。",
        "「引擎口径」为「一致」表示公司页的 DCF 引擎能复现该工作簿;「仅工作簿公式」表示该模型的现金流链(如 A 股模板)只在模型工作台按原公式计算。",
        "模型股价为工作簿记录的价格,更新日期见各工作簿摘要页;汇总不替代实时行情。",
        "PDD 等人民币模型的每股价值为模型币种;与美元报价比较需使用汇率,汇总表不做换算。",
    ]
    for index, line in enumerate(lines, start=1):
        notes.cell(row=index, column=1, value=line)
    notes.column_dimensions["A"].width = 120
    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()
