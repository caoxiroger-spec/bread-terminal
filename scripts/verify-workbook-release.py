"""Read-only source verification; all saved edits are isolated in a temporary DB."""
import os
os.environ["WORKBOOK_MONITOR_ENABLED"] = "0"
os.environ["SEED_DEMO_DATA"] = "false"
import argparse
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import time
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool
from app.main import app
from app.services import workbook_workspace as workspace


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    output = ROOT / "artifacts/model-workspace/release-verification.json"
    report = {"checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "source_files_unchanged": False, "models": [], "workflows": {}, "external": {}}
    with tempfile.TemporaryDirectory(prefix="bread-acceptance-") as temp:
        workspace.engine = create_engine(f"sqlite:///{Path(temp) / 'verification.db'}", poolclass=NullPool)
        workspace.MODEL_STORAGE = Path(temp) / "models"
        with TestClient(app) as client:
            models = client.get("/api/workbooks").raise_for_status().json()
            originals = {row["ticker"]: workspace.template(row["ticker"]) for row in models}
            hashes = {ticker: hashlib.sha256(source["path"].read_bytes()).hexdigest() for ticker, source in originals.items()}
            for model in models:
                start = time.perf_counter()
                document = client.get(f"/api/workbooks/{model['ticker']}").raise_for_status().json()
                calculation = client.post(f"/api/workbooks/{model['ticker']}/calculate", json={"cases": document["cases"]}).raise_for_status().json()
                base = calculation["cases"]["base"]
                assert base["valid"], (model["ticker"], base["errors"])
                exported = client.get(f"/api/workbooks/{model['ticker']}/export?case=base&revision=0").raise_for_status().content
                exported_formulas = load_workbook(io.BytesIO(exported), data_only=False)
                exported_values = load_workbook(io.BytesIO(exported), data_only=True)
                assert exported_values.worksheets[0]["B6"].value == base["metrics"]["intrinsic"]
                for cell in originals[model["ticker"]]["cells"].values():
                    if cell["formula"]:
                        assert exported_formulas[cell["sheet"]][cell["address"]].value == cell["formula"]
                with ZipFile(io.BytesIO(exported)) as exported_zip, ZipFile(io.BytesIO(originals[model["ticker"]]["bytes"])) as original_zip:
                    assert exported_zip.read("xl/styles.xml") == original_zip.read("xl/styles.xml")
                report["models"].append({"ticker": model["ticker"], "currency": model["currency"], "sheets": len(document["sheets"]), "cells": len(document["cells"]), "base": base["metrics"]["intrinsic"], "ratios": len(base["ratios"][0]["metrics"]) if base["ratios"] else 0, "seconds": round(time.perf_counter()-start, 3)})
                print(model["ticker"], "original formulas", base["metrics"]["intrinsic"], flush=True)
            initial = client.get("/api/workbooks/NVDA").raise_for_status().json()
            assumption_sheet = originals["NVDA"]["sheets"][1]["name"]
            assumption_key = assumption_sheet + "!B5"
            cases = deepcopy(initial["cases"])
            cases["base"][assumption_key] = {"value": .5, "reason": "Release verification only; original file untouched"}
            start = time.perf_counter()
            calculated = client.post("/api/workbooks/NVDA/calculate", json={"cases": cases}).raise_for_status().json()
            assert calculated["cases"]["base"]["valid"]
            assert calculated["cases"]["base"]["metrics"]["intrinsic"] != calculated["cases"]["bear"]["metrics"]["intrinsic"]
            report["workflows"]["warm_recalculation_seconds"] = round(time.perf_counter()-start, 3)
            saved = client.put("/api/workbooks/NVDA", json={"revision": initial["revision"], "cases": cases}).raise_for_status().json()
            assert client.get("/api/workbooks/NVDA").json()["cases"] == cases
            assert client.put("/api/workbooks/NVDA", json={"revision": initial["revision"], "cases": cases}).status_code == 409
            exported = client.get(f"/api/workbooks/NVDA/export?case=base&revision={saved['revision']}").raise_for_status().content
            formula = load_workbook(io.BytesIO(exported), data_only=False)
            values = load_workbook(io.BytesIO(exported), data_only=True)
            assert formula[assumption_sheet]["B5"].value == .5
            assert values.worksheets[0]["B6"].value == calculated["cases"]["base"]["metrics"]["intrinsic"]
            assert formula[assumption_sheet]["B5"].comment is not None
            with ZipFile(io.BytesIO(exported)) as result, ZipFile(io.BytesIO(originals["NVDA"]["bytes"])) as original:
                assert result.read("xl/styles.xml") == original.read("xl/styles.xml")
            report["workflows"].update(case_independence=True, revision_persistence=True, conflict_protection=True, original_excel_formulas_styles_and_comments=True)
            if args.live:
                jobs = [("NVDA", "comparables"), ("NVDA", "filing-review"), ("NVDA", "opinions")]
                jobs.extend((model["ticker"], "quote") for model in models)
                jobs.extend((model["ticker"], "filing-facts") for model in models)
                jobs.extend((model["ticker"], "management") for model in models)
                for ticker, endpoint in jobs:
                    start = time.perf_counter()
                    params = {"currency": next(row["currency"] for row in models if row["ticker"] == ticker)} if endpoint == "quote" else {}
                    response = client.get(f"/api/workbooks/{ticker}/{endpoint}", params=params)
                    data = response.json()
                    summary = {"http_status": response.status_code, "seconds": round(time.perf_counter()-start, 2), "data_available": data.get("data_available"), "error": data.get("error")}
                    for key in ("rows", "facts", "articles", "failures"):
                        if key in data: summary[key + "_count"] = len(data[key])
                    if endpoint == "opinions": summary["estimates"] = data.get("estimates")
                    if endpoint == "management": summary["articles"] = [{key: row[key] for key in ("title", "date", "url", "kind", "key_points")} for row in data.get("articles", [])[:2]]
                    if endpoint == "quote": summary.update(price=data.get("price"), market_time=data.get("market_time"), valuation_price=data.get("valuation_price"), valuation_currency=data.get("valuation_currency"), quote_error=data.get("quote_error"))
                    if endpoint == "filing-facts":
                        summary.update(source_url=data.get("source_url"), latest_period=max((row["end"] for row in data.get("rows", [])), default=None))
                    report["external"][ticker + "/" + endpoint] = summary
                    print(ticker, endpoint, response.status_code, summary["data_available"], flush=True)
            report["source_files_unchanged"] = all(hashlib.sha256(source["path"].read_bytes()).hexdigest() == hashes[ticker] for ticker, source in originals.items())
            assert report["source_files_unchanged"]
        workspace.engine.dispose()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
