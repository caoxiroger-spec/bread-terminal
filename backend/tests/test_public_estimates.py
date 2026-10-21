from app.services.public_estimates import number, parse


def test_public_tables_preserve_units_and_ignore_gated_values():
    html = '''<table><tr><th>Target</th><th>Low</th><th>Average</th></tr><tr><td>Price</td><td>$180</td><td>$325.99</td></tr></table>
    <table><tr><th>Revenue</th><th>2027</th><th>2028</th></tr><tr><td>Avg</td><td>411.3B</td><td>Pro</td></tr></table>
    <table><tr><th>EPS</th><th>2027</th><th>2028</th></tr><tr><td>Avg</td><td>9.31</td><td>Upgrade</td></tr></table>
    <table><tr><th>Fiscal Year</th><th>FY 2027</th></tr><tr><td>Gross Margin</td><td>73.77%</td></tr><tr><td>No. Analysts</td><td>49</td></tr></table><p>Last updated: Sep 4, 2026</p>'''
    result = parse(html, "https://example.com")
    assert result["targets"]["mean"] == 325.99
    assert result["revenue"] == [{"period": "2027", "avg": 411.3e9, "numberOfAnalysts": 49}]
    assert result["earnings"][0]["avg"] == 9.31
    assert result["conditions"][0]["gross_margin"] == .7377
    assert not parse("<p>Data unavailable</p>", "https://example.com")["data_available"]
    assert number("Pro") is None
    assert number("NaN") is None
