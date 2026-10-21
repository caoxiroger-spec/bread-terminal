import httpx

h = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'}
# Yahoo chart API: 1Y daily
url = 'https://query1.finance.yahoo.com/v8/finance/chart/NVDA?range=1y&interval=1d'
try:
    r = httpx.get(url, headers=h, timeout=15)
    print('yahoo chart status:', r.status_code)
    j = r.json()
    res = (j.get('chart') or {}).get('result') or []
    if res:
        ts = res[0].get('timestamp') or []
        cl = (res[0].get('indicators') or {}).get('quote') or [{}]
        closes = cl[0].get('close') or []
        print('points:', len(ts), 'last close:', closes[-1] if closes else None)
    else:
        print('body head:', r.text[:300])
except Exception as e:
    print('yahoo ERR', type(e).__name__, str(e)[:150])

# yfinance check
try:
    import yfinance as yf
    df = yf.Ticker('NVDA').history(period='1y')
    print('yfinance rows:', len(df), 'last close:', df['Close'].iloc[-1] if len(df) else None)
except Exception as e:
    print('yfinance ERR', type(e).__name__, str(e)[:150])
