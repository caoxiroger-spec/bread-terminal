import httpx
import pytest

from app.providers import tencent


@pytest.mark.parametrize("ticker", ["BRK.B", "BRK-B", "BRK_B"])
def test_tencent_preserves_class_share_dot(monkeypatch, ticker):
    requested = []
    parts = [""] * 64
    parts[2], parts[3], parts[35] = "BRK.B.N", "505.83", "USD"
    parts[45], parts[62] = "10828.35235", "2140709794"

    def get(url, **kwargs):
        requested.append(url)
        return httpx.Response(200, text='v_usBRK.B="' + "~".join(parts) + '";', request=httpx.Request("GET", url))

    monkeypatch.setattr(tencent.httpx, "get", get)
    snap = tencent.TencentMarketProvider().get_market_snapshot(ticker)
    assert requested == ["https://qt.gtimg.cn/q=usBRK.B"]
    assert snap["price"] == 505.83
    assert snap["currency"] == "USD"
    assert snap["shares_outstanding"] == 2140709794


@pytest.mark.parametrize("value,expected", [("6.7065", 6.7065), ("0", None), ("-1", None), ("nan", None), ("inf", None), ("", None)])
def test_usdcny_response_is_validated(monkeypatch, value, expected):
    def get(url, **kwargs):
        return httpx.Response(200, text=f'v_fxUSDCNY="310~USD/CNY~USDCNY~{value}~0";', request=httpx.Request("GET", url))
    monkeypatch.setattr(tencent.httpx, "get", get)
    assert tencent.TencentMarketProvider().get_usdcny() == expected


def test_usdcny_does_not_accept_an_unrelated_quote(monkeypatch):
    monkeypatch.setattr(tencent.httpx, "get", lambda url, **_: httpx.Response(
        200, text='v_usPDD="200~PDD~PDD~80";', request=httpx.Request("GET", url)))
    assert tencent.TencentMarketProvider().get_usdcny() is None


@pytest.mark.parametrize("ticker,code", [
    ("0700.HK", "hk00700"),
    ("700.HK", "hk00700"),
    ("600519.SH", "sh600519"),
    ("000001.SZ", "sz000001"),
    ("002998.SZ", "sz002998"),
    ("NVDA", "usNVDA"),
    ("BRK.B", "usBRK.B"),
])
def test_quote_uses_hk_and_ashare_prefixes(monkeypatch, ticker, code):
    requested = []
    parts = [""] * 64
    parts[2], parts[3], parts[35] = ticker, "10.5", "HKD"

    def get(url, **kwargs):
        requested.append(url)
        return httpx.Response(200, text=f'v_{code}="' + "~".join(parts) + '";', request=httpx.Request("GET", url))

    monkeypatch.setattr(tencent.httpx, "get", get)
    snap = tencent.TencentMarketProvider().get_market_snapshot(ticker)
    assert requested == [f"https://qt.gtimg.cn/q={code}"]
    assert snap["price"] == 10.5


def test_quote_code_helper_mapping():
    assert tencent._quote_code("0700.HK") == "hk00700"
    assert tencent._quote_code("600519.SH") == "sh600519"
    assert tencent._quote_code("000001.SZ") == "sz000001"
    assert tencent._quote_code("NVDA") == "usNVDA"
    assert tencent._quote_code("BRK_B") == "usBRK.B"


def test_hk_quote_reads_currency_from_trailing_iso(monkeypatch):
    parts = [""] * 78
    parts[2], parts[3], parts[35], parts[48], parts[49], parts[75] = "00700", "341.6", "341.600", "633.7", "333.0", "HKD"
    parts[30] = "2026/11/24 16:08:15"

    def get(url, **kwargs):
        assert url == "https://qt.gtimg.cn/q=hk00700"
        return httpx.Response(200, text='v_hk00700="' + "~".join(parts) + '";', request=httpx.Request("GET", url))

    monkeypatch.setattr(tencent.httpx, "get", get)
    snap = tencent.TencentMarketProvider().get_market_snapshot("0700.HK")
    assert snap["price"] == 341.6
    assert snap["currency"] == "HKD"
    assert snap["source"]["url"] == "https://gu.qq.com/hk00700"
    assert snap["fifty_two_week_high"] == 633.7
    assert snap["fifty_two_week_low"] == 333.0
    assert snap["market_time"].tzinfo is not None


def test_ashare_quote_infers_cny_and_52w_fields(monkeypatch):
    parts = [""] * 80
    parts[2], parts[3], parts[35] = "600519", "1460.00", "1460.00/42924/6214192454"
    parts[47], parts[48], parts[49] = "1582.90", "1295.10", "0.93"
    parts[30] = "20261124161452"

    def get(url, **kwargs):
        assert url == "https://qt.gtimg.cn/q=sh600519"
        return httpx.Response(200, text='v_sh600519="' + "~".join(parts) + '";', request=httpx.Request("GET", url))

    monkeypatch.setattr(tencent.httpx, "get", get)
    snap = tencent.TencentMarketProvider().get_market_snapshot("600519.SH")
    assert snap["price"] == 1460.0
    assert snap["currency"] == "CNY"
    assert snap["source"]["url"] == "https://gu.qq.com/sh600519"
    assert snap["fifty_two_week_high"] == 1582.90
    assert snap["fifty_two_week_low"] == 1295.10
