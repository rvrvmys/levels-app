"""The 5-minute chart (owner, 2026-12-31): intraday.py, which knows nothing of the page."""
import json
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

import intraday
import pricefeed

AT = lambda d, h, m=0: datetime(2026, 12, d, h, m, tzinfo=intraday.NY)


def _day(d, n=78, price=100.0, volume=1000.0, vwap=None):
    at = pd.date_range(f"{d} 09:30", periods=n, freq="5min", tz=intraday.NY)
    return pd.DataFrame({"Open": price, "High": price + 1, "Low": price - 1, "Close": price + 0.5, "Volume": volume, "Vwap": vwap or price}, index=at)


def _answer(df, one=False):
    rows = [{"time": f"{t:%Y-%m-%dT%H:%M:%S}", **{k.lower(): v for k, v in r.items()}} for t, r in zip(df.index, df.to_dict("records"))]
    return json.dumps({"series": {"data": rows[0] if one else rows}}), {}


def test_it_stands_alone():
    """Owner: modular, so that another app can take it: only pricefeed of this repo, and no Streamlit."""
    text = Path(intraday.__file__).read_text(encoding="utf-8")
    assert not any(f"import {m}" in text for m in ("streamlit", "charts", "quotes", "app", "zone_tools", "spy_qqq_levels"))


def test_sessions_and_when_candles_move():
    assert intraday.sessions(AT(31, 9, 29), 2) == [date(2026, 12, 29), date(2026, 12, 30)]
    assert intraday.sessions(AT(31, 9, 30), 2) == [date(2026, 12, 30), date(2026, 12, 31)]
    assert intraday.sessions(AT(26, 12), 2) == [date(2026, 12, 23), date(2026, 12, 24)]                        # Saturday after Christmas
    assert [intraday.moving(AT(d, h, m)) for d, h, m in ((31, 9, 29), (31, 9, 30), (31, 16, 2), (31, 16, 3), (24, 13, 5), (25, 12, 0))] == [False, True, True, False, False, False]


