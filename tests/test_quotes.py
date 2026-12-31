"""Today's candle the stdist way (owner, 2026-12-21): Tradier, else Yahoo with its blank close filled."""
import json
from datetime import datetime, timedelta

import pandas as pd
import pytest

import pricefeed
import quotes

NOW = datetime(2026, 12, 21, 19, 0, tzinfo=quotes.NY)          # Monday, after the close


def _daily(blank=True):
    idx = pd.to_datetime(["2026-12-17", "2026-12-18", "2026-12-21"])
    return pd.DataFrame({"Open": [14.0, 14.77, 15.23], "High": [14.93, 15.41, 17.55], "Low": [13.9, 14.67, 15.07],
                         "Close": [14.8, 15.12, float("nan") if blank else 17.4], "Volume": [393900, 1954600, 1586361.0]},
                        index=idx)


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
    trad["quotes"]["quote"]["symbol"] = "BRK/B"
    monkeypatch.setattr(pricefeed, "_get", lambda url, params, *a, **k: asked.append(params) or (json.dumps(
        trad if "tradier" in url else {"c": 17.3, "t": int(NOW.timestamp())}), {}))
    assert quotes.tradier_quote("BRK-B", NOW.date())["volume"] == 1600000 and asked[0]["symbols"] == "BRK/B"    # Tradier's spelling
    trad["quotes"]["quote"]["symbol"] = "LYNX"
    df = quotes.today_candle("LYNX", _daily(), NOW)
    assert list(df.iloc[-1]) == [15.2, 17.6, 15.0, 17.5, 1600000] and len(df) == 3
    trad["quotes"]["quote"]["close"] = 17.45                    # after the close: the official one, not the last trade
    assert quotes.today_candle("LYNX", _daily(), NOW)["Close"].iloc[-1] == 17.45
    trad["quotes"]["quote"]["trade_date"] = ms - 3 * 86400000    # an old quote: not a candle; Finnhub's close then
    df = quotes.today_candle("LYNX", _daily(), NOW)
    assert df["Close"].iloc[-1] == 17.3 and df["High"].iloc[-1] == 17.55
    assert quotes.today_candle("LYNX", _daily(blank=False), NOW)["Close"].iloc[-1] == 17.4   # Yahoo's own close kept


def test_week_rebuilt_from_its_days():
    days = _daily(blank=False)
    wk = pd.DataFrame({"Open": [14.0, 15.23], "High": [15.41, 16.0], "Low": [13.9, 15.0], "Close": [15.12, float("nan")],
                       "Volume": [3e6, 1e6]}, index=pd.to_datetime(["2026-12-15", "2026-12-21"]))
    out = pricefeed.week_from_days(wk, days)
    assert list(out.iloc[-1]) == [15.23, 17.55, 15.07, 17.4, 1586361.0] and out.iloc[0]["Close"] == 15.12


def test_blank_close_still_filled_after_midnight_new_york(monkeypatch):
    """11 PM Central is already Tuesday in New York: Monday's candle stays, until Tuesday's open."""
    monkeypatch.setattr(quotes, "_secret", lambda n: None)
    monkeypatch.setattr(quotes, "yahoo_price", lambda t: 17.49)
    at = lambda *a: quotes.today_candle("LYNX", _daily(), datetime(*a, tzinfo=quotes.NY)).index[-1].date().isoformat()
    assert at(2026, 12, 22, 0, 54) == "2026-12-21" and at(2026, 12, 22, 9, 29) == "2026-12-21"
    assert at(2026, 12, 22, 9, 31) == "2026-12-18"                      # the last price is Tuesday's now
    assert quotes._still_last(datetime(2026, 12, 18).date(), datetime(2026, 12, 20, 12, tzinfo=quotes.NY))      # Sunday
    christmas = datetime(2026, 12, 25, 12, tzinfo=quotes.NY)
    assert quotes._still_last(datetime(2026, 12, 24).date(), christmas) and not quotes._still_last(datetime(2026, 12, 23).date(), christmas)


