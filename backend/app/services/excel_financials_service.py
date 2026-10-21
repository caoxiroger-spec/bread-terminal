"""Read historical statements from the active user workbook, without recalculation."""
from __future__ import annotations

import re
import threading
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from typing import Any, Optional
from zipfile import BadZipFile

from openpyxl import load_workbook

from app.services.excel_model_service import load_model

_CACHE: dict[str, tuple[tuple, dict[str, Any]]] = {}
_LOCK = threading.Lock()
_SHEETS = {
    "income": ("\u5229\u6da6\u8868", "Income", "Income Statement"),
    "balance": ("\u8d44\u4ea7\u8d1f\u503a\u8868", "Balance", "Balance Sheet"),
    "cashflow": ("\u73b0\u91d1\u6d41\u91cf\u8868", "Cashflow", "Cash Flow"),
}
_META_KEYS = {"period", "fiscal_year", "is_actual", "statement_type", "currency", "unit"}


def _number(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return number if isfinite(number) else None


def has_financial_values(financials: dict[str, Any]) -> bool:
    data = financials.get("data") or {}
    return isinstance(data, dict) and any(
        isinstance(row, dict) and bool(row.get("period")) and any(
            _number(value) is not None for key, value in row.items() if key not in _META_KEYS
        )
        for statement in _SHEETS
        for row in (data.get(statement) or [])
    )


def _period(value: Any) -> Optional[tuple[str, int, bool]]:
    text = str(value or "").strip()
    match = re.fullmatch(r"(?:FY\s*)?(\d{4}|\d{2})\s*([AEF]?)", text, re.I)
    if not match:
        return None
    year = int(match[1])
    if year < 100:
        year += 2000
    if not 1900 <= year <= 2199:
        return None
    return text, year, match[2].upper() not in {"E", "F"}


def _unit(heading: str, model: dict[str, Any]) -> tuple[str, str]:
    declared = re.search(r"(?:\u5355\u4f4d|units?)\s*[:\uff1a]\s*([^);\uff09\uff1b]+)", heading, re.I)
    unit = declared[1].strip() if declared else model.get("unit_label")
    currency = model.get("currency")
    if "\u4eba\u6c11\u5e01" in heading or re.search(r"\bCNY\b", heading, re.I):
        declared_currency = "CNY"
    elif "\u7f8e\u5143" in heading or re.search(r"\bUSD\b", heading, re.I):
        declared_currency = "USD"
    else:
        declared_currency = None
    if currency and declared_currency and currency != declared_currency:
        raise ValueError("Statement currency conflicts with the workbook currency")
    currency = declared_currency or currency
    if not unit or not currency:
        raise ValueError("Statement unit or currency is not declared in the workbook")
    return str(unit), str(currency)


def _read_statement(ws: Any, cached_ws: Any, model: dict[str, Any]) -> tuple[list, dict]:
    cells = list(ws.iter_rows())
    cached = list(cached_ws.iter_rows(values_only=True))
    header_row, periods = None, {}
    for row_index, row in enumerate(cells[:10]):
        # Periods belong to a labeled header, not a row of coincidentally year-sized amounts.
        label = str(row[0].value or "").strip().lower()
        if label not in {"\u8d22\u5e74", "\u9879\u76ee", "\u6307\u6807", "metric", "item", "period", "year", "fiscal year"}:
            continue
        candidate = {index: period for index, cell in enumerate(row[1:], 1) if (period := _period(cell.value))}
        if candidate:
            header_row, periods = row_index, candidate
            break
    if header_row is None:
        raise ValueError(f"No supported period header in {ws.title}")
    heading = str(cells[0][0].value or "")
    unit, currency = _unit(heading, model)
    actuals = {col: {"period": period, "fiscal_year": year, "is_actual": True}
               for col, (period, year, actual) in periods.items() if actual}
    fields, missing_formulas, field_rows = {}, {}, {}
    for row_index, row in enumerate(cells[header_row + 1:], header_row + 1):
        label = str(row[0].value or "").strip()
        if not label or label.lower().startswith(("\u6ce8", "note", "\u2014", "\u2500", "---")):
            continue
        if label in _META_KEYS:
            continue
        if label in fields:
            label = f"{label} [row {row_index + 1}]"
        formats = [row[col].number_format or "" for col in periods]
        field_unit = "percent" if any("%" in fmt for fmt in formats) else (
            f"{currency}/share" if "EPS" in label.upper() else unit
        )
        fields[label], field_rows[label] = field_unit, row_index + 1
        for col, record in actuals.items():
            cell = row[col]
            value = cached[row_index][col] if cell.data_type == "f" else cell.value
            record[label] = _number(value)
            if cell.data_type == "f" and record[label] is None:
                missing_formulas.setdefault(record["period"], {})[label] = cell.coordinate
    # Retain empty cells/periods in a partially populated statement, but not an empty table.
    records = list(actuals.values())
    available = has_financial_values({"data": {"income": records}})
    return (records if available else []), {
        "sheet": ws.title, "heading": heading, "unit": unit, "currency": currency,
        "field_units": fields, "field_rows": field_rows,
        "period_columns": {period: col + 1 for col, (period, _, actual) in periods.items() if actual},
        "excluded_forecast_periods": [period for period, _, actual in periods.values() if not actual],
        "missing_formula_cells": missing_formulas, "data_available": available,
    }


def load_financials(ticker: str, force_refresh: bool = False) -> Optional[dict[str, Any]]:
    """Return workbook history before any provider TTL cache; never save the workbook."""
    symbol = ticker.strip().upper()
    if symbol in {"BRK", "BRK_B", "BRK-B"}:
        symbol = "BRK.B"
    model = load_model(symbol)
    if not model or not model.get("workbook_path"):
        return None
    path = Path(model["workbook_path"])
    try:
        stat = path.stat()
        stamp = (str(path.resolve()), stat.st_mtime_ns, stat.st_size, model.get("currency"), model.get("unit_label"))
        with _LOCK:
            hit = _CACHE.get(symbol)
            if hit and hit[0] == stamp and not force_refresh:
                return deepcopy(hit[1])
        data, statements, warnings = {}, {}, []
        # Formula and cached-value views are separate; no formula evaluation or zero fallback.
        with closing(load_workbook(path, read_only=True, data_only=False)) as formulas, \
                closing(load_workbook(path, read_only=True, data_only=True)) as values:
            names = {name.casefold(): name for name in formulas.sheetnames}
            for statement, aliases in _SHEETS.items():
                name = next((names[alias.casefold()] for alias in aliases if alias.casefold() in names), None)
                data[statement] = []
                if not name:
                    warnings.append(f"Missing {statement} worksheet")
                    continue
                try:
                    data[statement], statements[statement] = _read_statement(formulas[name], values[name], model)
                except ValueError as exc:
                    warnings.append(str(exc))
        after = path.stat()
        if (after.st_mtime_ns, after.st_size) != (stat.st_mtime_ns, stat.st_size):
            raise ValueError("Workbook changed during the read; retry the request")
        units = {meta["unit"] for meta in statements.values()}
        currencies = {meta["currency"] for meta in statements.values()}
        modified = datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()
        source = {
            "provider": "excel_workbook", "source_type": "user_workbook",
            "workbook_name": path.name, "workbook_path": str(path),
            "last_modified": modified, "workbook_mtime_ns": stat.st_mtime_ns,
            "is_actual": True, "is_live": False, "independently_verified": False,
            "period_basis": "Workbook historical headers; E/F forecast columns excluded",
            "formula_policy": "Saved cached values only; missing/error results remain null",
            "warning": "User workbook history, not live SEC data. Historical labels do not independently verify the workbook inputs.",
            "statements": statements, "warnings": warnings,
        }
        result = {
            "ticker": symbol, "data": data, "source": source,
            "currency": next(iter(currencies)) if len(currencies) == 1 else model.get("currency"),
            "unit": next(iter(units)) if len(units) == 1 else "mixed",
            "is_demo": False, "last_updated": modified,
        }
        result["data_available"] = has_financial_values(result)
        if not result["data_available"]:
            result["error"] = "No numeric historical financial data in the workbook. " + "; ".join(warnings)
        with _LOCK:
            _CACHE[symbol] = (stamp, deepcopy(result))
        return result
    except (OSError, ValueError, KeyError, BadZipFile) as exc:
        return {"ticker": symbol, "data_available": False, "error": f"Workbook financials unavailable: {exc}"}
