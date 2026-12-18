import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import zone_tools as wb  # noqa: E402
import pytest  # noqa: E402

WICK_TESTS = {"test_two_to_six_overlapping_low_wicks_make_one_demand_zone", "test_no_box_when_wicks_do_not_overlap_and_at_most_six_join",
              "test_ignition_candle_joins_a_box_with_one_other_wick_and_ranks_first", "test_high_wicks_make_supply_zones_above_price_red",
              "test_a_lone_ignition_candle_is_a_zone_on_the_side_it_left_from", "test_min_wicks_and_lone_ignition_are_settings"}


@pytest.fixture(autouse=True)
def _wick_method(request, monkeypatch):
    """The wick-box tests run on SD_METHOD "wicks" (the points method, the default since 2026-12-18, has its own)."""
    if request.node.name in WICK_TESTS:
        monkeypatch.setattr(wb, "SD_METHOD", "wicks")




def bars(rows, start="2025-01-02"):
    return pd.DataFrame(rows, columns=["Open", "High", "Low", "Close", "Volume"], index=pd.bdate_range(start, periods=len(rows)))


def flat(n=70, price=105.0, rng=1.0):
    """A sine-wave background (no tied highs / lows) far above the wicks the tests add."""
    out = []
    for i in range(n):
        p = price + 3 * np.sin(i / 4.0 + 0.3 * np.sin(i))
        out.append([p, p + rng / 2, p - rng / 2, p, 1e6])
    return out


def put_low(rows, i, tip, body_bottom):
    rows[i][2] = tip
    rows[i][0] = rows[i][3] = body_bottom
    for j in (i - 3, i - 2, i - 1, i + 1, i + 2, i + 3):            # neighbours stay higher so bar i is a swing low
        rows[j][2] = max(rows[j][2], body_bottom + 1.0)


def test_two_to_six_overlapping_low_wicks_make_one_demand_zone():
    rows = flat()
    for i, (tip, body) in zip((12, 24, 36, 48), ((90.0, 94.0), (91.0, 95.0), (92.0, 93.0), (90.5, 94.5))):
        put_low(rows, i, tip, body)
    df = bars([tuple(r) for r in rows])
    sd_zones = [b for b in wb.supply_demand_zones(df, 3, 70) if b["kind"] == "L" and b["low"] < 95]
    assert len(sd_zones) == 1 and sd_zones[0]["wicks"] == 4 and sd_zones[0]["x0"] == df.index[12]
    assert abs(sd_zones[0]["low"] - 90.0) < 1e-9 and abs(sd_zones[0]["high"] - 95.0) < 1e-9     # lowest wick tip .. highest body bottom
    c = wb.classify(sd_zones, 100.0)[0]
    assert c["side"] == "Demand" and c["color"] == "#000000"
    assert wb.classify(sd_zones, 80.0)[0]["side"] == "Supply" and wb.classify(sd_zones, 80.0)[0]["color"] == "#D32F2F"


def test_no_box_when_wicks_do_not_overlap_and_at_most_six_join():
    rows = flat()
    put_low(rows, 12, 90.0, 92.0)
    put_low(rows, 30, 80.0, 82.0)
    assert [b for b in wb.supply_demand_zones(bars([tuple(r) for r in rows]), 3, 70) if b["kind"] == "L" and b["low"] < 95] == []
    rows = flat(100)
    for k, i in enumerate(range(10, 90, 10)):                      # eight overlapping lows
        put_low(rows, i, 90.0 + 0.1 * k, 94.0)
    sd_zones = [b for b in wb.supply_demand_zones(bars([tuple(r) for r in rows]), 3, 100) if b["kind"] == "L" and b["low"] < 95]
    assert max(b["wicks"] for b in sd_zones) == 6


