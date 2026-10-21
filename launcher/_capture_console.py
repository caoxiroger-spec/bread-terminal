import asyncio
import json
import subprocess
import time
import urllib.request
import websockets

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

proc = subprocess.Popen([
    EDGE,
    "--headless",
    "--disable-gpu",
    "--no-sandbox",
    "--remote-debugging-port=9222",
    "http://localhost:3001",
], stdout=subprocess.PIPE, stderr=subprocess.PIPE)

time.sleep(4)

try:
    with urllib.request.urlopen("http://localhost:9222/json/list") as r:
        pages = json.loads(r.read())
    if not pages:
        print("no pages")
        raise SystemExit
    ws_url = pages[0]["webSocketDebuggerUrl"]
    print("connect", ws_url)

    async def run():
        async with websockets.connect(ws_url) as ws:
            await ws.send(json.dumps({"id": 1, "method": "Runtime.enable"}))
            await ws.send(json.dumps({"id": 2, "method": "Log.enable"}))
            end = time.time() + 15
            while time.time() < end:
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=2)
                    data = json.loads(msg)
                    method = data.get("method")
                    if method in ("Runtime.consoleAPICalled", "Runtime.exceptionThrown", "Log.entryAdded"):
                        print(json.dumps(data, ensure_ascii=False))
                except asyncio.TimeoutError:
                    pass

    asyncio.run(run())
finally:
    proc.terminate()
    proc.wait()
