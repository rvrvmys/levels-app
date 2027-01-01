import ast
from pathlib import Path

import numpy as np
import pandas as pd

import charts
import spy_qqq_levels as lv
import zone_tools as wb


def _compute():
    """app.py's compute, without running the page."""
    tree = ast.parse((Path(__file__).resolve().parent.parent / "app.py").read_text(encoding="utf-8"))
    names = {a.asname or a.name for n in tree.body if isinstance(n, ast.Import) for a in n.names}
    assert {"charts", "lv", "wb"} <= names                              # what it uses is imported by the page
    space = dict(charts=charts, lv=lv, wb=wb)
    exec(compile(ast.Module([n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("compute", "bars_shown", "averages")], []), "app.py", "exec"), space)
    return space["compute"]


EDGES = lambda zs: [(z["low"], z["high"]) for z in zs]


def _raw(c, freq):
    return pd.DataFrame({"Open": c - 0.2, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1e6}, index=pd.date_range(end="2026-12-21", periods=len(c), freq=freq))


def test_zones_come_from_the_period_shown():
    """Owner, 2026-12-27: each period a double click shows has the zones of its own candles: daily 6 and 12 months, weekly 1 and 2 years;
    the daily support / resistance and textbook ones are those of 12 months in both (1:00 PM)."""
    for tf, freq, n, months in (("Daily", "B", 780, (6, 12)), ("Weekly", "W-MON", 166, (12, 24))):
        cfg = lv.TIMEFRAMES[tf]
        raw = _raw(100 + 12 * np.sin(np.arange(n) / 9) + np.random.default_rng(3).normal(0, 1, n), freq)      # a range: zones on both sides
        raw.iloc[-1, raw.columns.get_loc("Close")] = 100.0
        shown, periods, _ = _compute()(raw, cfg, show=(True, False, False))
        assert len(periods) == 2 and charts.names_of(shown.index, tf == "Weekly") == (["6 months", "12 months"] if tf == "Daily" else ["1 year", "2 years"])
        assert len(charts.build_figure(shown, "T", periods[0][0], [], {}, tf == "Weekly", 800, more=periods[1:])._levels_ranges["drawn"]) == 2
        _, everything, _ = _compute()(raw, cfg)
        for m, (zones, sd, txt) in zip(months, everything):
            last = raw[raw.index > raw.index[-1] - pd.DateOffset(months=m)]
            levels = raw[raw.index > raw.index[-1] - pd.DateOffset(months=12)] if tf == "Daily" else last
            assert zones and EDGES(zones) == EDGES(lv.build_zones(levels, cfg["pivot_window"], cfg["max_zones"]))
            assert EDGES(sd) == EDGES(wb.supply_demand_zones(raw, cfg["pivot_window"], len(last))) and EDGES(txt) == EDGES(wb.txtbook_zones(raw, len(levels), keep_broken=True))
            assert all(z["x0"] >= last.index[0] for z in sd) and all(z["x0"] >= levels.index[0] for z in zones + txt)


def test_the_longest_period_only_when_a_side_has_no_zone():
    """Owner, 2026-12-27 (MSTR): 18 months / 3 years only when needed: the price fell under every zone of the last 12 months / 2 years."""
    for tf, freq, n, back, names in (("Daily", "B", 780, 262, ["6 months", "12 months", "18 months"]), ("Weekly", "W-MON", 166, 106, ["1 year", "2 years", "3 years"])):
        cfg = lv.TIMEFRAMES[tf]
        wave = 6 * np.sin(np.arange(n) / 4) + np.random.default_rng(3).normal(0, 0.5, n)
        c = np.where(np.arange(n) < n - back, 60 + wave, 200 + wave)             # old candles around 60, the last period around 200 ...
        c[-12:] = np.linspace(190, 80, 12)                                         # ... and now down to 80
        shown, periods, _ = _compute()(_raw(c, freq), cfg, show=(True, False, False))
        assert charts.names_of(shown.index, tf == "Weekly") == names and len(periods) == 3
        old = [z for z in periods[2][0] if z.get("older")]
        assert old and all(z["high"] < 85 and "before the last" in z["label"] for z in old)
        assert EDGES(periods[2][0])[:len(periods[1][0])] == EDGES(periods[1][0]) and not any(z["low"] < 80 for z in periods[1][0])
        assert not any(z.get("older") for p in periods[:2] for z in p[0])           # the older ones only in the third view
        assert (EDGES(periods[0][0]) == EDGES(periods[1][0])) == (tf == "Daily")
        assert _compute()(_raw(c, freq), cfg, show=(False, False, False))[1] == [([], [], [])] * 2         # nothing drawn: nothing needed


