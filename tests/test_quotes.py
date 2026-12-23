"""Today's candle the stdist way (owner, 2026-12-21): Tradier, else Yahoo with its blank close filled."""
from datetime import datetime

import pandas as pd

import quotes

NOW = datetime(2026, 12, 21, 19, 0, tzinfo=quotes.NY)          # Monday, after the close


def _daily(blank=True):
    idx = pd.to_datetime(["2026-12-17", "2026-12-18", "2026-12-21"])
    return pd.DataFrame({"Open": [14.0, 14.77, 15.23], "High": [14.93, 15.41, 17.55], "Low": [13.9, 14.67, 15.07],
                         "Close": [14.8, 15.12, float("nan") if blank else 17.4], "Volume": [393900, 1954600, 1586361.0]},
                        index=idx)


class _R:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


def test_blank_close_filled_from_yahoo_price(monkeypatch):
    monkeypatch.delenv("TRADIER_TOKEN", raising=False)
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)
    monkeypatch.setattr(quotes, "_secret", lambda n: None)
    monkeypatch.setattr(quotes, "yahoo_price", lambda t: 17.49)
    df = quotes.today_candle("LYNX", _daily(), NOW)
    assert df.index[-1] == pd.Timestamp("2026-12-21") and df["Close"].iloc[-1] == 17.49 and df["Volume"].iloc[-1] == 1586361
    monkeypatch.setattr(quotes, "yahoo_price", lambda t: None)       # nothing to fill it with: dropped, as before
    assert quotes.today_candle("LYNX", _daily(), NOW).index[-1] == pd.Timestamp("2026-12-18")


def test_tradier_first_then_finnhub(monkeypatch):
    keys = {"TRADIER_TOKEN": "t", "FINNHUB_API_KEY": "f"}
    monkeypatch.setattr(quotes, "_secret", lambda n: keys.get(n))
    ms = int(NOW.timestamp() * 1000)
    trad = {"quotes": {"quote": {"open": 15.2, "high": 17.6, "low": 15.0, "last": 17.5, "volume": 1600000, "trade_date": ms}}}
    asked = []
    get = lambda url, **k: asked.append(k["params"]) or _R(trad if "tradier" in url else {"c": 17.3, "t": int(NOW.timestamp())})
    assert quotes.tradier_quote("BRK-B", NOW.date(), get)["volume"] == 1600000 and asked == [{"symbols": "BRK/B"}]    # Tradier's spelling
    df = quotes.today_candle("LYNX", _daily(), NOW, get)
    assert list(df.iloc[-1]) == [15.2, 17.6, 15.0, 17.5, 1600000] and len(df) == 3
    trad["quotes"]["quote"]["close"] = 17.45                    # after the close: the official one, not the last trade
    assert quotes.today_candle("LYNX", _daily(), NOW, get)["Close"].iloc[-1] == 17.45
    trad["quotes"]["quote"]["trade_date"] = ms - 3 * 86400000    # an old quote: not a candle; Finnhub's close then
    df = quotes.today_candle("LYNX", _daily(), NOW, get)
    assert df["Close"].iloc[-1] == 17.3 and df["High"].iloc[-1] == 17.55
    assert quotes.today_candle("LYNX", _daily(blank=False), NOW, get)["Close"].iloc[-1] == 17.4   # Yahoo's own close kept


def test_week_rebuilt_from_its_days():
    days = _daily(blank=False)
    wk = pd.DataFrame({"Open": [14.0, 15.23], "High": [15.41, 16.0], "Low": [13.9, 15.0], "Close": [15.12, float("nan")],
                       "Volume": [3e6, 1e6]}, index=pd.to_datetime(["2026-12-15", "2026-12-21"]))
    out = quotes.week_from_days(wk, days)
    assert list(out.iloc[-1]) == [15.23, 17.55, 15.07, 17.4, 1586361.0] and out.iloc[0]["Close"] == 15.12


def test_blank_close_still_filled_after_midnight_new_york(monkeypatch):
    """11 PM Central is already Tuesday in New York: Monday's candle stays, until Tuesday's open."""
    monkeypatch.setattr(quotes, "_secret", lambda n: None)
    monkeypatch.setattr(quotes, "yahoo_price", lambda t: 17.49)
    at = lambda *a: quotes.today_candle("LYNX", _daily(), datetime(*a, tzinfo=quotes.NY)).index[-1].date().isoformat()
    assert at(2026, 12, 22, 0, 54) == "2026-12-21" and at(2026, 12, 22, 9, 29) == "2026-12-21"
    assert at(2026, 12, 22, 9, 31) == "2026-12-18"                      # the last price is Tuesday's now
    assert quotes._still_last(datetime(2026, 12, 18).date(), datetime(2026, 12, 20, 12, tzinfo=quotes.NY))      # Sunday


