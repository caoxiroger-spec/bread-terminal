import yfinance as yf
t = yf.Ticker("NVDA")
print("earnings_dates type:", type(t.earnings_dates))
print(t.earnings_dates)
print("columns:", list(t.earnings_dates.columns))
print("index type:", type(t.earnings_dates.index))
print("index[0]:", t.earnings_dates.index[0], type(t.earnings_dates.index[0]))
