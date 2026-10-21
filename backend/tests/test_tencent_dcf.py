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