def test_a_new_week_yahoo_has_no_bar_for_yet_is_added():
    days = _daily(blank=False)
    wk = pd.DataFrame({"Open": [14.0], "High": [15.41], "Low": [13.9], "Close": [15.12], "Volume": [3e6]}, index=pd.to_datetime(["2026-12-14"]))
    out = pricefeed.week_from_days(wk, days)
    assert list(out.index.strftime("%m-%d")) == ["12-14", "12-21"] and out["Close"].iloc[-1] == 17.4


def test_a_skipped_friday_also_mends_that_weeks_bar():
    days = pd.DataFrame({"Open": 1.0, "High": 2.0, "Low": 1.0, "Close": 1.5, "Volume": 10.0}, index=pd.bdate_range("2026-12-07", "2026-12-21"))
    wk = pd.DataFrame({"Open": 1.0, "High": 9.0, "Low": 1.0, "Close": 1.4, "Volume": [50.0, 40.0]}, index=pd.to_datetime(["2026-12-07", "2026-12-14"]))
    out = pricefeed.week_from_days(wk, days)
    assert out["Close"].tolist() == [1.5, 1.5, 1.5] and out["Volume"].tolist() == [50, 50, 10]
    assert pricefeed.week_from_days(wk.assign(Volume=60.0), days)["Close"].tolist() == [1.4, 1.4, 1.5]       # the days lack one: Yahoo's bar


def _history(factor=1.0):
    days, _ = pricefeed.sessions(datetime(2026, 11, 2).date(), datetime(2026, 12, 23).date())
    c = pd.Series(100.0, index=pd.DatetimeIndex(days, tz="America/New_York"))
    return pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Adj Close": c * factor, "Volume": 1000.0})


@pytest.mark.parametrize("where", ["row gone", "row blank"])
def test_a_day_yahoo_lacks_is_filled_adjusted_and_said(monkeypatch, where):
    """Owner, 2026-12-23: every ticker lacked 12/22 the next morning, so the change was measured from 12/21."""
    import spy_qqq_levels as lv
    monkeypatch.setattr(pricefeed, "ny_today", lambda: datetime(2026, 12, 23).date())
    monkeypatch.setattr(pricefeed, "yahoo_first_trade", lambda t: datetime(2026, 11, 2).date())
    pricefeed._memo.clear()
    full, day = _history(0.5), pd.Timestamp("2026-12-22", tz="America/New_York")
    bars = full.drop(day) if where == "row gone" else full.assign(**{k: full[k].where(full.index != day) for k in full})
    monkeypatch.setattr("yfinance.Ticker", lambda t: type("T", (), {"history": lambda self, **k: bars})())
    monkeypatch.setattr(quotes, "_secret", lambda n: "T" if n == "TRADIER_TOKEN" else None)
    row = {"date": "2026-12-22", "open": 100.5, "high": 102.0, "low": 99.0, "close": 101.0, "volume": 900}
    monkeypatch.setattr(pricefeed, "_get", lambda *a, **k: (json.dumps({"history": {"day": row}}), {}))
    df = lv.fetch_data("NVDA", "2y", "1d", keep_blank_close=True)
    assert df.loc["2026-12-22"].tolist() == [50.25, 51, 49.5, 50.5, 900] and len(df) == len(full)
    assert df.attrs["notes"] == ["12/22/2026: missing at Yahoo, filled from Tradier for NVDA"] and not df.attrs["problems"]
    pricefeed._memo.clear()
    monkeypatch.setattr(quotes, "_secret", lambda n: None)
    monkeypatch.setattr(pricefeed, "hourly_bars", lambda *a: {})
    df = lv.fetch_data("NVDA", "2y", "1d", keep_blank_close=True)
    assert "NO PRICE" in df.attrs["problems"][0] and len(df) == len(full) - 1
    monkeypatch.setattr(pricefeed, "repair", lambda *a, **k: 1 / 0)
    assert "check for missing days failed" in lv.fetch_data("NVDA", "2y", "1d").attrs["problems"][0]


