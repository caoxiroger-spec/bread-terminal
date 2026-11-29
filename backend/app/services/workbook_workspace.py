"""Editable, versioned workspaces backed by the user's actual workbook formulas."""
from __future__ import annotations

import hashlib
import io
import math
import re
import threading
import time
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from weakref import WeakKeyDictionary
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import load_workbook
from sqlalchemy import insert, select, update

from app.config import settings
from app.database.base import Base
from app.database.session import engine
from app.models import workbook as workbook_models
from app.services import excel_model_service
from app.services.workbook_ratios import calculate_ratios
from app.utils import safe_xml

CASES = ("bear", "base", "bull")
CALCULATION_CACHE_LIMIT = 64
metadata = Base.metadata
documents = workbook_models.workbook_workspaces
history = workbook_models.workbook_workspace_history
registered = workbook_models.workbook_registry
_lock = threading.RLock()
_templates = {}
_ready = WeakKeyDictionary()
MODEL_STORAGE = settings.workbooks_dir()


class Conflict(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat()


_ROLE_NAMES = {"summary": (("估值摘要", "summary"), 0), "assumptions": (("估值假设",), 1), "income": (("利润表", "income"), 2)}


def _sheet_roles(sheetnames):
    """摘要 / 假设 / 利润表按表名定位;A 股模板多了"业绩预测"表,固定索引会错位。"""
    roles = {}
    for key, (names, index) in _ROLE_NAMES.items():
        match = next((title for title in sheetnames if any(name.lower() in title.lower() for name in names)), None)
        roles[key] = match if match is not None else (sheetnames[index] if index < len(sheetnames) else None)
    return roles


def role(source, key):
    return source.get("roles", _sheet_roles([sheet["name"] for sheet in source["sheets"]]))[key]


def canonical(ticker):
    ticker = excel_model_service._canonical_ticker(ticker)
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,15}", ticker):
        raise ValueError("Invalid ticker")
    return ticker


def _tables():
    with _lock:
        schema = frozenset(metadata.tables)
        if _ready.get(engine) != schema:
            metadata.create_all(engine)
            _ready[engine] = schema


def registration(ticker):
    _tables()
    with engine.connect() as connection:
        return connection.execute(select(registered.c.payload).where(registered.c.ticker == ticker)).scalar()


def list_models():
    models = excel_model_service.list_models()
    _tables()
    with engine.connect() as connection:
        extra = list(connection.execute(select(registered.c.payload)).scalars())
    return models + [row for row in extra if row["ticker"] not in {model["ticker"] for model in models}]


def template(ticker):
    ticker = canonical(ticker)
    path = excel_model_service._workbook_path(ticker)
    registered_model = registration(ticker) if path is None else None
    if registered_model:
        path = Path(registered_model["workbook_path"])
    if path is None:
        raise FileNotFoundError(f"{ticker}: 未找到原始 Excel 模型")
    stamp = (str(path), path.stat().st_mtime_ns, path.stat().st_size)
    with _lock:
        cached = _templates.get(ticker)
        if cached and cached["stamp"] == stamp:
            return cached
        content = path.read_bytes()
        wb = load_workbook(io.BytesIO(content), data_only=False)
        cells, sheets = {}, []
        roles = _sheet_roles(wb.sheetnames)
        for sheet in wb:
            if sheet.max_row > 2000 or sheet.max_column > 100:
                wb.close()
                raise ValueError("工作表超出交互计算范围，未截断或省略数据")
            sheets.append({"name": sheet.title, "rows": sheet.max_row, "columns": sheet.max_column})
            for row in sheet:
                for cell in row:
                    key = f"{sheet.title}!{cell.coordinate}"
                    if cell.value is None and key not in (registered_model or {}).get("required_cells", []):
                        continue
                    raw = cell.value if cell.value is not None else ""
                    if not isinstance(raw, (str, int, float, bool)):
                        raw = str(raw)
                    key = f"{sheet.title}!{cell.coordinate}"
                    cells[key] = {"key": key, "sheet": sheet.title, "address": cell.coordinate,
                                  "row": cell.row, "column": cell.column, "raw": raw,
                                  "formula": raw if cell.data_type == "f" else None,
                                  "format": cell.number_format,
                                  "label": str(sheet.cell(cell.row, 1).value or cell.coordinate),
                                  "reason": str(sheet.cell(cell.row, 3).value or "") if sheet.title == roles["assumptions"] and cell.column == 2 else (cell.comment.text if cell.comment else ""),
                                  "evidence": str(sheet.cell(cell.row, 4).value or "") if sheet.title == roles["assumptions"] and cell.column == 2 else "",
                                  "editable": cell.data_type == "f" or (isinstance(raw, (int, float)) and not isinstance(raw, bool)) or key in (registered_model or {}).get("required_cells", [])}
        wb.close()
        result = {"stamp": stamp, "path": path, "bytes": content, "roles": roles,
                  "fingerprint": hashlib.sha256(content).hexdigest(), "cells": cells, "sheets": sheets,
                  "formula_engine": None, "calculations": OrderedDict(),
                  "lock": threading.RLock(), "registration": registered_model}
        _templates[ticker] = result
        return result