def test_ignition_candle_joins_a_box_with_one_other_wick_and_ranks_first():
    rows = flat()
    put_low(rows, 20, 90.0, 94.0)
    rows[45] = [100.5, 108.0, 92.0, 107.0, 6e6]                    # ignition: 16 range = way over 1.5 ATR, 6x volume; its low wick 92..100.5
    df = bars([tuple(r) for r in rows])
    assert 45 in wb.ignition_bars(df)
    sd_zones = [b for b in wb.supply_demand_zones(df, 3, 70) if b["kind"] == "L" and b["low"] < 96]
    assert sd_zones and sd_zones[0]["ign"] and sd_zones[0]["wicks"] == 2
    novol = bars([tuple(r[:4] + [0.0]) for r in rows])
    assert wb.ignition_bars(novol) == set()                       # no volume data: no ignition candles (cannot check 'high volume')
    assert wb.supply_demand_zones(novol, 3, 70)                            # and no crash


def test_high_wicks_make_supply_zones_above_price_red():
    rows = flat()
    for i, (top, body) in ((20, (110.0, 106.0)), (45, (110.6, 107.0))):
        rows[i][1] = top
        rows[i][0] = rows[i][3] = body
        for j in (i - 3, i - 2, i - 1, i + 1, i + 2, i + 3):
            rows[j][1] = min(rows[j][1], body - 1.0)
    sd_zones = [b for b in wb.supply_demand_zones(bars([tuple(r) for r in rows]), 3, 70) if b["kind"] == "H" and b["high"] > 105]
    assert len(sd_zones) == 1
    c = wb.classify(sd_zones, 100.0)[0]
    assert c["side"] == "Supply" and c["color"] == "#D32F2F"


def test_atr_and_pivots_are_the_scripts_own():
    import spy_qqq_levels as lv
    r = np.random.default_rng(4)
    c = 100 + np.cumsum(r.normal(0, 1, 120))
    df = pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c + 0.2, "Volume": 1e6}, index=pd.bdate_range("2025-01-02", periods=120))
    assert abs(wb.atr_series(df).iloc[-1] - lv.atr(df)) < 1e-9
    assert [(df.index[i], p, k) for i, p, k in wb.pivots(df, 3)] == [(d, float(p), k) for d, p, k in lv.find_pivots(df, 3)]


def test_height_factor_grows_with_the_price_range():
    def frame(lo, hi):
        return pd.DataFrame({"Open": [lo, hi], "High": [hi, hi], "Low": [lo, lo], "Close": [hi, hi], "Volume": 1.0}, index=pd.bdate_range("2025-01-02", periods=2))
    assert wb.height_factor(frame(100, 120)) == 1.0                      # a quarter or less: the usual height
    assert 1.5 < wb.height_factor(frame(100, 200)) < 2.5                 # doubled
    assert wb.height_factor(frame(100, 1000)) == 2.5                     # capped
    assert wb.height_factor(frame(0, 10)) == 1.0                         # no sensible range


def test_broken_zones_are_retired_and_one_crossing_flips():
    import spy_qqq_levels as lv
    lv.RETIRE_CROSSINGS = 2
    r = np.random.default_rng(7)
    c = 100 + np.cumsum(r.normal(0, 1.2, 260))
    df = pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1e6}, index=pd.bdate_range("2025-01-02", periods=260))
    every = lv._given_build_zones(df, 5, 10 ** 6)
    kept = lv.build_zones(df, 5, 10 ** 6)
    assert len(kept) < len(every) and all("flipped" in z for z in kept)
    lv.RETIRE_CROSSINGS = None
    try:
        assert len(lv.build_zones(df, 5, 10 ** 6)) == len(every)         # None keeps every zone, as the script was given
    finally:
        lv.RETIRE_CROSSINGS = 2
    assert wb.crossings(np.array([9, 11, 12, 9.5, 8]), 10, 11.5) == 2


def test_pivots_are_the_scripts_own_also_with_tied_prices_and_gaps():
    import spy_qqq_levels as lv
    r = np.random.default_rng(11)
    for n, w in ((30, 3), (150, 5), (400, 5), (12, 5)):
        c = np.round(100 + np.cumsum(r.normal(0, 1, n)), 0)
        df = pd.DataFrame({"Open": c, "High": c + np.round(abs(r.normal(0, 1, n))), "Low": c - np.round(abs(r.normal(0, 1, n))),
                           "Close": c, "Volume": 1e6}, index=pd.bdate_range("2025-01-02", periods=n))
        if n == 150:
            df.iloc[40, df.columns.get_loc("High")] = np.nan
        assert [(df.index[i], p, k) for i, p, k in wb.pivots(df, w)] == [(d, float(p), k) for d, p, k in lv.find_pivots(df, w)]


