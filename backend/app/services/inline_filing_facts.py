"""Standard consolidated facts from public inline-XBRL filings, without estimates."""
import math
import re
from datetime import date
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.config import settings


def parse_inline(raw, cik, url, filed, form, accession):
    from app.services.filing_facts import IFRS_TAGS, TAGS
    soup = BeautifulSoup(raw, "html.parser")
    contexts, units = {}, {}
    for context in soup.find_all("xbrli:context"):
        identifier = context.find("xbrli:identifier")
        if not identifier or identifier.get_text().lstrip("0") != str(int(cik)) or context.find(["xbrli:segment", "xbrli:scenario"]):
            continue
        end = context.find("xbrli:enddate") or context.find("xbrli:instant")
        start = context.find("xbrli:startdate")
        try:
            end_date = date.fromisoformat(end.get_text().strip())
            start_date = date.fromisoformat(start.get_text().strip()) if start else None
            if end_date > date.today() or (start_date and start_date > end_date):
                continue
            duration = (end_date - start_date).days if start_date else None
            kind = "instant" if duration is None else "annual" if 300 <= duration <= 400 else "quarter" if 70 <= duration <= 110 else "year_to_date"
            contexts[context["id"]] = (start_date.isoformat() if start_date else None, end_date.isoformat(), kind)
        except (AttributeError, TypeError, ValueError, KeyError):
            continue
    for unit in soup.find_all("xbrli:unit"):
        measures = [node.get_text().strip().split(":")[-1] for node in unit.find_all("xbrli:measure")]
        if len(measures) == 1:
            units[unit.get("id")] = measures[0]
        elif len(measures) == 2 and unit.find("xbrli:divide"):
            units[unit.get("id")] = "/".join(measures)
    mappings = {}
    for standard, mapping in (("us-gaap", TAGS), ("ifrs-full", IFRS_TAGS)):
        for metric, tags in mapping.items():
            for priority, tag in enumerate(tags):
                mappings[(standard + ":" + tag).lower()] = (metric, tag, standard, priority)
    rows = {}
    for node in soup.find_all("ix:nonfraction"):
        mapping = mappings.get(node.get("name", "").lower())
        context = contexts.get(node.get("contextref"))
        unit = units.get(node.get("unitref"))
        if not mapping or not context or not unit:
            continue
        transform = node.get("format", "").split(":")[-1].lower()
        if transform not in {"", "num-dot-decimal", "numdotdecimal", "num-comma-decimal", "numcommadecimal", "zerodash", "num-zero", "numdash"}:
            continue
        for excluded in node.find_all("ix:exclude"):
            excluded.decompose()
        text = "".join(node.get_text().split())
        if transform in {"zerodash", "num-zero", "numdash"} and text in {"-", "—", "–"}:
            text = "0"
        text = text.replace(".", "").replace(",", ".") if "comma" in transform else text.replace(",", "")
        if not re.fullmatch(r"-?\d+(?:\.\d+)?", text):
            continue
        try:
            value = float(text) * 10 ** int(node.get("scale", "0")) * (-1 if node.get("sign") == "-" else 1)
            if not math.isfinite(value):
                continue
        except (ValueError, OverflowError):
            continue
        metric, tag, standard, priority = mapping
        identity = (metric, context, unit)
        if identity in rows and rows[identity]["priority"] <= priority:
            continue
        rows[identity] = {"metric": metric, "tag": tag, "value": value, "unit": unit,
                          "start": context[0], "end": context[1], "period_type": context[2],
                          "filed": filed, "form": form, "accession": accession, "url": url,
                          "priority": priority, "accounting_standard": standard,
                          "source_basis": "SEC 原始财报 inline XBRL；排除分部及其他维度上下文"}
    return list(rows.values())


def latest_inline_facts(cik):
    from app.services.management_briefing import fetch_public
    response = httpx.get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers={"User-Agent": settings.sec_user_agent}, timeout=12)
    response.raise_for_status()
    body = response.json()
    if int(body.get("cik", -1)) != int(cik):
        raise ValueError("SEC 返回公司身份不一致")
    recent = body.get("filings", {}).get("recent", {})
    for i, form in enumerate(recent.get("form", [])):
        document = recent["primaryDocument"][i]
        if form not in {"10-Q", "10-Q/A", "10-K", "10-K/A", "20-F", "20-F/A"} and not (form == "6-K" and re.search(r"fsx|financial|statement", document, re.I)):
            continue
        accession, filed = recent["accessionNumber"][i], recent["filingDate"][i]
        base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/"
        final, raw = fetch_public(urljoin(base, document), {"www.sec.gov"})
        rows = parse_inline(raw, cik, final, filed, form, accession)
        if not rows and form == "6-K":
            soup = BeautifulSoup(raw, "html.parser")
            links = list(dict.fromkeys(urljoin(final, a["href"]) for a in soup.select("a[href]") if re.search(r"99\.1|financial statements", a.get_text(" ", strip=True), re.I)))
            for link in [url for url in links if url.startswith(base)][:1]:
                child, content = fetch_public(link, {"www.sec.gov"})
                rows.extend(parse_inline(content, cik, child, filed, form, accession))
        return rows
    return []