def get_document(ticker):
    ticker = canonical(ticker)
    source = template(ticker)
    _tables()
    with engine.connect() as connection:
        row = connection.execute(select(documents).where(documents.c.ticker == ticker)).mappings().first()
    document = deepcopy(row["document"]) if row else {
        "ticker": ticker, "revision": 0, "cases": {case: {} for case in CASES}, "updated_at": None,
        "source_fingerprint": source["fingerprint"], "source_values": {}, "message": ""}
    conflicts = [key for key, raw in document.get("source_values", {}).items()
                 if key not in source["cells"] or source["cells"][key]["raw"] != raw]
    return {**document, "source_conflicts": conflicts, "workbook_name": source["path"].name,
            "source_fingerprint_current": source["fingerprint"],
            "sheets": source["sheets"], "cells": list(source["cells"].values()),
            "required_cells": (source.get("registration") or {}).get("required_cells", [])}


def validate_cases(source, cases):
    if set(cases) != set(CASES):
        raise ValueError("必须保留 Bear / Base / Bull 三种情景")
    for case, edits in cases.items():
        if not isinstance(edits, dict) or len(edits) > len(source["cells"]):
            raise ValueError("Invalid cell edits")
        for key, edit in edits.items():
            cell = source["cells"].get(key)
            if not cell or not cell["editable"] or not isinstance(edit, dict):
                raise ValueError(f"不可修改单元格: {key}")
            value = edit.get("value")
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)):
                raise ValueError(f"需要有限数值: {key}")
            if not isinstance(edit.get("reason", ""), str) or len(edit.get("reason", "")) > 10000:
                raise ValueError(f"Invalid reason: {key}")
            sid = edit.get("suggestion_id")
            if sid is not None and (not isinstance(sid, str) or not sid or len(sid) > 80):
                raise ValueError(f"Invalid suggestion_id: {key}")


def save_document(ticker, revision, cases, message="", accept_source_changes=False, source_fingerprint=None):
    ticker = canonical(ticker)
    source = template(ticker)
    validate_cases(source, cases)
    current = get_document(ticker)
    if accept_source_changes and source_fingerprint != source["fingerprint"]:
        raise Conflict("原文件再次发生变化，请重新核对后确认")
    if current["revision"] != revision:
        raise Conflict("模型已被其他窗口修改；请重新加载，避免覆盖修订")
    if current["source_conflicts"] and not accept_source_changes:
        raise Conflict("原工作簿修改了已覆盖的单元格：" + ", ".join(current["source_conflicts"]))
    keys = {key for edits in cases.values() for key in edits}
    document = {"ticker": ticker, "revision": revision + 1, "cases": deepcopy(cases),
                "updated_at": _now(), "source_fingerprint": source["fingerprint"],
                "source_values": {key: source["cells"][key]["raw"] for key in keys},
                "message": (("确认原文件变化并重新关联；" if accept_source_changes else "") + str(message))[:2000]}
    from sqlalchemy.exc import IntegrityError
    try:
        with engine.begin() as connection:
            if revision == 0:
                connection.execute(insert(documents).values(ticker=ticker, revision=1, document=document))
            else:
                count = connection.execute(update(documents).where(documents.c.ticker == ticker, documents.c.revision == revision)
                                           .values(revision=revision + 1, document=document)).rowcount
                if count != 1:
                    raise Conflict("保存冲突，请重新加载")
            connection.execute(insert(history).values(ticker=ticker, revision=revision + 1, document=document))
    except IntegrityError as exc:
        raise Conflict("保存冲突，请重新加载") from exc
    return document