def test_todays_blank_close_is_left_for_todays_candle(monkeypatch):
    monkeypatch.setattr(pricefeed, "ny_today", lambda: datetime(2026, 12, 23).date())
    df = _history()
    df.loc[df.index[-1], "Close"] = float("nan")
    monkeypatch.setattr(quotes, "_secret", lambda n: None)
    out = quotes.whole("NVDA", df, (df.index[0] - timedelta(days=1)).date())
    assert out.equals(df) and not out.attrs["notes"] and not out.attrs["problems"]


def test_spy_asks_the_common_code_for_the_history_file_with_the_secret(monkeypatch):
    """SPY and QQQ: finished days from updateHistData's .csv file (owner, 2026-12-23)."""
    seen = {}

    def repair(bars, **kw):
        seen.update(kw)
        return {}, pricefeed.Report(files={"SPY": "updateHistData's file ends 12/18/2026: newer days are Yahoo's"})
    monkeypatch.setattr(pricefeed, "repair", repair)
    monkeypatch.setenv("INDEXSTRATS_TOKEN", "k")
    df = pd.DataFrame({c: [1.0] for c in pricefeed.FIELDS}, index=pd.DatetimeIndex(["2026-12-22"]))
    out = quotes.whole("SPY", df, None)
    assert seen["history"] is True and seen["file_token"] == "k" and "ends 12/18/2026" in out.attrs["notes"][0]


def test_after_hours_is_the_last_trade_after_the_close(monkeypatch):
    """The AH line (owner, 2026-12-23): Tradier's one-minute bars after the close; its quote stays on the official close."""
    monkeypatch.setattr(quotes, "_secret", lambda n: "t")
    at = lambda d, h, m=0: datetime(2026, 12, d, h, m, tzinfo=quotes.NY)
    asked = []
    bars = [{"time": "2026-12-21T16:00:00", "close": 17.45}, {"time": "2026-12-21T16:31:00", "close": 17.9}, {"time": "2026-12-21T17:02:00", "close": 18.1}]
    answer = {"series": {"data": bars}}
    monkeypatch.setattr(pricefeed, "_get", lambda url, params, *a, **k: asked.append(params) or (json.dumps(answer), {}))
    got = quotes.after_hours("BRK-B", at(21, 18))
    assert got == {"price": 18.1, "at": at(21, 17, 2), "kind": "AH"} and asked[0]["symbol"] == "BRK/B" and asked[0]["session_filter"] == "all"
    assert asked[0]["start"] == "2026-12-21 16:00" and asked[0]["end"] == "2026-12-21 20:00"
    assert quotes.after_hours("LYNX", at(22, 1))["price"] == 18.1                    # the night after: still that evening's
    assert asked[-1]["start"] == "2026-12-21 16:00"
    bars.append({"time": "2026-12-21T17:03:00", "close": 0.18})                      # a bad print is skipped
    assert quotes.after_hours("LYNX", at(21, 18))["price"] == 18.1
    asked.clear()
    assert quotes.after_hours("LYNX", at(21, 15)) is None                            # the session is open
    assert quotes.after_hours("^GSPC", at(21, 18)) is None and quotes.after_hours("^GSPC", at(22, 5)) is None and not asked   # an index
    quotes.after_hours("LYNX", at(24, 14))                                           # Christmas Eve closes at 1 PM
    assert asked[0]["start"] == "2026-12-24 13:00"
    for empty in ({"series": None}, {"series": {"data": bars[0]}}):                  # no trade yet; one bar comes without a list
        answer = empty
        assert quotes.after_hours("LYNX", at(21, 18)) is None


