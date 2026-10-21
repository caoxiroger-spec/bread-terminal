import httpx

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'

# eastmoney http vs https, different host
tests = [
    ('em-http', 'http://push2his.eastmoney.com/api/qt/stock/kline/get?secid=105.NVDA&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58&klt=101&fqt=1&beg=20250801&end=20500101', {'Referer': 'https://quote.eastmoney.com/', 'User-Agent': UA}),
    ('em-push2', 'https://push2.eastmoney.com/api/qt/stock/kline/get?secid=105.NVDA&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58&klt=101&fqt=1&beg=20250801&end=20500101', {'Referer': 'https://quote.eastmoney.com/', 'User-Agent': UA}),
    ('em-jsonp', 'https://push2his.eastmoney.com/api/qt/stock/kline/get?cb=jQuery&secid=105.NVDA&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58&klt=101&fqt=1&beg=20250801&end=20500101', {'Referer': 'https://quote.eastmoney.com/', 'User-Agent': UA}),
    ('tc-gtimg', 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=usNVDA,day,2025-09-01,2026-08-31,320,qfq', {'Referer': 'https://gu.qq.com/usNVDA', 'User-Agent': UA}),
    ('tc-gu', 'https://gu.qq.com/usNVDA', {'Referer': 'https://gu.qq.com/', 'User-Agent': UA}),
]
for name, u, h in tests:
    try:
        r = httpx.get(u, headers=h, timeout=15, follow_redirects=True)
        body = r.text
        print(f'{name}: status={r.status_code} len={len(body)} head={body[:150]!r}')
    except Exception as e:
        print(f'{name}: ERR {type(e).__name__} {str(e)[:100]}')
