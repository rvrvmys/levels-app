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
    assert {"pd", "charts", "lv", "wb"} <= names                              # what it uses is imported by the page
    space = dict(pd=pd, charts=charts, lv=lv, wb=wb)
    exec(compile(ast.Module([n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "compute"], []), "app.py", "exec"), space)
    return space["compute"]


def test_zones_come_from_the_period_shown():
    """Owner, 2026-12-27: each period a double click shows has the zones of its own candles (daily 6, 12, 18 months, weekly 1, 2, 3 years)."""
    rng = np.random.default_rng(3)
    for tf, freq, n, months in (("Daily", "B", 780, (6, 12, 18)), ("Weekly", "W-MON", 166, (12, 24, 36))):
        cfg = lv.TIMEFRAMES[tf]
        c = 100 + np.cumsum(rng.normal(0, 1, n))
        raw = pd.DataFrame({"Open": c - 0.2, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1e6}, index=pd.date_range(end="2026-12-21", periods=n, freq=freq))
        shown, periods, _ = _compute()(raw, cfg)
        assert len(periods) == 3 and cfg["display_months"] == months[-1]
        edges = lambda zs: [(z["low"], z["high"]) for z in zs]
        for m, (zones, sd, txt) in zip(months, periods):
            last = raw[raw.index > raw.index[-1] - pd.DateOffset(months=m)]
            assert zones and edges(zones) == edges(lv.build_zones(last, cfg["pivot_window"], cfg["max_zones"]))
            assert edges(sd) == edges(wb.supply_demand_zones(raw, cfg["pivot_window"], len(last))) and edges(txt) == edges(wb.txtbook_zones(raw, len(last), keep_broken=True))
            assert all(z["x0"] >= last.index[0] for z in sd + txt)
        assert edges(periods[0][0]) != edges(periods[-1][0])


def test_a_young_ticker_has_one_set_of_zones_per_period_it_fills():
    c = 100 + np.cumsum(np.random.default_rng(3).normal(0, 1, 60))
    raw = pd.DataFrame({"Open": c - 0.2, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1e6}, index=pd.bdate_range(end="2026-12-21", periods=60))
    shown, periods, _ = _compute()(raw, lv.TIMEFRAMES["Daily"])
    assert len(periods) == 1 == len(charts.names_of(shown.index, False)) and len(shown) == 60
