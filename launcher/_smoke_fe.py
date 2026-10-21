import time
import cow_launcher as L

print("npm:", L.find_node())
L.start_frontend()
ok = False
for i in range(70):
    time.sleep(1)
    if L.is_up(L.FRONTEND_URL, "/"):
        ok = True
        print(f"FRONTEND UP after {i+1}s")
        break
if not ok:
    print("FRONTEND did NOT come up")

time.sleep(2)
lines = []
try:
    while True:
        lines.append(L.log_queue.get_nowait())
except Exception:
    pass
for it in lines[-10:]:
    print("LOG>", it)

L.stop_all()
print("SMOKE_FE", "PASS" if ok else "FAIL")
