import sys
import json
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services import excel_model_service, workbook_workspace

rows = []
for model in excel_model_service.list_models():
    start = time.perf_counter()
    try:
        result = workbook_workspace.calculate(model["ticker"], {case: {} for case in workbook_workspace.CASES})["cases"]["base"]
        row = {"ticker": model["ticker"], "valid": result["valid"], "metrics": result["metrics"], "errors": result["errors"], "unresolved": result["unresolved"], "seconds": time.perf_counter()-start}
    except Exception as exc:
        row = {"ticker": model["ticker"], "error": str(exc)}
    rows.append(row)
    print(json.dumps(row, ensure_ascii=False), flush=True)
output = Path(__file__).resolve().parents[1] / "artifacts/model-workspace/all-workbooks.json"
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
assert len(rows) == 12 and all(row.get("valid") for row in rows)
