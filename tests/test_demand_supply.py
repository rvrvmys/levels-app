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


def test_wick_lines_connect_and_recent_wicks_set_the_price():
    rows = drift(60, 100, 100, 1.0)
    rows = [list(r) for r in rows]
    for i, hi in ((15, 110.0), (30, 110.05), (50, 110.2)):                       # three swing highs, each higher
        rows[i][1] = hi
    for i in (15, 30, 50):                                                       # make them pivots
        rows[i][3] = rows[i][0] = 104
    df = bars([tuple(r) for r in rows])
    lines = ds.wick_levels(df, 3, 60, tol_atr=0.3)
    top = [w for w in lines if w["kind"] == "H" and w["price"] > 109]
    assert len(top) == 1 and top[0]["wicks"] == 3 and abs(top[0]["price"] - 110.2) < 1e-9   # newest wick's price
    assert top[0]["x0"] == df.index[15]


def test_supply_wick_lines_turn_blue():
    lines = [{"price": 110.0, "kind": "H"}, {"price": 90.0, "kind": "L"}, {"price": 150.0, "kind": "H"}]
    out = ds.color_lines(lines, [{"type": "Supply", "low": 108, "high": 111}], atr_value=2.0)
    assert [w["color"] for w in out] == ["#0057FF", "#000000", "#000000"]
