"""Conservative facts extracted from explicitly dated quarterly issuer releases."""
from datetime import datetime
import re


def extract_reported_facts(text, url, filed):
    period = re.search(r"\bquarter ended\s+([A-Za-z]+\.?\s+\d{1,2},?\s+20\d{2})", text, re.I)
    if not period:
        return []
    date_text = period[1].replace(",", "").replace(".", "")
    end = None
    for format in ("%B %d %Y", "%b %d %Y"):
        try:
            end = datetime.strptime(date_text, format).date().isoformat()
            break
        except ValueError:
            pass
    if not end or end > filed:
        return []
    patterns = [
        ("营业收入", "CNY", r"Total revenues (?:in the quarter )?were RMB\s*([\d,.]+)\s*(billion|million)"),
        ("归母净利润", "CNY", r"Net income attributable to ordinary shareholders (?:in the quarter )?was RMB\s*([\d,.]+)\s*(billion|million)"),
        ("营业收入", "TWD", r"consolidated revenue of NT\$([\d,.]+)\s*(billion|million)"),
        ("净利润", "TWD", r"net income of NT\$([\d,.]+)\s*(billion|million)"),
        ("营业收入", "USD", r"In US dollars, (?:first|second|third|fourth) quarter revenue was \$([\d,.]+)\s*(billion|million)"),
        ("营业收入", "USD", r"(?:posted (?:record )?quarterly revenue of|reported (?:record )?revenue of) \$([\d,.]+)\s*(billion|million)"),
    ]
    rows = []
    for metric, unit, pattern in patterns:
        match = re.search(pattern, text, re.I)
        if not match:
            continue
        value = float(match[1].replace(",", "")) * (1e9 if match[2].lower() == "billion" else 1e6)
        rows.append({"metric": metric, "unit": unit, "value": value, "start": None, "end": end,
                     "period_type": "quarter", "filed": filed, "form": "业绩公告", "accession": "",
                     "tag": "issuer-release:" + metric + ":" + unit, "url": url,
                     "accounting_standard": "原公告披露口径", "source_basis": "公司公告原文数据抽取，非 XBRL 汇总；未推算季度起始日"})
    return rows
