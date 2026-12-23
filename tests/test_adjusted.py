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


def test_the_200_line_covers_the_whole_chart_daily_and_weekly():
    """Daily shows 18 months, weekly 2.5 years, each with a full SMA 200 (owner, 2026-12-23: the weekly had none)."""
    assert [(c["display_months"], 200 in c["smas"]) for c in lv.TIMEFRAMES.values()] == [(18, True), (30, True)]
    for cfg in lv.TIMEFRAMES.values():
        days = int(float(cfg["fetch_period"].rstrip("y")) * lv.FETCH_DAYS_PER_YEAR) + lv.FETCH_EXTRA_DAYS
        idx = pd.date_range(end="2026-12-23", start=pd.Timestamp("2026-12-23") - pd.Timedelta(days=days), freq="B" if cfg["interval"] == "1d" else "W-MON")
        idx = idx[~idx.isin(idx[::25])] if cfg["interval"] == "1d" else idx          # about 10 holidays a year
        c = pd.Series(range(1, len(idx) + 1), index=idx, dtype=float)
        shown = lv.prepare(pd.DataFrame({k: c for k in ("Open", "High", "Low", "Close", "Volume")}), cfg)
        assert shown["SMA200"].notna().all() and shown.index[0] < pd.Timestamp("2026-12-23") - pd.DateOffset(months=cfg["display_months"]) + pd.Timedelta(days=8)
