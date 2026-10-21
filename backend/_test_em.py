import httpx
h = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36', 'Referer': 'https://quote.eastmoney.com/'}
tests = [
    ('push2his', 'https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=105.NVDA&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58&klt=101&fqt=1&beg=20250801&end=20500101'),
    ('push2his-bare', 'https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=105.NVDA&klt=101&fqt=1&beg=20250801&end=20500101'),
    ('push2his-lmt', 'https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=105.NVDA&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58&klt=101&fqt=1&beg=0&end=20500101&lmt=1000'),
    ('push2his-lmt250', 'https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=105.NVDA&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58&klt=101&fqt=1&beg=0&end=20500101&lmt=250'),
]
for name, u in tests:
    try:
        r = httpx.get(u, headers=h, timeout=15)
        j = r.json()
        kl = ((j.get('data') or {}).get('klines')) or []
        code = j.get('code')
        last = kl[-1] if kl else None
        print(name, 'code=', code, 'klines=', len(kl), 'last=', last)
    except Exception as e:
        print(name, 'ERR', type(e).__name__, str(e)[:120])