def revisions(ticker):
    _tables()
    with engine.connect() as connection:
        return list(connection.execute(select(history.c.document).where(history.c.ticker == canonical(ticker))
                                       .order_by(history.c.revision.desc()).limit(100)).scalars())


def _scalar(value):
    try:
        value = value.value.reshape(-1)[0]
        if hasattr(value, "item"):
            value = value.item()
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value) if math.isfinite(value) else None
        return str(value) if value is not None else None
    except (AttributeError, IndexError, TypeError, ValueError):
        return None



def bind_calculation_cache(source):
    """Ensure source calculations is an OrderedDict LRU with cap 64."""
    current = source.get("calculations")
    if not isinstance(current, OrderedDict):
        current = OrderedDict(current or {})
        source["calculations"] = current
    return current


def remember_calculation(cache, signature, result):
    """Insert or refresh one calculation and evict the oldest entry over 64."""
    cache[signature] = result
    cache.move_to_end(signature)
    if len(cache) > CALCULATION_CACHE_LIMIT:
        cache.popitem(last=False)
    return result


def calculate(ticker, cases=None):
    source = template(ticker)
    cases = cases if cases is not None else get_document(ticker)["cases"]
    validate_cases(source, cases)
    started = time.perf_counter()
    results = {}
    with source["lock"]:
        duplicate = bind_calculation_cache(source)
        if source["formula_engine"] is None:
            import formulas
            source["formula_engine"] = formulas.ExcelModel().loads(str(source["path"])).finish()
        formula_engine = source["formula_engine"]
        references = {str(key).casefold(): key for key in formula_engine.dsp.data_nodes}
        cell_keys = {key.casefold(): key for key in source["cells"]}
        for case in CASES:
            edits = cases[case]
            signature = tuple(sorted((key, edit["value"]) for key, edit in edits.items() if edit.get("value") is not None))
            if signature in duplicate:
                duplicate.move_to_end(signature)
                results[case] = duplicate[signature]
                continue
            inputs = {}
            for key, value in signature:
                reference = f"'[{source['path'].name}]{source['cells'][key]['sheet']}'!{source['cells'][key]['address']}".casefold()
                if reference in references:
                    inputs[references[reference]] = value
            solution = formula_engine.calculate(inputs=inputs)
            values = {key: cell["raw"] for key, cell in source["cells"].items() if not cell["formula"]}
            values.update(dict(signature))
            for reference, item in solution.items():
                reference = str(reference)
                if "]" not in reference or "'!" not in reference:
                    continue
                sheet, address = reference.split("]", 1)[1].rsplit("'!", 1)
                key = cell_keys.get(f"{sheet}!{address}".casefold())
                if key:
                    values[key] = _scalar(item)
            summary = role(source, "summary")
            metrics = {}
            for name, address in {"intrinsic": "B6", "model_price": "B5", "upside": "B7", "enterprise_value": "B8", "equity_value": "B9", "wacc": "B13", "terminal_growth": "B14"}.items():
                value = values.get(f"{summary}!{address}")
                metrics[name] = value if isinstance(value, (int, float)) else None
            errors = [{"cell": key, "error": value} for key, value in values.items()
                      if isinstance(value, str) and value.startswith(("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#NUM!", "#N/A"))]
            unresolved = [key for key, cell in source["cells"].items() if cell["formula"] and key not in values]
            if metrics["wacc"] is not None and metrics["terminal_growth"] is not None and metrics["wacc"] <= metrics["terminal_growth"]:
                errors.append({"cell": "WACC / g", "error": "WACC 必须大于永续增长率"})
            result = {"values": values, "metrics": metrics, "errors": errors, "unresolved": unresolved,
                      "ratios": calculate_ratios(source, values),
                      "valid": metrics["intrinsic"] is not None and not errors and not unresolved}
            missing = [key for key in (source.get("registration") or {}).get("required_cells", []) if edits.get(key, {}).get("value") is None]
            if missing:
                result["valid"] = False
                result["missing_inputs"] = missing
                result["metrics"] = {key: None for key in metrics}
            results[case] = remember_calculation(duplicate, signature, result)
    if source["stamp"] != (str(source["path"]), source["path"].stat().st_mtime_ns, source["path"].stat().st_size):
        raise Conflict("原工作簿在计算期间发生变化，请重新加载")
    return {"ticker": canonical(ticker), "cases": results, "source_fingerprint": source["fingerprint"],
            "calculation_engine": "original_workbook_formulas", "milliseconds": round((time.perf_counter() - started) * 1000)}