def test_tradiers_daily_bar_when_its_quote_is_cleared_and_yahoo_lacks_the_day(monkeypatch):
    monkeypatch.setattr(quotes, "_secret", lambda n: "t" if n == "TRADIER_TOKEN" else None)
    monkeypatch.setattr(quotes, "tradier_quote", lambda t, s: None)
    row = {"Open": 15.2, "High": 17.6, "Low": 15.0, "Close": 17.5, "Volume": 1.6e6}
    asked = []
    monkeypatch.setattr(pricefeed, "tradier_bars", lambda asks, token: asked.append(asks) or {t: {ds[0]: row} for t, ds in asks.items()})
    df = quotes.today_candle("LYNX", _daily().iloc[:-1], NOW)
    assert df.index[-1] == pd.Timestamp("2026-12-21") and df.iloc[-1].to_dict() == row and len(asked) == 1
    quotes.today_candle("LYNX", _daily().iloc[:-1], NOW.replace(hour=11))            # not during the session
    assert len(asked) == 1
    df = quotes.today_candle("LYNX", _daily(blank=False), NOW)                       # before Yahoo's own row: its volume is low that evening
    assert df["Volume"].iloc[-1] == 1.6e6 and len(asked) == 2 and df.index.is_unique


def test_after_the_close_finviz_comes_before_yahoo(monkeypatch):
    """Owner, 2026-12-23: Tradier, Finviz, Yahoo in every job; Finviz's numbers have no date, so only after the close."""
    monkeypatch.setattr(quotes, "_secret", lambda n: "k" if n == "FINVIZ_AUTH" else None)
    monkeypatch.setattr(quotes, "tradier_quote", lambda *a: None)
    monkeypatch.setattr(quotes, "yahoo_price", lambda t: 17.0)
    asked = []
    fv = {"open": 17.0, "high": 18.0, "low": 16.0, "close": 17.6, "volume": 5e6}
    monkeypatch.setattr(pricefeed, "finviz_quotes", lambda names, key, get=None: asked.append(names) or {"LYNX": dict(fv)})
    df = quotes.today_candle("LYNX", _daily(), NOW)
    assert df["Close"].iloc[-1] == 17.6 and df["Volume"].iloc[-1] == 5e6 and df.index[-1].date() == NOW.date()
    quotes.today_candle("LYNX", _daily(), NOW.replace(hour=11))
    assert len(asked) == 1
    old = _daily()[lambda d: d.index < pd.Timestamp(NOW.date())].iloc[-1]
    whole = dict(fv)
    fv.update({k: float(old[k.title()]) for k in ("open", "high", "low", "close")})      # the day before's four prices again: no trade today
    assert quotes.finviz_day("LYNX", NOW.date(), NOW, _daily()) is None
    fv.update(whole)
    fv["volume"] = None                                                 # no trade today: an older day's numbers
    assert quotes.today_candle("LYNX", _daily(), NOW)["Close"].iloc[-1] == 17.0


def test_premarket_is_the_last_trade_from_4_am_to_the_open(monkeypatch):
    """The Pre line (owner, 2026-12-31): the same bars, from 4 AM New York to the 9:30 open of a session day."""
    monkeypatch.setattr(quotes, "_secret", lambda n: "t")
    at = lambda d, h, m=0: datetime(2026, 12, d, h, m, tzinfo=quotes.NY)
    asked = []
    bars = [{"time": "2026-12-22T04:00:00", "close": 18.3}, {"time": "2026-12-22T08:05:00", "close": 18.6}, {"time": "2026-12-22T09:30:00", "close": 19.9}]
    monkeypatch.setattr(pricefeed, "_get", lambda url, params, *a, **k: asked.append(params) or (json.dumps({"series": {"data": bars}}), {}))
    for now in (at(22, 4), at(22, 8, 15), at(22, 9, 29)):
        assert quotes.after_hours("LYNX", now) == {"price": 18.6, "at": at(22, 8, 5), "kind": "Pre"}     # never the opening minute
    assert asked[0]["start"] == "2026-12-22 04:00" and asked[0]["end"] == "2026-12-22 09:29"
    assert quotes.after_hours("LYNX", at(22, 9, 30)) is None                         # open
    asked.clear()
    quotes.after_hours("LYNX", at(25, 8))                                            # Christmas: still the 24th's evening
    quotes.after_hours("LYNX", at(27, 8))                                            # a Sunday too
    assert [q["start"] for q in asked] == ["2026-12-24 13:00"] * 2
    quotes.after_hours("LYNX", at(24, 8))                                            # the half day's premarket
    assert asked[-1]["start"] == "2026-12-24 04:00"
    bars[:] = []
    assert quotes.after_hours("LYNX", at(22, 5)) is None                             # nothing traded yet: no line, not last night's


