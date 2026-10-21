from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services.workbook_workspace import calculate, template

t = time.perf_counter()
source = template("NVDA")
case = {"bear": {}, "base": {}, "bull": {}}
first = calculate("NVDA", case)
print("initial", time.perf_counter() - t, first["cases"]["base"]["metrics"], "errors", first["cases"]["base"]["errors"][:4], "unresolved", first["cases"]["base"]["unresolved"][:4], flush=True)
key = source["sheets"][1]["name"] + "!B5"
case["base"][key] = {"value": 0.5, "reason": "Test"}
t = time.perf_counter()
second = calculate("NVDA", case)
print("recalculation", time.perf_counter() - t, second["cases"]["base"]["metrics"], flush=True)
assert second["cases"]["base"]["metrics"]["intrinsic"] != first["cases"]["base"]["metrics"]["intrinsic"]
assert second["cases"]["bear"]["metrics"] == first["cases"]["bear"]["metrics"]