def test_a_zone_broken_today_is_dashed_demand_or_supply():
    z = [{"low": 98.0, "high": 101.0, "wicks": 6, "ign": True}]
    b = wb.classify(z, 103.0, 100.0)[0]                      # supply zone the close went above today: demand now, drawn dashed red
    assert b["side"] == "Demand" and b["broken"] and b["color"] == "#D32F2F" and "supply zone broken today" in b["label"]
    assert "broken this week" in wb.classify(z, 103.0, 100.0, "this week")[0]["label"]
    assert not wb.classify(z, 103.0, 102.0)[0]["broken"] and not wb.classify(z, 103.0)[0]["broken"]


def test_a_lone_ignition_candle_is_a_zone_on_the_side_it_left_from():
    """Owner, 2026-12-18: a single wick is a base when it is an ignition candle: an up candle's lower wick is demand."""
    rows = flat()
    rows[45] = [100.5, 108.0, 92.0, 107.0, 6e6]
    df = bars([tuple(r) for r in rows])
    z = [b for b in wb.supply_demand_zones(df, 3, 70) if b["ign"] and b["wicks"] == 1]   # (its upper wick may join a swing high)
    assert len(z) == 1 and z[0]["kind"] == "L" and (z[0]["low"], z[0]["high"]) == (92.0, 100.5)
    assert "(1 wick, ignition)" in wb.classify(z, 107.0)[0]["label"]


def test_txtbook_zone_base_departure_edges_pattern_and_freshness():
    """Owner, 2026-12-18: base (small bodies) then a big departure candle. Demand edges: lowest low of base + departure
    up to the highest body top of the base. A touch counts once each return; a close below the zone removes it."""
    rows = []
    for i in range(40):                                            # a drop into the base
        p = 120 - i * 0.5
        rows.append([p + 0.5, p + 0.6, p - 0.6, p - 0.5, 1e6])
    for p in (100.0, 100.3, 99.8):                                 # base: small bodies, ranges 1.0
        rows.append([p, p + 0.5, p - 0.5, p + 0.1, 1e6])
    rows.append([100.0, 106.2, 99.6, 106.0, 3e6])                  # departure up: range 6.6 (ATR ~1.2), body 6.0
    for i in range(16):                                            # stays above
        p = 107 + i * 0.3
        rows.append([p, p + 0.5, p - 0.5, p + 0.2, 1e6])
    df = bars([tuple(r) for r in rows])
    z = [t for t in wb.txtbook_zones(df, 60) if t["kind"] == "demand"]
    assert len(z) == 1 and z[0]["pattern"] == "DBR" and z[0]["base"] == 3 and z[0]["touches"] == 0
    assert abs(z[0]["low"] - 99.3) < 1e-9 and abs(z[0]["high"] - 100.4) < 1e-9 and z[0]["x0"] == df.index[40]
    assert "Txtbook demand DBR 99.30–100.40" in z[0]["label"] and "fresh" in z[0]["label"]
    back = rows + [[101.0, 101.5, 100.2, 101.2, 1e6], [103, 104, 102.5, 103.5, 1e6]]           # one return: tested once
    assert wb.txtbook_zones(bars([tuple(r) for r in back]), 60)[0]["touches"] == 1
    twice = back + [[101.0, 101.5, 100.2, 101.2, 1e6], [103, 104, 102.5, 103.5, 1e6]]         # two: used up
    assert not [t for t in wb.txtbook_zones(bars([tuple(r) for r in twice]), 60) if t["kind"] == "demand"]
    broke = rows + [[100.0, 100.2, 98.0, 98.5, 1e6]]                                          # closed below: gone
    assert not [t for t in wb.txtbook_zones(bars([tuple(r) for r in broke]), 60) if t["kind"] == "demand"]


