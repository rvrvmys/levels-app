"""levels-app draws its SMAs, zones and chart from dividend-adjusted bars, never raw (as traded) ones."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import spy_qqq_levels as lv  # noqa: E402


@pytest.fixture(autouse=True)
def _no_missing_day_check(monkeypatch):
    import quotes
    monkeypatch.setattr(quotes, "whole", lambda ticker, df, start: df)     # made-up bars; the check: test_quotes.py


def _bars():
    idx = pd.bdate_range("2026-01-05", periods=3, tz="America/New_York")
    c = pd.Series([100.0, 102.0, 104.0], index=idx)
    return pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c,
                         "Adj Close": [98.0, 100.0, 104.0], "Volume": 100.0}, index=idx)


def test_fetch_data_returns_adjusted_bars(monkeypatch):
    import yfinance

    class FakeTicker:
        def __init__(self, t):
            pass

        def history(self, **kw):
            assert kw.get("auto_adjust") is False      # Adj Close is needed to scale the bars here
            return _bars()

    monkeypatch.setattr(yfinance, "Ticker", FakeTicker)
    df = lv.fetch_data("SPY", "2y", "1d")
    assert df["Close"].tolist() == [98.0, 100.0, 104.0]
    assert df["High"].iloc[0] == pytest.approx(101 * 0.98)
    assert df["Close"].iloc[-1] == 104.0 and df["Volume"].tolist() == [100.0] * 3
    assert df.index.tz is None


def test_adjust_is_idempotent_and_skips_bars_without_adj_close():
    once = lv.adjust(_bars())
    assert lv.adjust(once).equals(once)
    plain = _bars().drop(columns="Adj Close")
    assert lv.adjust(plain).equals(plain)


def test_fetch_uses_dates_not_period(monkeypatch):
    """Owner, 2026-12-19: start / end dates, not period= (Yahoo can serve period queries a session behind)."""
    import sys, types
    from datetime import date
    import spy_qqq_levels as lv
    seen = {}

    class T:
        def __init__(self, t):
            pass

        def history(self, **kw):
            seen.update(kw)
            idx = pd.bdate_range("2025-01-01", periods=3)
            return pd.DataFrame({"Open": 1.0, "High": 2.0, "Low": 0.5, "Close": 1.5, "Adj Close": 1.5, "Volume": 1}, index=idx)

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=T))
    df = lv.fetch_data("SPY", "2y", "1d")
    assert "period" not in seen and seen["interval"] == "1d" and seen["auto_adjust"] is False
    assert (date.today() - date.fromisoformat(seen["start"])).days == 800
    assert date.fromisoformat(seen["end"]) > date.today() and len(df) == 3