def export_original(ticker, case, revision, allow_incomplete=False):
    if case not in CASES:
        raise ValueError("Invalid case")
    document = get_document(ticker)
    if document["revision"] != revision or document["source_conflicts"]:
        raise Conflict("导出版本已变化，请重新加载并保存")
    source = template(ticker)
    result = calculate(ticker, document["cases"])["cases"][case]
    incomplete = bool(result.get("missing_inputs"))
    if not result["valid"] and not (allow_incomplete and incomplete):
        raise ValueError("原工作簿公式存在错误；未导出错误估值")
    edits = document["cases"][case]
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ns = {"s": namespace}

    def q(name):
        return f"{{{namespace}}}{name}"
    output = io.BytesIO()
    # Patch the original ZIP parts only; keep styles, drawings, links and formulas.
    with ZipFile(io.BytesIO(source["bytes"])) as original, ZipFile(output, "w", ZIP_DEFLATED) as target:
        workbook = safe_xml.fromstring_workbook(original.read("xl/workbook.xml"))
        rels = safe_xml.fromstring_workbook(original.read("xl/_rels/workbook.xml.rels"))
        paths = {rel.attrib["Id"]: rel.attrib["Target"].lstrip("/") for rel in rels}
        sheets = {}
        for sheet in workbook.find(q("sheets")):
            path = paths[sheet.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]]
            sheets[path if path.startswith("xl/") else "xl/" + path] = sheet.attrib["name"]
        for info in original.infolist():
            content = original.read(info.filename)
            if info.filename in sheets:
                sheet = sheets[info.filename]
                root = safe_xml.fromstring_workbook(content)
                for cell in root.findall(".//s:sheetData/s:row/s:c", ns):
                    key = f"{sheet}!{cell.attrib['r']}"
                    edit = edits.get(key, {})
                    value = result["values"].get(key)
                    override = edit.get("value") is not None
                    if cell.find(q("f")) is None and not override:
                        continue
                    if override:
                        for child in list(cell):
                            if child.tag in {q("f"), q("v"), q("is")}:
                                cell.remove(child)
                    else:
                        for child in list(cell):
                            if child.tag in {q("v"), q("is")}:
                                cell.remove(child)
                    # An unfinished template must not carry misleading cached valuations.
                    if incomplete and not override:
                        cell.attrib.pop("t", None)
                    else:
                        cell.set("t", "n" if isinstance(value, (int, float)) else "str")
                        ET.SubElement(cell, q("v")).text = str(value) if value is not None else ""
                # Original assumption rationale occupies column C beside input B.
                if sheet == role(source, "assumptions"):
                    for key, edit in edits.items():
                        meta = source["cells"][key]
                        if meta["sheet"] != sheet or meta["column"] != 2 or "reason" not in edit:
                            continue
                        row = root.find(f".//s:row[@r='{meta['row']}']", ns)
                        if row is None:
                            continue
                        address = f"C{meta['row']}"
                        cell = row.find(f"s:c[@r='{address}']", ns)
                        if cell is None:
                            cell = ET.Element(q("c"), {"r": address})
                            from openpyxl.utils.cell import (
                                column_index_from_string,
                                coordinate_from_string,
                            )
                            index = next((i for i, child in enumerate(row) if child.tag == q("c") and column_index_from_string(coordinate_from_string(child.get("r"))[0]) > 3), len(row))
                            row.insert(index, cell)
                        for child in list(cell):
                            cell.remove(child)
                        cell.set("t", "inlineStr")
                        ET.SubElement(ET.SubElement(cell, q("is")), q("t")).text = edit["reason"]
                content = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            elif info.filename == "xl/workbook.xml":
                calc = workbook.find(q("calcPr"))
                if calc is None:
                    calc = ET.SubElement(workbook, q("calcPr"))
                calc.set("calcMode", "auto")
                calc.set("fullCalcOnLoad", "1")
                content = ET.tostring(workbook, encoding="utf-8", xml_declaration=True)
            target.writestr(info, content)
    from app.services.workbook_comments import add_rationales
    suffix = "_INCOMPLETE" if incomplete else ""
    return add_rationales(output.getvalue(), edits, case, revision), f"DCF_{canonical(ticker)}_{case}_r{revision}{suffix}.xlsx"


