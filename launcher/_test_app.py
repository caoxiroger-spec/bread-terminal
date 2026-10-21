import sys, time, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dcf_terminal_app as m

print("VENV_PY exists:", os.path.exists(m.VENV_PY), file=sys.stderr)
print("BUILD_ID exists:", os.path.exists(os.path.join(m.FRONTEND_DIR, ".next", "BUILD_ID")), file=sys.stderr)

p = m.start_backend()
print("backend proc pid:", p.pid, file=sys.stderr)
ok_be = m.wait_up(m.BACKEND_URL, "/docs", timeout=60)
print("wait backend:", ok_be, file=sys.stderr)

p2 = m.start_frontend()
print("frontend proc pid:", p2.pid, file=sys.stderr)
ok_fe = m.wait_up(m.FRONTEND_URL, "/", timeout=150)
print("wait frontend:", ok_fe, file=sys.stderr)