def test_history_is_tradiers_and_a_day_it_lacks_yahoos(monkeypatch):
    days = intraday.sessions(AT(31, 11), intraday.FINE_DAYS)[:-1]
    assert len(days) == intraday.FINE_DAYS - 1
    asked = []

    def get(url, params, headers=None, timeout=None):
        asked.append(params)
        return _answer(pd.concat([_day(d, 42 if d in (date(2026, 12, 24), date(2026, 11, 27)) else 78) for d in days if d.day != 29] + [_day("2026-12-24", 47).iloc[42:]]))      # stale rows after a short day
    monkeypatch.setattr(pricefeed, "_get", get)
    monkeypatch.setattr(intraday, "yahoo", lambda t, p: pd.concat([_day(d, price=50.0) for d in days]).drop(columns="Vwap"))
    df, notes = intraday.history("^SPX", "SPX", "x", AT(31, 11))
    assert asked[0]["symbol"] == "SPX" and asked[0]["start"] == f"{days[0]} 09:30" and asked[0]["end"] == "2026-12-30 16:00" and len(asked) == 1
    n = df.groupby(df.index.date).size()
    assert list(n.index) == days and n[date(2026, 12, 24)] == 42 and n[date(2026, 11, 27)] == 42 and set(n.drop([date(2026, 12, 24), date(2026, 11, 27)])) == {78}
    assert set(df.loc["2026-12-29", "Open"]) == {50.0} and set(df.loc["2026-12-30", "Open"]) == {100.0} and notes == ["Intraday: 12/29 is not at Tradier, from Yahoo"]
    monkeypatch.setattr(intraday, "yahoo", lambda t, p: intraday.EMPTY)
    assert intraday.history("NVDA", "NVDA", "x", AT(31, 11))[1] == ["Intraday: nobody has 12/29, it is left out"]
    monkeypatch.setattr(pricefeed, "_get", lambda *a, **k: _answer(pd.concat([_day(d) for d in days[-2:]])))
    assert intraday.history("NEW", "NEW", "x", AT(31, 11))[1] == []                                              # listed two days ago
    monkeypatch.setattr(pricefeed, "_get", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    with pytest.raises(ValueError):
        intraday.history("NVDA", "NVDA", "x", AT(31, 11))
    monkeypatch.setattr(intraday, "yahoo", lambda t, p: pd.concat([_day(d) for d in days]))
    assert intraday.history("NVDA", "NVDA", "x", AT(31, 11))[1] == ["Intraday: Tradier did not answer, the finished days are Yahoo's (Show charts asks again)"]


def test_today_is_tradiers_then_yahoos_and_nothing_before_the_open(monkeypatch):
    monkeypatch.setattr(pricefeed, "_get", lambda *a, **k: _answer(_day("2026-12-31", 1), one=True))              # one row comes without its list
    monkeypatch.setattr(intraday, "yahoo", lambda t, p: pd.concat([_day("2026-12-30"), _day("2026-12-31", 3, price=50.0)]))
    assert intraday.today("NVDA", "NVDA", "x", AT(31, 9, 20)).empty and intraday.today("NVDA", "NVDA", "x", AT(26, 12)).empty
    assert list(intraday.today("NVDA", "NVDA", "x", AT(31, 9, 31))["Open"]) == [100.0]
    monkeypatch.setattr(pricefeed, "_get", lambda *a, **k: (json.dumps({"series": None}), {}))
    assert list(intraday.today("NVDA", "NVDA", "x", AT(31, 9, 45))["Open"]) == [50.0] * 3
    assert list(intraday.today("^NDX", None, "x", AT(31, 9, 45))["Open"]) == [50.0] * 3


def test_frame_vwap_and_the_change_on_the_day():
    a, b = _day("2026-12-29", vwap=101.0), _day("2026-12-30", vwap=99.0)
    b.iloc[1, b.columns.get_loc("Vwap")], b.iloc[1, b.columns.get_loc("Volume")] = 103.0, 3000.0
    today = _day("2026-12-31", 2).drop(columns="Vwap")
    df = intraday.frame("NVDA", pd.concat([a, b]), today, pd.DataFrame({"Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.4}, index=[pd.Timestamp("2026-12-30")]))
    assert list(df.loc["2026-12-30", "VWAP"].iloc[:2]) == [99.0, 102.0] and df["VWAP"].iloc[77] == 101.0             # starts again each day
    assert df["VWAP"].iloc[-1] == pytest.approx((101 + 99 + 100.5) / 3)                                             # no Vwap: the typical price
    assert df["Before"].iloc[-1] == 100.4 and df["Before"].iloc[78] == 100.5 and df.attrs["base"] == 156
    assert all(intraday.frame(t, a, today)["VWAP"].isna().all() for t in ("^SPX", "BTC-USD"))
    many = pd.concat([_day(d) for d in intraday.sessions(AT(31, 9), 12)])
    df = intraday.frame("NVDA", many, today)
    assert len(set(df.index.date)) == 10 and df["SMA(50)"].notna().all()


def test_the_page_piece_and_the_refresh():
    df = intraday.frame("NVDA", _day("2026-12-30"), _day("2026-12-31", 2))
    html = intraday.chart_div(df, "NVDA", [dict(low=99, high=101, color="#D32F2F", label="Supply 99.00–101.00", since=pd.Timestamp("2026-12-31"), blink=True)])
    script = html.split("<script>")[1].split("</script>")[0]
    assert "<br" not in script and "<span" not in script and "NaN" not in script              # st.html drops a script with a tag in it
    u = intraday.live_update(df, "NVDA")
    assert u["base"] == 78 and len(u["c"]) == 2 == len(u["lines"]["VWAP"]) and u["min"] == [510, 515] and u["day"][0] == "Dec 31"      # 8:30 Central
    assert "8:35 AM" in u["text"][1] and "+0.00%" in u["text"][1]


def test_finished_days_take_the_daily_bars_scale():
    """SPY went ex-dividend on 12/18/2026: the daily bars and zones before it are lower than the raw 5-minute candles."""
    past = pd.concat([_day(d) for d in ("2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21")])
    daily = pd.DataFrame({"Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.5}, index=pd.to_datetime(["2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21"]))
    daily.iloc[:2] *= 0.99675
    daily.iloc[1, [0, 3]] = [97.0, 90.0]                                            # a day where they disagree: the next day's scale
    df = intraday.as_daily(past, daily)
    assert df.loc["2026-12-16", "High"].iloc[0] == pytest.approx(101 * 0.99675) and df.loc["2026-12-16", "Vwap"].iloc[0] == pytest.approx(99.675)
    assert df.loc["2026-12-17", "High"].max() == pytest.approx(101 * 0.99675) and set(df.loc["2026-12-17", "Low"]) == {99.0}      # its own scale, but not past the day's high
    assert set(df.loc["2026-12-18":, "High"]) == {101.0} and set(df["Volume"]) == {1000.0}
    split = intraday.as_daily(past, daily.assign(**{c: v for c, v in zip(["Open", "High", "Low", "Close"], (50.0, 50.5, 49.5, 50.25))}))
    assert set(split["Open"]) == {50.0} and set(split["Volume"]) == {2000.0}
    assert intraday.as_daily(past, daily.iloc[:0]).equals(past) and intraday.as_daily(intraday.EMPTY, daily).empty


def test_a_half_delivered_day_and_a_failed_yahoo(monkeypatch):
    days = intraday.sessions(AT(31, 11), intraday.FINE_DAYS)[:-1]
    full = lambda d: 42 if d in (date(2026, 12, 24), date(2026, 11, 27)) else 78
    monkeypatch.setattr(pricefeed, "_get", lambda *a, **k: _answer(pd.concat([_day(d, 30 if d.day == 29 else full(d)) for d in days])))
    monkeypatch.setattr(intraday, "yahoo", lambda t, p: pd.concat([_day(d, full(d), price=50.0) for d in days]).drop(columns="Vwap"))
    df, notes = intraday.history("NVDA", "NVDA", "x", AT(31, 11))
    assert len(df.loc["2026-12-29"]) == 78 and set(df.loc["2026-12-29", "Open"]) == {50.0} and set(df.loc["2026-12-28", "Open"]) == {100.0}
    assert notes == ["Intraday: 12/29 is not whole at Tradier, from Yahoo"]
    monkeypatch.setattr(intraday, "yahoo", lambda t, p: (_ for _ in ()).throw(OSError("down")))
    df, notes = intraday.history("NVDA", "NVDA", "x", AT(31, 11))
    assert len(df.loc["2026-12-29"]) == 30 and notes == []


def test_longer_candles_are_joined_from_the_open_and_never_across_days():
    a = pd.concat([_day("2026-12-24", 42), _day("2026-12-30")])
    a["Close"], a["High"] = range(len(a)), [101.0] * 41 + [110.0] + [101.0] * 78
    n = lambda m: intraday.bars(a, m).groupby(lambda t: t.date()).size().tolist()
    assert [n(m) for m in intraday.KINDS] == [[42, 78], [14, 26], [7, 13], [1, 2]]
    four = intraday.bars(a, 240)
    assert [f"{t:%d %H:%M}" for t in four.index] == ["24 09:30", "30 09:30", "30 13:30"]
    assert list(four["Close"]) == [41, 42 + 47, 42 + 77] and list(four["High"]) == [110.0, 101.0, 101.0] and list(four["Volume"]) == [42000, 48000, 30000]
    assert list(four["Vwap"]) == [100.0] * 3 and intraday.bars(intraday.EMPTY, 240).empty
    hourly = _day("2026-12-29").iloc[::12]                                          # hourly candles start at 9:30 too
    assert [f"{t:%H:%M}" for t in intraday.bars(hourly, 240).index] == ["09:30", "13:30"]
    coin = pd.DataFrame({k: 1.0 for k in intraday.FIELDS}, index=pd.date_range("2026-12-30", periods=288, freq="5min", tz=intraday.NY))
    assert len(intraday.bars(coin, 240, False)) == 6


def test_the_four_hour_chart_goes_six_months_back(monkeypatch):
    days = intraday.sessions(AT(31, 11), intraday.LONG_DAYS)
    past = pd.concat([_day(d) for d in days[-5:-1]])
    lost = days[-30]
    monkeypatch.setattr(intraday, "yahoo", lambda t, p, i="5m": pd.concat([_day(d, price=50.0).iloc[::12] for d in days[:-1] if d != lost]).drop(columns="Vwap"))
    df, notes = intraday.longer("NVDA", past, now=AT(31, 11))
    assert notes == [f"4 hour: no whole hourly candles for {lost:%m/%d}, one candle for the whole day there"] and sorted(set(df.index.date)) == [d for d in days[:-1] if d != lost]
    assert set(df["Open"][df.index.date >= days[-5]]) == {100.0} and set(df["Open"][df.index.date < days[-5]]) == {50.0}      # the newest stay Tradier's
    daily = pd.DataFrame({"Open": 50.0, "High": 51.0, "Low": 49.0, "Close": 50.5, "Volume": 7.0}, index=pd.to_datetime(days[:-5]))
    g = intraday.frame("NVDA", df, intraday.EMPTY, daily, 240).loc[str(lost)]
    assert len(g) == 1 and g["Volume"].iloc[0] == 7 and g["Close"].iloc[0] == 50.5
    monkeypatch.setattr(intraday, "yahoo", lambda t, p, i="5m", *a: pd.concat([_day(d, price=50.0).iloc[::12][:2 if d == lost else 7] for d in days[:-1]]).drop(columns="Vwap"))
    df, notes = intraday.longer("NVDA", past, now=AT(31, 11))                                                 # two of the day's seven hours
    assert lost not in set(df.index.date) and f"{lost:%m/%d}" in notes[0]
    asked = []

    def flaky(t, p, i="5m", first=None, last=None):                                                          # the long answer lacks a day, asked alone it comes
        asked.append((p, first, last))
        return pd.concat([_day(d, price=50.0).iloc[::12] for d in days[:-1] if p is None or d != lost]).drop(columns="Vwap")
    monkeypatch.setattr(intraday, "yahoo", flaky)
    whole, notes = intraday.longer("NVDA", past, now=AT(31, 11))
    assert notes == [] and sorted(set(whole.index.date)) == days[:-1] and len(asked) == 2 and asked[1][1] <= lost <= asked[1][2] and not whole.index.duplicated().any()
    f = intraday.frame("NVDA", df, _day("2026-12-31", 2), minutes=240)
    assert len(set(f.index.date)) == 126 and (f.attrs["base"], f.attrs["minutes"], f.attrs["days"]) == (len(f) - 1, 240, (21, 63, 126)) and f["SMA(200)"].notna().all() and f["VWAP"].isna().all()
    u = intraday.live_update(f, "NVDA")
    assert u["key"] == "NVDA 4 hour" and len(u["c"]) == 1 and "4 hours" in intraday.chart_div(f, "NVDA", [])
    monkeypatch.setattr(intraday, "yahoo", lambda *a: (_ for _ in ()).throw(OSError("down")))
    df, notes = intraday.longer("NVDA", past, now=AT(31, 11))
    assert df is past and "failed (OSError)" in notes[0]


def test_a_coin_counts_calendar_days(monkeypatch):
    at = pd.date_range("2026-05-01", "2026-12-30 23:00", freq="h", tz=intraday.NY)
    coin = lambda i: pd.DataFrame({k: 1.0 for k in intraday.FIELDS}, index=i)
    monkeypatch.setattr(intraday, "yahoo", lambda *a: coin(at))
    past = coin(pd.date_range("2026-12-20", periods=288 * 11, freq="5min", tz=intraday.NY))
    df, notes = intraday.longer("BTC-USD", past, False, AT(31, 11))
    f = intraday.frame("BTC-USD", df, intraday.EMPTY, minutes=240, regular=False)
    assert notes == [] and len(set(f.index.date)) == 182 and f.attrs["days"] == (30, 91, 182) and f["SMA(50)"].notna().all()
    assert "var DAYS = [30, 91, 182]" in intraday.chart_div(f, "BTC-USD", [])


def test_the_four_hour_candle_changes_at_half_past_one(monkeypatch):
    past = pd.concat([_day(d) for d in intraday.sessions(AT(31, 11), 25)[:-1]])
    u = [intraday.live_update(intraday.frame("NVDA", past, _day("2026-12-31", n), minutes=240), "NVDA") for n in (1, 48, 49)]
    assert [len(x["c"]) for x in u] == [1, 1, 2] and len({(x["base"], x["first"], x["key"]) for x in u}) == 1 and u[2]["min"] == [510, 750]      # 8:30, 12:30 Central


def test_the_supertrend_is_the_daily_charts():
    import charts
    rng = pd.Series(range(400)).map(lambda i: 100 + 8 * __import__("math").sin(i / 23) + (i * 37 % 11) / 10)
    df = pd.DataFrame({"Open": rng, "High": rng + 1, "Low": rng - 1, "Close": rng + 0.3})
    a, b = intraday.supertrend(df), charts.supertrend(df)
    assert a.equals(b) and set(a["trend"].dropna()) == {1, -1}


def test_older_days_come_from_yahoo_for_the_long_averages(monkeypatch):
    days = intraday.sessions(AT(31, 11), intraday.WARM_DAYS)[:-1]
    full = lambda d: 42 if d in (date(2026, 12, 24), date(2026, 11, 27)) else 78
    monkeypatch.setattr(pricefeed, "_get", lambda *a, **k: _answer(pd.concat([_day(d, full(d)) for d in days[-24:]])))
    monkeypatch.setattr(intraday, "yahoo", lambda t, p: pd.concat([_day(d, 9 if d == days[3] else full(d), price=50.0) for d in days]).drop(columns="Vwap"))
    df, notes = intraday.history("NVDA", "NVDA", "x", AT(31, 11))
    assert notes == [] and sorted(set(df.index.date)) == [d for d in days if d != days[3]]                      # nine candles are no day
    assert {d for d in days if (df["Open"][df.index.date == d] == 100.0).any()} == set(days[-24:])
    for minutes in (5, 15, 30):
        f = intraday.frame("NVDA", df, _day("2026-12-31", 3), minutes=minutes)
        assert f["SMA(200)"].notna().all() and f["EMA(21)"].notna().all() and (f["Supertrend bull"].notna() | f["Supertrend bear"].notna()).all()


def test_marks_go_to_the_page_and_with_every_refresh():
    df, mark = intraday.frame("NVDA", _day("2026-12-30"), _day("2026-12-31", 2)), [dict(name="D.ST", price=104.5)]
    script = intraday.chart_div(df, "NVDA", [], marks=mark)
    assert '"D.ST", "price": 104.5' in script and intraday.live_update(df, "NVDA", mark)["marks"] == mark + df.attrs["marks"]
    assert intraday.live_update(df, "NVDA")["trends"] == df.attrs["trends"]


def test_opening_range_and_previous_day():
    daily = pd.DataFrame({"Open": [99.0, 100, 100], "High": [103.0, 104, 109], "Low": [97.0, 98, 99], "Close": [100.0, 101, 102], "Volume": 1.0}, index=pd.to_datetime(["2026-12-29", "2026-12-30", "2026-12-31"]))
    prev = intraday.previous_day(daily, date(2026, 12, 31))
    assert prev == dict(day=date(2026, 12, 30), high=104.0, low=98.0, close=101.0) and intraday.previous_day(daily.iloc[:0], date(2026, 12, 31)) is None
    assert intraday.previous_day(daily, date(2027, 1, 1))["day"] == date(2026, 12, 31)
    one, two = (intraday.frame("NVDA", _day("2026-12-30"), _day("2026-12-31", n)) for n in (1, 2))
    for late in (_day("2026-12-31", 2), _day("2026-12-31", 2).iloc[:0]):                                                       # ahead of the open too: the last session's, as on the daily chart (owner, 2027-01-01)
        f = intraday.frame("NVDA", pd.concat([_day("2026-12-29"), _day("2026-12-30")]), late, daily, today_=date(2026, 12, 31))
        mark = next(m for m in f.attrs["marks"] if m["name"] == "PDH")
        assert mark["price"] == 104.0 and mark["start"] == (156 if len(late) else 155)                                         # then from the last candle on, not over that day's own candles
    assert intraday.day_levels(one, None) == []                                                                             # the first candle is not done
    assert [(m["name"], m["price"], m["start"]) for m in intraday.day_levels(two, prev)] == [
        ("ORB H", two["High"].iloc[78], 78), ("ORB L", two["Low"].iloc[78], 78), ("PDH", 104.0, 78), ("PDL", 98.0, 78), ("PDC", 101.0, 78)]
    assert [m["name"] for m in intraday.day_levels(two, prev, regular=False)] == ["PDH", "PDL", "PDC"]


def test_volume_bars_follow_the_daily_charts_rules():
    import charts
    import numpy as np
    rng = np.random.default_rng(1)
    for o, h, l, c in rng.uniform(1, 9, (3000, 4)):
        h, l = max(o, h, l, c), min(o, h, l, c)
        assert intraday.volume_side(o, h, l, c) == charts.volume_side(o, h, l, c)
    assert (intraday.VOL_BARS, intraday.VOL_MIN, intraday.UP, intraday.DOWN) == (charts.VOL_AVG_BARS, charts.VOL_MIN, charts.UP, charts.DOWN)
    assert (intraday.TREND_COLORS, intraday.PREV_COLOR) == (charts.TREND_COLORS, charts.PREV_COLOR)
    past, now = _day("2026-12-30"), _day("2026-12-31", 2)
    now.iloc[-1, now.columns.get_loc("Volume")] = 3 * float(past["Volume"].iloc[-1])
    now.iloc[-1, [now.columns.get_loc(k) for k in ("Open", "High", "Low", "Close")]] = [100.0, 102.0, 100.0, 102.0]
    f = intraday.frame("NVDA", past, now)
    share, s = f["Volume"].iloc[-1] / f["Volume"].iloc[-20:].mean(), intraday._series(f)
    assert s["vy"][-1] == round(share, 2) and s["vc"][-1] == intraday.UP and f"Rel Vol: {share:.2f}x; Vol: " in s["text"][-1]
    assert set(intraday._series(intraday.frame("^SPX", past, now))["vy"]) == {None} and "height:560px" in intraday.chart_div(intraday.frame("^SPX", past, now), "^SPX", [])


def _path(points, n):
    """Candles whose lows run through (candle, low) points."""
    import numpy as np
    low = np.interp(range(n), *zip(*points))
    return pd.DataFrame({"Open": low + 0.5, "High": low + 1.0, "Low": low, "Close": low + 0.5}, index=pd.date_range("2026-01-01", periods=n))


def test_trend_lines():
    up = _path([(0, 110), (10, 100), (20, 112), (30, 102), (40, 114), (50, 104), (60, 116)], 61)
    line = next(t for t in intraday.trend_lines(up) if t["side"] == "up")
    assert line["x0"] == 10 and line["y0"] == 100 and abs(line["slope"] - 0.1) < 1e-9 and line["touches"] == 3
    down = 300 - up.rename(columns={"High": "Low", "Low": "High"})                                                          # upside down: the falling one
    other = next(t for t in intraday.trend_lines(down) if t["side"] == "down")
    assert other["y0"] == 200 and abs(other["slope"] + 0.1) < 1e-9 and other["touches"] == 3
    assert line["crossed"] is None
    crossed = lambda n, keep=5: [t["crossed"] for t in intraday.trend_lines(pd.concat([up, _path([(0, 104), (1, 104)], n)]), keep) if (t["side"], t["y0"], round(t["slope"], 9)) == ("up", 100, 0.1)]      # closed under 105
    assert [crossed(n) for n in (1, 2, 6, 7)] == [[0], [1], [5], []] and [crossed(n, 1) for n in (1, 2, 3)] == [[0], [1], []]          # five more candles, weekly one
    assert intraday.trend_lines(up.iloc[:15]) == []


def test_trend_lines_join_tips_and_bases_within_the_connect_distance():
    """Owner, 2027-01-01: tips and bases within its own 0.030 ATR, from any swing, three points first, two only where there are no three."""
    assert intraday.TREND_CONNECT == 0.03
    up = _path([(0, 110), (10, 90), (20, 112), (30, 101), (40, 114), (50, 103), (60, 116), (70, 105), (80, 118)], 81)          # the lowest low is off the line of the other three
    line = lambda df, **k: next((t for t in intraday.trend_lines(df, **k) if t["side"] == "up" and t["crossed"] is None), None)
    got = line(up)
    assert (got["x0"], got["touches"]) == (30, 3) and abs(got["slope"] - 0.1) < 1e-9
    up.iloc[50, up.columns.get_loc("Low")] -= 0.6                                                                               # a long wick there: its base is on the line
    up.iloc[50, [up.columns.get_loc("Open"), up.columns.get_loc("Close")]] = [103.0, 103.2]
    assert (line(up)["x0"], line(up)["touches"]) == (30, 3)
    up.iloc[50, [up.columns.get_loc("Open"), up.columns.get_loc("Close")]] = [103.12, 103.3]                                     # neither tip nor base within 0.03 ATR: two points, or a wider distance
    assert line(up)["touches"] == 2 and line(up, connect=0.3)["touches"] >= 3


def test_trend_lines_of_each_period_come_from_its_own_candles():
    """Owner, 2027-01-01: found again when a double click shows more candles."""
    df = _path([(0, 130), (10, 100), (20, 130), (30, 102), (40, 130), (50, 104), (60, 150), (70, 120), (80, 150), (90, 123), (100, 150)], 101)
    line = lambda first: next(t for t in intraday.trend_lines(df, first=first) if t["side"] == "up" and t["crossed"] is None)
    assert (line(0)["x0"], line(0)["touches"]) == (10, 3) and (line(55)["x0"], line(55)["touches"]) == (70, 2)
    for minutes in (5, 15):                                        # one list for each view, each from its own first candle
        days = pd.bdate_range("2026-11-30", "2026-12-30")
        f = intraday.frame("NVDA", pd.concat([_day(f"{d:%Y-%m-%d}") for d in days]), _day("2026-12-31", 3), minutes=minutes)
        firsts = [next(i for i, d in enumerate(f.index.date) if d == sorted(set(f.index.date))[-k]) for k in f.attrs["days"]]
        assert firsts[-1] == 0 and f.attrs["trends"] == [intraday.trend_lines(f, first=i) for i in firsts]


def test_trend_lines_any_three_before_two_and_the_newest_price():
    """Owner, 2027-01-01: any three before any two, of two-point lines the most recent; the newest price only as a further point, never one of two."""
    line = lambda df: next((t for t in intraday.trend_lines(df) if t["side"] == "up" and t["crossed"] is None), None)
    path = [(0, 130), (10, 100), (20, 130), (30, 102), (40, 130), (50, 104), (60, 150), (75, 120), (85, 150), (100, 123), (110, 150)]
    assert (line(_path(path, 111))["x0"], line(_path(path, 111))["touches"]) == (10, 3)                # three points go before two newer ones
    path[3] = (30, 109)
    got = line(_path(path, 111))
    assert got["touches"] == 2 and abs(got["y0"] + got["slope"] * (100 - got["x0"]) - 123) < 1e-9          # two everywhere: the newest swing's
    assert line(_path([(0, 130), (20, 100), (30, 130), (45, 110)], 46)) is None                            # today's low and one other: no line
    fits = line(_path([(0, 130), (10, 100), (20, 130), (30, 102), (40, 130), (45, 103.5)], 46))
    assert (fits["x0"], fits["touches"]) == (10, 3) and abs(fits["slope"] - 0.1) < 1e-9                    # today's low at a line through two others: its third point


def test_trend_lines_a_recent_three_goes_before_an_older_four():
    """Owner, 2027-01-01: recent 4, recent 3, older 4, older 3, then recent 2."""
    def best(**moved):
        at = {10: 100, 25: 101.5, 40: 103, 55: 104.5, 75: 112, 90: 116, 105: 120, **{int(k[1:]): v for k, v in moved.items()}}
        tops = {0: 140, 17: 140, 32: 140, 47: 140, 65: 140, 82: 140, 97: 140, 112: 150}
        line = next(t for t in intraday.trend_lines(_path(sorted({**at, **tops}.items()), 113)) if t["side"] == "up" and t["crossed"] is None)
        return line["x0"], min(line["touches"], 4)
    assert intraday.TREND_POINTS == 4 and best() == (75, 3)        # the recent three, not the older four
    assert best(x90=119) == (10, 4)                                # no recent three: the older four, not a recent two
    assert best(x90=119, x40=106) == (10, 3)                       # the older three
    assert best(x90=119, x40=106, x25=104)[1] == 2


def test_a_candle_without_a_price_does_not_hide_the_trend_lines():
    df = _path([(0, 130), (10, 100), (20, 130), (30, 102), (40, 130), (50, 104), (60, 150)], 61)
    df.iloc[20] = float("nan")
    assert next(t for t in intraday.trend_lines(df) if t["side"] == "up")["touches"] == 3