def test_no_candle_of_today_before_the_open(monkeypatch):
    """2026-12-31: the premarket line's change needs the last official close, so nothing dated today may come before 9:30."""
    monkeypatch.setattr(quotes, "_secret", lambda n: "t")
    days = pd.DatetimeIndex(["2026-12-29", "2026-12-30", "2026-12-31"])
    df = pd.DataFrame({c: [736.0, 729.61, 728.95] for c in pricefeed.FIELDS}, index=days)
    quote = dict(open=728.0, high=729.0, low=727.0, price=728.95, volume=5.0, day=days[-1].date(), opened=True)
    monkeypatch.setattr(pricefeed, "tradier_quotes", lambda *a, **k: {"SPY": quote})
    for rows in (df, df.iloc[:2]):
        out = quotes.today_candle("SPY", rows, datetime(2026, 12, 31, 9, 18, tzinfo=quotes.NY))
        assert list(out.index) == list(days[:2]) and out["Close"].iloc[-1] == 729.61
    assert quotes.today_candle("SPY", df.iloc[:2], datetime(2026, 12, 31, 9, 31, tzinfo=quotes.NY))["Close"].iloc[-1] == 728.95
    coin = quotes.today_candle("BTC-USD", df, datetime(2026, 12, 31, 9, 18, tzinfo=quotes.NY))
    assert coin.index[-1] == days[-1]                                                # trades all night: its candle of today stays


def test_todays_spx_and_vix_candle_is_tradiers(monkeypatch):
    """Yahoo's ^SPX and ^VIX are 15 minutes late (owner, 2026-12-31): today's candle from Tradier's SPX / VIX, history and volume Yahoo's."""
    now = datetime(2026, 12, 31, 10, 30, tzinfo=quotes.NY)
    asked = []

    def get(url, params, headers=None, timeout=None):
        asked.append(params["symbols"])
        q = {"symbol": params["symbols"], "last": 7295.25, "open": 7314.37, "high": 7322.6, "low": 7280.3, "prevclose": 7331.44, "volume": 0,
             "trade_date": int(now.timestamp() * 1000)}
        return json.dumps({"quotes": {"quote": q}}), {}
    monkeypatch.setenv("TRADIER_TOKEN", "x")
    monkeypatch.setattr(pricefeed, "_get", get)
    days = pd.DatetimeIndex(["2026-12-30", "2026-12-31"])
    yahoo = pd.DataFrame({"Open": [7397.0, 7314.0], "High": [7401.0, 7322.0], "Low": [7300.0, 7281.0], "Close": [7331.44, 7286.62],
                          "Volume": [4e9, 1.5e8]}, index=days)
    for ticker, symbol in (("^SPX", "SPX"), ("^GSPC", "SPX"), ("^VIX", "VIX")):
        out = quotes.today_candle(ticker, yahoo, now)
        assert asked.pop() == symbol and list(out.iloc[-1]) == [7314.37, 7322.6, 7280.3, 7295.25, 1.5e8]
        assert out.iloc[0].equals(yahoo.iloc[0])
    early = now.replace(hour=9, minute=20)
    assert len(quotes.today_candle("^SPX", yahoo, early)) == 1 and not asked                       # no S&P 500 candle before the open
    assert quotes.today_candle("^VIX", yahoo, early)["Close"].iloc[-1] == 7295.25 and asked.pop() == "VIX"      # the VIX moves from 3:15 AM
    assert quotes.today_candle("^NDX", yahoo, now)["Close"].iloc[-1] == 7286.62 and not asked      # Yahoo's, as before