def test_a_young_ticker_has_one_set_of_zones_per_period_it_fills():
    c = 100 + np.cumsum(np.random.default_rng(3).normal(0, 1, 60))
    raw = pd.DataFrame({"Open": c - 0.2, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1e6}, index=pd.bdate_range(end="2026-12-21", periods=60))
    shown, periods, _ = _compute()(raw, lv.TIMEFRAMES["Daily"])
    assert len(periods) == 1 == len(charts.names_of(shown.index, False)) and len(shown) == 60


def test_a_period_starts_after_its_date():
    """The candle dated exactly 6 (12) months back is not in the period, as in stdist (bars_of): it was, and 9 of 100 tickers' zones differed (2026-12-27)."""
    raw = _raw(100 + 12 * np.sin(np.arange(780) / 9) + np.random.default_rng(3).normal(0, 1, 780), "B")
    raw.index = pd.bdate_range(end="2026-12-24", periods=780)                       # 6/24/2026 is a Wednesday, 12/24/2025 too
    seen = []
    compute, real = _compute(), wb.supply_demand_zones
    wb.supply_demand_zones = lambda df, w, n, **k: seen.append(n) or real(df, w, n, **k)
    try:
        shown = compute(raw, lv.TIMEFRAMES["Daily"], show=(False, True, False))[0]
    finally:
        wb.supply_demand_zones = real
    assert seen[:2] == [int((raw.index > raw.index[-1] - pd.DateOffset(months=m)).sum()) for m in (6, 12)]
    assert shown.index[0] > pd.Timestamp("2025-12-24") or len(seen) == 3


def test_a_textbook_label_stays_in_view_when_its_zone_is_older_than_the_period():
    """The daily textbook zones of 12 months are drawn in the 6-month view too: a label at the zone's own start would be off the chart."""
    raw = _raw(100 + 12 * np.sin(np.arange(260) / 9), "B")
    zone = [dict(kind="Demand", pattern="DBR", low=95.0, high=97.0, x0=raw.index[5], color="#1565C0", label="Textbook demand")]
    ranges = charts.build_figure(raw, "T", [], [], {}, False, 800, txt_zones=zone, more=[([], [], zone)])._levels_ranges
    for d, (start, _) in zip(ranges["drawn"], ranges["steps"]):
        assert pd.Timestamp(d["annotations"][0]["x"]) >= pd.Timestamp(start) and pd.Timestamp(d["shapes"][0]["x0"]) == raw.index[5]