def create_from_template(ticker, template_ticker, company_name):
    ticker, template_ticker = canonical(ticker), canonical(template_ticker)
    if not company_name.strip() or len(company_name) > 160:
        raise ValueError("需要公司名称（不超过 160 字）")
    if registration(ticker) or excel_model_service._workbook_path(ticker):
        raise Conflict("此股票已有模型，未覆盖")
    source = template(template_ticker)
    if source.get("registration"):
        raise ValueError("请选择原始股票池中的完整模型作为模板")
    catalog = next(row for row in list_models() if row["ticker"] == template_ticker)
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ns = {"s": namespace}

    def q(name):
        return f"{{{namespace}}}{name}"
    required = [cell["key"] for cell in source["cells"].values() if cell["editable"] and not cell["formula"]]
    output = io.BytesIO()
    with ZipFile(io.BytesIO(source["bytes"])) as original, ZipFile(output, "w", ZIP_DEFLATED) as target:
        workbook = safe_xml.fromstring_workbook(original.read("xl/workbook.xml"))
        rels = {
            rel.attrib["Id"]: rel.attrib["Target"].lstrip("/")
            for rel in safe_xml.fromstring_workbook(
                original.read("xl/_rels/workbook.xml.rels")
            )
        }
        sheets = {}
        for sheet in workbook.find(q("sheets")):
            path = rels[sheet.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]]
            sheets[path if path.startswith("xl/") else "xl/" + path] = sheet.attrib["name"]
        old_name = str(source["cells"].get(f"{role(source, 'assumptions')}!B2", {}).get("raw", template_ticker))
        for info in original.infolist():
            content = original.read(info.filename)
            if info.filename in sheets:
                sheet = sheets[info.filename]
                root = safe_xml.fromstring_workbook(content)
                for cell in root.findall(".//s:sheetData/s:row/s:c", ns):
                    address = cell.attrib["r"]
                    key = f"{sheet}!{address}"
                    if cell.find(q("f")) is not None:
                        for child in list(cell):
                            if child.tag == q("v"):
                                cell.remove(child)
                        continue
                    if key in required:
                        for child in list(cell):
                            cell.remove(child)
                        cell.set("t", "inlineStr")
                        ET.SubElement(ET.SubElement(cell, q("is")), q("t")).text = ""
                    elif sheet == role(source, "assumptions") and address.startswith(("C", "D")):
                        for child in list(cell):
                            cell.remove(child)
                        cell.set("t", "inlineStr")
                        ET.SubElement(ET.SubElement(cell, q("is")), q("t")).text = "新公司假设，待核验"
                    else:
                        for text_node in cell.findall(".//s:t", ns):
                            text_node.text = (text_node.text or "").replace(old_name, company_name).replace(template_ticker, ticker)
                content = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            elif info.filename == "xl/sharedStrings.xml":
                root = safe_xml.fromstring_workbook(content)
                for text_node in root.findall(".//s:t", ns):
                    text_node.text = (text_node.text or "").replace(old_name, company_name).replace(template_ticker, ticker)
                content = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            target.writestr(info, content)
    directory = MODEL_STORAGE / ticker
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"DCF_{ticker}_估值模型.xlsx"
    payload = {"ticker": ticker, "company_name": company_name, "currency": catalog["currency"], "template_ticker": template_ticker,
               "workbook_path": str(path), "workbook_name": path.name, "required_cells": required}
    # Exclusive creation and a registry transaction prevent replacing any model.
    try:
        with path.open("xb") as stream:
            stream.write(output.getvalue())
    except FileExistsError as exc:
        raise Conflict("模型文件已存在，未覆盖；请检查股票注册状态") from exc
    try:
        with engine.begin() as connection:
            connection.execute(insert(registered).values(ticker=ticker, payload=payload))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return get_document(ticker)
