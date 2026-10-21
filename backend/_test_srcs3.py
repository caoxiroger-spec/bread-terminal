import httpx

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
h = {'User-Agent': UA}

# 1) eastmoney with cookie session
try:
    with httpx.Client(headers={'User-Agent': UA, 'Referer': 'https://quote.eastmoney.com/'}, timeout=15, follow_redirects=True) as c:
        c.get('https://quote.eastmoney.com/')
        r = c.get('https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=105.NVDA&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58&klt=101&fqt=1&beg=20250801&end=20500101')
        print(f'em-cookie: status={r.status_code} len={len(r.text)} head={r.text[:150]!r}')
except Exception as e:
    print(f'em-cookie: ERR {type(e).__name__} {str(e)[:100]}')

# 2) tencent usNVDA.OQ
for sym in ['usNVDA.OQ', 'usNVDA.N', 'NVDA.OQ']:
    try:
        r = httpx.get(f'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,250,qfq', headers=h, timeout=15)
        j = r.json()
        node = (j.get('data') or {}).get(sym) or {}
        day = node.get('day') or []
        print(f'tc {sym}: day={len(day)} first={day[0][0] if day else None} last={day[-1][0] if day else None}')
    except Exception as e:
        print(f'tc {sym}: ERR {type(e).__name__} {str(e)[:80]}')

# 3) stooq
try:
    r = httpx.get('https://stooq.com/q/d/l/?s=nvda.us&i=d&d1=20250801&d2=20260831', headers=h, timeout=15)
    lines = [l for l in r.text.strip().splitlines() if l]
    print(f'stooq: status={r.status_code} rows={len(lines)} last={lines[-1] if lines else None}')
except Exception as e:
    print(f'stooq: ERR {type(e).__name__} {str(e)[:100]}')

# 4) yahoo query2
try:
    r = httpx.get('https://query2.finance.yahoo.com/v8/finance/chart/NVDA?range=1y&interval=1d', headers=h, timeout=15)
    print(f'yahoo2: status={r.status_code} head={r.text[:120]!r}')
except Exception as e:
    print(f'yahoo2: ERR {type(e).__name__} {str(e)[:100]}')
