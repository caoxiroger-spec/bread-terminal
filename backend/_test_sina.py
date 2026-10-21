import httpx

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
h = {'User-Agent': UA, 'Referer': 'https://finance.sina.com.cn/'}

tests = [
    ('sina-daily', 'https://quotes.sina.cn/us/api/jsonp_v2.php/var%20_NVDA_1y=/US_MinKService.getDailyKLine?symbol=NVDA&___qn=3'),
    ('sina-stock', 'https://quotes.sina.cn/us/api/jsonp_v2.php/var%20_NVDA=/US_MinKService.getDailyKLine?symbol=NVDA'),
    ('sina-cn', 'https://finance.sina.com.cn/staticdata/us/stock/kline/NVDA.js'),
    ('em-2', 'https://push2his2.eastmoney.com/api/qt/stock/kline/get?secid=105.NVDA&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58&klt=101&fqt=1&beg=20250801&end=20500101'),
    ('em-3', 'https://push2his3.eastmoney.com/api/qt/stock/kline/get?secid=105.NVDA&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58&klt=101&fqt=1&beg=20250801&end=20500101'),
]
for name, u in tests:
    try:
        r = httpx.get(u, headers=h, timeout=15)
        print(f'{name}: status={r.status_code} len={len(r.text)} head={r.text[:200]!r}')
    except Exception as e:
        print(f'{name}: ERR {type(e).__name__} {str(e)[:100]}')
