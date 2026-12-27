"""levels-app draws its SMAs, zones and chart from dividend-adjusted bars, never raw (as traded) ones."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import charts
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
    assert (date.today() - date.fromisoformat(seen["start"])).days == 765
    assert date.fromisoformat(seen["end"]) > date.today() and len(df) == 3


def test_what_each_chart_shows_and_a_full_daily_200_line():
    """Daily shows 18 months with a full SMA 200, weekly all of its 3 years without one (owner, 2026-12-23)."""
    daily, weekly = lv.TIMEFRAMES["Daily"], lv.TIMEFRAMES["Weekly"]
    assert (daily["display_months"], weekly["display_months"], weekly["fetch_period"], weekly["smas"]) == (18, 36, "3y", [21, 35, 50])
    assert daily["fetch_period"] == weekly["fetch_period"]                   # the weekly bars are made from the days (owner, 2026-12-27)
    assert (charts.ZOOM_STEPS["daily"][-1], charts.ZOOM_STEPS["weekly"][-1]) == (18, 36)
    days = int(float(daily["fetch_period"].rstrip("y")) * lv.FETCH_DAYS_PER_YEAR) + lv.FETCH_EXTRA_DAYS
    idx = pd.date_range(end="2026-12-23", start=pd.Timestamp("2026-12-23") - pd.Timedelta(days=days), freq="B")
    c = pd.Series(1.0, index=idx[~idx.isin(idx[::25])])                       # about 10 holidays a year
    shown = lv.prepare(pd.DataFrame({k: c for k in ("Open", "High", "Low", "Close", "Volume")}), daily)
    assert shown["SMA200"].notna().all() and (shown.index[0] - pd.Timestamp("2025-06-23")).days < 8