def test_min_wicks_and_lone_ignition_are_settings(monkeypatch):
    """Owner, 2026-12-18: 1 wick or 2+ to connect is a setting, and so is a lone ignition candle."""
    rows = flat()
    put_low(rows, 20, 90.0, 94.0)                                  # one swing low on its own
    df = bars([tuple(r) for r in rows])
    assert not [b for b in wb.supply_demand_zones(df, 3, 70) if b["kind"] == "L" and b["low"] < 95]
    monkeypatch.setattr(wb, "MIN_WICKS", 1)
    z = [b for b in wb.supply_demand_zones(df, 3, 70) if b["kind"] == "L" and b["low"] < 95]
    assert len(z) == 1 and z[0]["wicks"] == 1 and (z[0]["low"], z[0]["high"]) == (90.0, 94.0)
    rows = flat()
    rows[45] = [100.5, 108.0, 92.0, 107.0, 6e6]
    monkeypatch.setattr(wb, "MIN_WICKS", 2)
    monkeypatch.setattr(wb, "LONE_IGNITION", False)
    assert not [b for b in wb.supply_demand_zones(bars([tuple(r) for r in rows]), 3, 70) if b["wicks"] == 1]


def put_high(rows, i, tip, body_top):
    rows[i][1] = tip
    rows[i][0] = rows[i][3] = body_top
    for j in (i - 3, i - 2, i - 1, i + 1, i + 2, i + 3):            # neighbours stay lower so bar i is a swing high
        rows[j][1] = min(rows[j][1], body_top - 1.0)


def _low_bg(n=70):
    """flat() moved well below the supply tests' highs (110+)."""
    return [[o - 10, h - 10, l - 10, c - 10, v] for o, h, l, c, v in flat(n)]


def test_points_connect_tips_and_bases_not_a_tip_inside_another_wick():
    """Owner, 2026-12-18 (META 710-735): a narrow box where tips / bases line up; one tip alone in the middle of a long
    wick connects nothing."""
    rows = _low_bg()
    put_high(rows, 12, 125.0, 120.6)          # a long wick: tip 125, base 120.6
    put_high(rows, 24, 121.0, 120.7)          # base 120.7 lines up with candle 12's base (and its tip 121 is 0.3% off)
    put_high(rows, 36, 123.0, 117.0)          # tip 123: in the middle of candle 12's wick, near no tip / base -> no zone
    put_high(rows, 48, 120.8, 118.0)          # tip 120.8 lines up too
    df = bars([tuple(r) for r in rows])
    zs = [z for z in wb.supply_demand_zones(df, 3, 70) if z["kind"] == "H" and z["low"] > 110]
    assert len(zs) == 1, zs
    z = zs[0]
    assert z["low"] >= 120.5 and z["high"] <= 121.1 and z["wicks"] == 3 and z["tips"] >= 2 and z["bases"] >= 2
    assert z["high"] - z["low"] < 0.5 * (125.0 - 117.0)              # far narrower than the wick box would be
    assert "tips" in wb.classify(zs, 100.0)[0]["label"]


def test_points_need_two_candles_and_dense_cluster_ranks_first(monkeypatch):
    rows = _low_bg()
    put_high(rows, 12, 120.5, 120.0)          # one candle's own tip and base: never a zone by themselves
    df = bars([tuple(r) for r in rows])
    assert not [z for z in wb.point_zones(df, 3, 70) if z["kind"] == "H" and z["low"] > 110]
    put_high(rows, 30, 130.6, 128.0)          # two candles' tips at 130.6 / 130.7: a zone, not dense (2 points)
    put_high(rows, 42, 130.7, 129.0)
    put_high(rows, 54, 120.4, 119.0)          # third point near 120: dense cluster with candle 12 (3 points)
    df = bars([tuple(r) for r in rows])
    zs = [z for z in wb.point_zones(df, 3, 70, dense_atr=1.0) if z["kind"] == "H" and z["low"] > 110]
    assert [z["dense"] for z in zs][:1] == [True] and zs[0]["high"] < 121
