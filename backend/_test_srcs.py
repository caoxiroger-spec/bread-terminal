import httpx, time

UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'}

# 1) retry eastmoney a few times with backoff
em = {
    'Referer': 'https://quote.eastmoney.com/',
    'User-Agent': UA['User-Agent'],
}
for i in range(4):
    try:
        r = httpx.get('https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=105.NVDA&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58&klt=101&fqt=1&beg=20250801&end=20500101', headers=em, timeout=15)
        j = r.json()
        kl = ((j.get('data') or {}).get('klines')) or []
        print(f'eastmoney try{i}: status={r.status_code} klines={len(kl)} last={kl[-1] if kl else None}')
        if kl:
            break
    except Exception as e:
        print(f'eastmoney try{i}: ERR {type(e).__name__} {str(e)[:80]}')
    time.sleep(2)

# 2) tencent with different symbol formats
print('\n--- tencent variants ---')
tc_ua = {'User-Agent': UA['User-Agent'], 'Referer': 'https://gu.qq.com/'}
tvars = [
    ('day-250', 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=usNVDA,day,,,250,qfq'),
    ('day-date', 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=usNVDA,day,2025-09-01,2026-08-31,300,qfq'),
    ('week', 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=usNVDA,week,,,100,qfq'),
    ('month', 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=usNVDA,month,,,60,qfq'),
    ('day-noqfq', 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=usNVDA,day,,,250'),
]
for name, u in tvars:
    try:
        r = httpx.get(u, headers=tc_ua, timeout=15)
        j = r.json()
        node = (j.get('data') or {}).get('usNVDA') or {}
        day = node.get('day') or []
        qfq = node.get('qfqday') or []
        print(f'tencent {name}: day={len(day)} qfqday={len(qfq)} first={(day or qfq)[0][0] if (day or qfq) else None} last={(day or qfq)[-1][0] if (day or qfq) else None}')
    except Exception as e:
        print(f'tencent {name}: ERR {type(e).__name__} {str(e)[:80]}')

# 3) A-share test for reference (600519)
print('\n--- tencent A-share 600519.SH ---')
try:
    r = httpx.get('https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh600519,day,,,250,qfq', headers=tc_ua, timeout=15)
    j = r.json()
    node = (j.get('data') or {}).get('sh600519') or {}
    day = node.get('day') or []
    print('ashare day=', len(day), 'first=', day[0][0] if day else None, 'last=', day[-1][0] if day else None)
except Exception as e:
    print('ashare ERR', type(e).__name__, str(e)[:80])