def test_an_index_can_be_typed_without_its_caret():
    assert [quotes.yahoo_ticker(t) for t in (" spx", "VIX", "^GSPC", "ndx", "nvda ")] == ["^SPX", "^VIX", "^GSPC", "^NDX", "NVDA"]


def test_spx_is_yahoos_when_tradier_has_nothing_usable(monkeypatch):
    """No answer, yesterday's quote, or one without open / high / low (as in the evening): Yahoo's candle stays."""
    now = datetime(2026, 12, 31, 10, 30, tzinfo=quotes.NY)
    monkeypatch.setenv("TRADIER_TOKEN", "x")
    yahoo = pd.DataFrame({"Open": [7397.0, 7314.0], "High": [7401.0, 7322.0], "Low": [7300.0, 7281.0], "Close": [7331.44, 7286.62],
                          "Volume": [4e9, 1.5e8]}, index=pd.DatetimeIndex(["2026-12-30", "2026-12-31"]))
    whole = {"symbol": "SPX", "last": 7295.25, "open": 7314.37, "high": 7322.6, "low": 7280.3, "trade_date": int(now.timestamp() * 1000)}
    for q in (None, {**whole, "trade_date": whole["trade_date"] - 86_400_000}, {**whole, "open": None, "high": None, "low": None}):
        def get(*a, **k):
            if q is None:
                raise OSError("down")
            return json.dumps({"quotes": {"quote": q}}), {}
        monkeypatch.setattr(pricefeed, "_get", get)
        assert quotes.today_candle("^SPX", yahoo, now).equals(yahoo)


def test_the_30_second_check_runs_4_am_to_8_pm_on_trading_days():
    at = lambda d, h, m=0: datetime(2026, 12, d, h, m, tzinfo=quotes.NY)
    assert [quotes.prices_move(at(31, h)) for h in (3, 4, 12, 19, 20)] == [False, True, True, True, False]
    assert not quotes.prices_move(at(25, 12)) and not quotes.prices_move(at(26, 12))      # holiday, Saturday
    assert [quotes.in_session(at(31, h, m)) for h, m in ((9, 29), (9, 30), (16, 0), (16, 1))] == [False, True, True, False]


def test_live_update_is_the_newest_candle_only():
    """Owner, 2026-12-31: the check redraws only the candle; the script holds no tag, or st.html would drop it."""
    import charts
    days = pd.bdate_range(end="2026-12-31", periods=40)
    df = pd.DataFrame({"Open": 100.0, "High": 103.0, "Low": 99.0, "Close": 102.0, "Volume": 1e6}, index=days)
    df.iloc[-1] = [100.0, 104.0, 99.5, 103.02, 3e6]
    df = df.assign(VolAvg20=1.5e6, ST=95.0, STtrend=1)
    ah = {"price": 110.0, "at": NOW, "kind": "AH", "close": 103.02}
    u = charts.live_update(df, {"EMA(9)": df["Close"], 21: df["Close"] * float("nan")}, ah, "NVDA Daily")
    assert (u["open"], u["high"], u["low"], u["close"]) == (100.0, 104.0, 99.5, 103.02) and "+1.00%" in u["text"] and "2.00x; 31/12/26" in u["text"]
    assert u["lines"] == {"EMA(9)": 103.02, "SMA(21)": None, "Supertrend bull": 95.0, "Supertrend bear": None}
    assert u["vol"][0] == 2.0 and u["ah"]["text"] == "<b>AH 110.00</b>" and pd.Timestamp(u["t"], unit="ms") == days[-1]
    script = charts.live_script({"Daily": u})
    assert script.count("<") == 2 and "NaN" not in script
    page = charts.chart_html(df, "NVDA Daily – zones", [], [], {}, False)
    assert 'u.key !== "NVDA Daily"' in page