def test_a_new_week_yahoo_has_no_bar_for_yet_is_added():
    days = _daily(blank=False)
    wk = pd.DataFrame({"Open": [14.0], "High": [15.41], "Low": [13.9], "Close": [15.12], "Volume": [3e6]}, index=pd.to_datetime(["2026-12-14"]))
    out = quotes.week_from_days(wk, days)
    assert list(out.index.strftime("%m-%d")) == ["12-14", "12-21"] and out["Close"].iloc[-1] == 17.4


def test_a_day_yahoo_skipped_comes_from_tradier_else_hourly_bars(monkeypatch):
    """Owner, 2026-12-23: every ticker lacked 12/22 the next morning, so the change was measured from 12/21."""
    now = datetime(2026, 12, 23, 10, 0, tzinfo=quotes.NY)
    days = pd.concat([_daily(blank=False), pd.DataFrame({"Open": 16.5, "High": 16.8, "Low": 15.9, "Close": 16.7, "Volume": 2e4}, index=pd.to_datetime(["2026-12-23"]))])
    days = pd.concat([pd.DataFrame({"Open": 14.0, "High": 14.0, "Low": 14.0, "Close": 14.0, "Volume": 1.0}, index=pd.bdate_range("2026-12-08", "2026-12-16")), days])
    monkeypatch.setattr(quotes, "_secret", lambda n: "T" if n == "TRADIER_TOKEN" else None)
    asked = []
    bar = {"date": "2026-12-22", "open": 17.4, "high": 18.1, "low": 16.4, "close": 16.58, "volume": 500000}

    def get(url, params, headers, timeout):
        asked.append(params)
        return _R({"history": {"day": bar}})
    got = quotes.fill_skipped_days("BRK-B", days, now, get)
    assert got.loc["2026-12-22"].tolist() == [17.4, 18.1, 16.4, 16.58, 500000] and got.index.is_monotonic_increasing
    assert asked == [{"symbol": "BRK/B", "interval": "daily", "start": "2026-12-22", "end": "2026-12-22"}]
    assert quotes.fill_skipped_days("X", got, now, get) is got and len(asked) == 1                    # nothing missing: nobody asked
    monkeypatch.setattr(quotes, "_secret", lambda n: None)
    monkeypatch.setattr(quotes, "hourly_days", lambda t, a, b: pd.DataFrame({k: [16.5] for k in days.columns}, index=pd.to_datetime(["2026-12-22"])))
    assert quotes.fill_skipped_days("X", days, now)["Close"].loc["2026-12-22"] == 16.5
    monkeypatch.setattr(quotes, "hourly_days", lambda t, a, b: pd.DataFrame())                          # a holiday, or both down
    assert quotes.fill_skipped_days("X", days, now) is days


def test_a_blank_close_waits_for_the_official_one_until_the_next_open(monkeypatch):
    monkeypatch.setattr(quotes, "_secret", lambda n: None)
    monkeypatch.setattr(quotes, "hourly_days", lambda t, a, b: pd.DataFrame({k: [16.5] for k in _daily().columns}, index=pd.to_datetime(["2026-12-21"])))
    days = pd.concat([pd.DataFrame({"Open": 14.0, "High": 14.0, "Low": 14.0, "Close": 14.0, "Volume": 1.0}, index=pd.bdate_range("2026-12-08", "2026-12-16")), _daily()])
    assert pd.isna(quotes.fill_skipped_days("X", days, datetime(2026, 12, 22, 8, 0, tzinfo=quotes.NY))["Close"].iloc[-1])
    assert quotes.fill_skipped_days("X", days, datetime(2026, 12, 22, 9, 40, tzinfo=quotes.NY))["Close"].iloc[-1] == 16.5


def test_a_skipped_friday_also_mends_that_weeks_bar():
    days = pd.DataFrame({"Open": 1.0, "High": 2.0, "Low": 1.0, "Close": 1.5, "Volume": 10.0}, index=pd.bdate_range("2026-12-07", "2026-12-21"))
    wk = pd.DataFrame({"Open": 1.0, "High": 9.0, "Low": 1.0, "Close": 1.4, "Volume": [50.0, 40.0]}, index=pd.to_datetime(["2026-12-07", "2026-12-14"]))
    out = quotes.week_from_days(wk, days)
    assert out["Close"].tolist() == [1.4, 1.5, 1.5] and out["Volume"].tolist() == [50, 50, 10]
    assert quotes.week_from_days(wk.assign(Volume=50.0), days)["Close"].tolist() == [1.4, 1.4, 1.5]       # Yahoo's bar is whole: kept
