import asyncio
import json
import urllib.request

import websockets


def get_app_ws():
    with urllib.request.urlopen("http://localhost:9223/json/list") as r:
        pages = json.loads(r.read())
    for p in pages:
        if "127.0.0.1:3001" in p.get("url", ""):
            return p["webSocketDebuggerUrl"]
    return None


JS = """
(function(){
  var txt = document.body.innerText || '';
  var out = {textLen: txt.length, kw: {}};
  var kws = ['DCF BRIDGE', 'VALUATION', 'My Watchlist', 'NVIDIA', '52W Range',
             'S&P 500', 'NASDAQ', 'VIX', 'BEAR CASE', 'BASE CASE', 'BULL CASE',
             'MARKET DATA', 'EV/EBITDA', 'FCF Yield'];
  for (var i = 0; i < kws.length; i++) {
    out.kw[kws[i]] = txt.indexOf(kws[i]) >= 0;
  }
  out.full = txt.replace(/[\\r\\n]+/g, '\\\\n').substr(0, 6500);
  return JSON.stringify(out);
})()
"""


async def main():
    ws_url = get_app_ws()
    if not ws_url:
        print("NO APP PAGE")
        return
    async with websockets.connect(ws_url) as ws:
        await ws.send(json.dumps({"id": 1, "method": "Runtime.enable"}))
        # 等待所有 API 返回(市场 + DCF default-assumptions 较慢)
        await asyncio.sleep(55)
        await ws.send(
            json.dumps(
                {"id": 10, "method": "Runtime.evaluate", "params": {"expression": JS, "returnByValue": True}}
            )
        )
        end = asyncio.get_event_loop().time() + 15
        while asyncio.get_event_loop().time() < end:
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=3)
                data = json.loads(msg)
                if data.get("id") == 10 and "result" in data:
                    val = data["result"].get("result", {}).get("value") or ""
                    print(val.encode("ascii", "backslashreplace").decode("ascii"))
                    return
            except asyncio.TimeoutError:
                pass


asyncio.run(main())
