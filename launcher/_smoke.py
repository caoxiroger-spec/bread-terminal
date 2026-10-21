import time
import cow_launcher as L

print("find_node:", L.find_node())
print("venv python exists:", __import__("os").path.exists(L.VENV_PY))

L.start_backend()
ok = False
for i in range(40):
    time.sleep(1)
    if L.is_up(L.BACKEND_URL, "/docs"):
        ok = True
        print(f"BACKEND UP after {i+1}s")
        break
if not ok:
    print("BACKEND did NOT come up")

# drain a few log lines
time.sleep(1)
lines = []
try:
    while True:
        item = L.log_queue.get_nowait()
        lines.append(item)
except Exception:
    pass
for it in lines[-8:]:
    print("LOG>", it)

L.stop_all()
print("STOPPED, backend alive:", bool(L.backend_proc))
print("SMOKE_RESULT", "PASS" if ok else "FAIL")
