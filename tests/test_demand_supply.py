import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import demand_supply as ds  # noqa: E402


def bars(rows, start="2025-01-02"):
    idx = pd.bdate_range(start, periods=len(rows))
    return pd.DataFrame(rows, columns=["Open", "High", "Low", "Close", "Volume"], index=idx)


def drift(n, p0, p1, wiggle=1.0):
    """n candles from p0 to p1, each with a ~wiggle-sized range."""
    closes = np.linspace(p0, p1, n + 1)
    return [(closes[i], max(closes[i], closes[i + 1]) + wiggle / 2, min(closes[i], closes[i + 1]) - wiggle / 2, closes[i + 1], 1e6)
            for i in range(n)]


def flat(n, price, half=0.3, vol=1e6):
    return [(price, price + half, price - half, price, vol) for _ in range(n)]


def test_demand_zone_found_with_wick_edges_and_fresh():
    rows = drift(40, 130, 100) + flat(3, 100) + [(100.2, 106.5, 100.0, 106.0, 3e6), (106, 110, 105, 109.5, 2e6)] + drift(30, 110, 112)
    df = bars(rows)
    zs = ds.detect(df)
    assert len(zs) == 1 and zs[0]["type"] == "Demand"
    z = zs[0]
    assert abs(z["high"] - 100.3) < 1e-9 and abs(z["low"] - 99.7) < 1e-9       # the base's highest high / lowest low
    assert z["status"] == "fresh" and z["base_bars"] == 3 and z["depart_atr"] >= 2
    assert z["x0"] == df.index[40]


def test_supply_zone_mirror_and_tested_then_invalidated():
    up = drift(40, 70, 100) + flat(3, 100) + [(99.8, 100.0, 93.5, 94.0, 3e6), (94, 95, 90, 90.5, 2e6)] + drift(15, 90, 90.5)
    z = ds.detect(bars(up))[0]
    assert z["type"] == "Supply" and z["status"] == "fresh"
    tested = bars(up + [(92, 100.1, 91, 96, 1e6)] + drift(5, 92, 91))            # trades back into it, closes stay below
    assert ds.detect(tested)[0]["status"] == "tested"
    broken = bars(up + [(96, 104, 96, 103, 1e6)] + drift(5, 103, 104))            # closes above the top
    assert ds.detect(broken) == []
    assert ds.detect(broken, include_invalid=True)[0]["status"] == "invalidated"


def test_no_zone_without_a_strong_departure_or_prior_move():
    weak = bars(drift(40, 130, 100) + flat(3, 100) + drift(30, 100.5, 102))        # drifts away, never 2 ATR
    assert ds.detect(weak) == []


def test_wick_boxes_connect_overlapping_wicks_newest_first():
    rows = [list(r) for r in drift(70, 100, 100, 1.0)]
    for i, lo in ((15, 90.0), (30, 90.6), (50, 91.0)):                          # three swing lows, tips not level
        rows[i][2] = lo
        rows[i][0] = rows[i][3] = 94                                             # body bottom 94: wicks run lo..94
    for i in (15, 30, 50):                                                       # their neighbours are higher
        for j in (i - 3, i - 2, i - 1, i + 1, i + 2, i + 3):
            rows[j][2] = max(rows[j][2], 96)
    df = bars([tuple(r) for r in rows])
    boxes = [b for b in ds.wick_boxes(df, 3, 70, tol_atr=0.15) if b["kind"] == "L" and b["low"] < 95]
    assert len(boxes) == 1 and boxes[0]["wicks"] == 3 and boxes[0]["color"] == "#000000"
    assert boxes[0]["x0"] == df.index[15]
    a = float(ds.atr_series(df).iloc[-1])
    assert abs(boxes[0]["low"] - 91.0) < 1e-9                                    # the highest of the three tips
    assert 91.0 < boxes[0]["high"] <= 91.0 + 0.5 * a + 1e-9                      # shared stretch, at most 0.5 ATR thick
    assert ds.wick_boxes(df, 3, 70, min_wicks=4) == [] or all(b["wicks"] >= 4 for b in ds.wick_boxes(df, 3, 70, min_wicks=4))


def test_high_wicks_make_blue_boxes():
    rows = [list(r) for r in drift(70, 100, 100, 1.0)]
    for i, hi in ((20, 110.0), (45, 110.4)):
        rows[i][1] = hi
        rows[i][0] = rows[i][3] = 106
    for i in (20, 45):
        for j in (i - 3, i - 2, i - 1, i + 1, i + 2, i + 3):
            rows[j][1] = min(rows[j][1], 101)
    boxes = [b for b in ds.wick_boxes(bars([tuple(r) for r in rows]), 3, 70, tol_atr=0.15) if b["kind"] == "H" and b["high"] > 105]
    assert len(boxes) == 1 and boxes[0]["color"] == "#0057FF" and boxes[0]["wicks"] == 2


def ign_rows(vol=4e6):
    """decline, a wide base, then an ignition candle on volume, then drift above."""
    base = [(101.0, 102.5, 99.0, 100.0, 1e6), (100.0, 102.0, 99.2, 101.5, 1e6)]
    ign = [(101.6, 106.4, 101.3, 106.0, vol)]
    return drift(40, 130, 108, 1.4) + base + ign + drift(8, 106, 108, 1.4) + drift(10, 108, 108.5, 1.4)


def test_ignition_demand_zone_marks_the_base_with_wicks():
    df = bars(ign_rows())
    z = [z for z in ds.detect_ignition(df) if z["i1"] == 42][0]
    assert z["type"] == "Demand" and z["status"] == "fresh" and z["vol_ratio"] >= 3
    assert abs(z["low"] - 99.0) < 1e-9 and abs(z["high"] - 102.5) < 1e-9 and z["base_bars"] == 2
    assert z["depart_atr"] >= 1.25


def test_ignition_needs_volume():
    df = bars(ign_rows(vol=1.1e6))
    assert [z for z in ds.detect_ignition(df) if z["i1"] == 42] == []
    assert [z for z in ds.detect_ignition(df, p=ds.IgnitionParams(vol_mult=0)) if z["i1"] == 42]


def test_ignition_zone_flips_when_broken_once_and_dies_when_broken_again():
    rows = ign_rows()
    broken = bars(rows + [(104, 104.5, 96.5, 97.0, 2e6)] + drift(4, 97, 97.5, 1.0))        # close below 99: demand -> supply
    z = [z for z in ds.detect_ignition(broken) if z["i1"] == 42][0]
    assert z["type"] == "Supply" and z["origin"] == "Demand" and z["flipped"] and z["break_x"] == broken.index[61]
    again = bars(rows + [(104, 104.5, 96.5, 97.0, 2e6)] + drift(2, 97, 97.5, 1.0) + [(98, 104, 97.5, 103.5, 2e6)])   # close above 102.5
    assert [z for z in ds.detect_ignition(again) if z["i1"] == 42] == []


def test_ignition_supply_mirror():
    mirror = [(o, 260 - l, 260 - h, 260 - c, vol) for (o, h, l, c, vol) in [(r[0], r[1], r[2], r[3], r[4]) for r in ign_rows()]]
    mirror = [(260 - r[0], 260 - r[2], 260 - r[1], 260 - r[3], r[4]) for r in ign_rows()]
    zs = [z for z in ds.detect_ignition(bars(mirror)) if z["i1"] == 42]
    assert zs and zs[0]["type"] == "Supply"