def test_the_intraday_chart_takes_the_nearest_daily_levels():
    """Owner, 2026-12-31: two supply, two demand, then one each of textbook supply, textbook demand, resistance and support."""
    tree = ast.parse((Path(__file__).resolve().parent.parent / "app.py").read_text(encoding="utf-8"))
    part = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name in ("as_bands", "as_band", "zone_kind", "zone_gone", "weekly_bands")) or (isinstance(n, ast.Assign) and n.targets[0].id in ("FIVE_ZONES", "FIVE_NAMES") if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) else False)]
    space = dict(charts=charts)
    exec(compile(ast.Module(part, []), "app.py", "exec"), space)
    sr = [dict(type=t, low=a, high=a + 1, label=f"{t} {a}") for t, a in (("Resistance", 130), ("Resistance", 120), ("Support", 80), ("Support", 90))]
    sd = [dict(side=s, low=a, high=a + 1, label=f"{s} {a}", color="#D32F2F", x0=pd.Timestamp("2026-12-01"), broken=b, breakout="down" if b else "")
          for s, a, b in (("Supply", 125, False), ("Supply", 103, False), ("Supply", 110, False), ("Demand", 70, False), ("Demand", 95, False), ("Demand", 101, True))]
    txt = [dict(kind=k, low=a, high=a + 1, label=f"Txtbook {k} {a}", color="#EF6C00", x0=pd.Timestamp("2026-12-01"), pattern="DBR", breakout="") for k, a in (("supply", 140), ("supply", 115), ("demand", 60), ("demand", 85))]
    out = space["as_bands"](sr, sd, txt, 100.0)
    assert [z["low"] for z in out] == [103, 110, 95, 70, 115, 85, 120, 90]      # the demand at 101 is broken: standing ones first
    assert [z.get("dash") for z in out] == ["solid", "solid", "solid", "solid", "dot", "dot", None, None] and [bool(z.get("fill")) for z in out] == [False] * 6 + [True] * 2
    assert [z["label"].split()[0] for z in out] == ["D.Supply"] * 2 + ["D.Demand"] * 2 + ["D.Txt"] * 2 + ["D.Resist", "D.Support"]
    few = space["as_bands"]([], sd[4:], [], 100.0)                                   # only one stands: the broken one fills the other place
    assert [(z["low"], z["dash"], z["blink"], z["width"]) for z in few] == [(95, "solid", False, 1.4), (101, "dash", True, 2)]
    # the weekly chart's: one above, one below, of any kind, a broken one never
    week = space["weekly_bands"]([(sr, sd, txt)], 100.0, 30.0)
    assert week[0]["x0"] == pd.Timestamp("2026-12-01") and [(z["low"], z["label"].split()[0]) for z in week] == [(103, "W.Supply"), (95, "W.Demand")]
    assert space["as_band"](txt[1], weekly=True)["label"].startswith("W.Txt supply 115") and " DBR " in space["as_band"](txt[1])["label"]
    assert [z["low"] for z in space["weekly_bands"]([([], sd[:1], []), (sr, sd, txt)], 100.0, 30.0)] == [125, 95]      # no zone below in 1 year: the 2 years'
    assert [z["low"] for z in space["weekly_bands"]([(sr, sd, txt)], 103.5, 30.0)] == [103, 95]                          # the price inside a supply zone: that one is the one above
    assert [z["low"] for z in space["weekly_bands"]([(sr, sd, txt)], 100.0, 3.5)] == [103] and space["weekly_bands"]([(sr, sd, txt)], 100.0, 2.9) == []      # only within reach, from the near edge
    assert space["weekly_bands"]([([], [], [])], 100.0, 30.0) == []
    assert space["as_bands"]([], sd[:1], [], 100.0)[0]["low"] == 125 and space["as_bands"]([], [], [], 100.0) == []      # a box switched off


def test_daily_marks_are_the_supertrend_and_the_nearest_average_each_side():
    tree = ast.parse((Path(__file__).parents[1] / "app.py").read_text(encoding="utf-8"))
    space = {"charts": charts}
    exec(compile(ast.Module([n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("daily_marks", "near_averages")], []), "app", "exec"), space)
    shown = pd.DataFrame({"Close": [90.0, 100.0], "ST": [80.0, 95.004]})
    line = lambda v: pd.Series([1.0, v])
    marks = space["daily_marks"](shown, {"EMA(9)": line(99.0), 21: line(97.0), 35: line(104.0), 50: line(110.0), 200: line(float("nan"))})
    assert [(m["name"], m["price"], "color" in m) for m in marks] == [("D.ST", 95.004, False), ("D.SMA(35)", 104.0, True), ("D.EMA(9)", 99.0, True)]
    top = space["daily_marks"](shown.assign(ST=float("nan")), {"EMA(9)": line(99.0), 21: line(97.0)})
    assert [m["name"] for m in top] == ["D.EMA(9)"]                                  # a price over all of them has none above


def test_weekly_averages_within_two_daily_atr():
    """Owner, 2027-01-01: on the daily chart, never on the intraday one."""
    source = (Path(__file__).resolve().parent.parent / "app.py").read_text(encoding="utf-8")
    line = lambda v: pd.Series([v, v])
    smas = {"EMA(9)": line(103.0), 21: line(95.9), 35: line(104.1), 50: line(float("nan"))}
    space = dict(charts=charts, WEEKLY_NEAR_ATR=2.0, bars_shown=lambda raw, cfg: raw, averages=lambda *a: (None, smas), lv=type("lv", (), dict(TIMEFRAMES={"Weekly": {}}, atr=staticmethod(lambda df: 2.0))))
    exec(compile(ast.Module([n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == "weekly_averages"], []), "app", "exec"), space)
    data = {"Daily": pd.DataFrame({"Close": [99.0, 100.0]}), "Weekly": None}
    assert [(m["name"], m["price"], m["near"]) for m in space["weekly_averages"](data)] == [("W.EMA(9)", 103.0, True), ("W.SMA(21)", 95.9, False), ("W.SMA(35)", 104.1, False)]
