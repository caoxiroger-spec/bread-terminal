import requests, json

b = 'http://127.0.0.1:8000'
body = {
    "ticker": "NVDA",
    "forecast_years": 10,
    "base_revenue": 96e9,
    "base_ebit": 70e9,
    "base_da": 3e9,
    "base_capex": 4e9,
    "base_nwc_change": 1e9,
    "currency": "USD",
    "unit": "USD",
    "assumptions": [
        {"key": "revenue_cagr", "value": 0.20, "source": "user"},
        {"key": "ebit_margin", "value": 0.60, "source": "user"},
        {"key": "terminal_growth", "value": 0.035, "source": "user"},
        {"key": "wacc", "value": 0.125, "source": "user"},
        {"key": "diluted_shares", "value": 2.5e9, "source": "user"},
        {"key": "revenue_growth_y1", "value": 0.50, "source": "user"},
        {"key": "revenue_growth_y2", "value": 0.30, "source": "user"},
        {"key": "ebit_margin_y1", "value": 0.55, "source": "user"},
        {"key": "ebit_margin_y2", "value": 0.58, "source": "user"},
        {"key": "tax_rate", "value": 0.13, "source": "user"},
    ]
}

try:
    r = requests.post(b + '/api/dcf/calculate', json=body, timeout=30)
    print('status', r.status_code)
    data = r.json()
    print('base iv', data['base']['intrinsic_value'])
    print('scenarios', list(data['scenarios'].keys()))
    print('forecast rev y1-y3', data['base']['forecast_revenue'][:3])
    print('forecast fcff y1-y3', data['base']['forecast_fcff'][:3])
except Exception as e:
    print('ERROR', e)
    import traceback
    traceback.print_exc()
