import threading
import time

from app.services import dcf_defaults


def test_timeout_returns_without_waiting_and_reuses_pending_fetch(monkeypatch):
    release = threading.Event()
    calls = []

    def fetch(ticker):
        calls.append(ticker)
        release.wait(2)
        return {"revenue": 123}

    monkeypatch.setattr(dcf_defaults, "_yfinance_financials_raw", fetch)
    monkeypatch.setattr(dcf_defaults, "_financial_jobs", {})
    try:
        started = time.monotonic()
        assert dcf_defaults._yfinance_financials("timeout-test", timeout=0.02) == {}
        assert dcf_defaults._yfinance_financials("TIMEOUT-TEST", timeout=0.02) == {}
        assert time.monotonic() - started < 0.5
        assert calls == ["TIMEOUT-TEST"]
    finally:
        release.set()
    assert dcf_defaults._yfinance_financials("TIMEOUT-TEST", timeout=1) == {"revenue": 123}
