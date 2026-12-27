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


def test_zones_come_from_stdists_periods_and_the_chart_shows_more():
    """Owner, 2026-12-27: zones from 1 year of daily and 2 years of weekly bars, as stdist; the charts show 24 months / 3 years."""
    assert [lv.TIMEFRAMES[t]["zone_months"] for t in ("Daily", "Weekly")] == [12, 24]
    rng = np.random.default_rng(3)
    for tf, freq, n in (("Daily", "B", 780), ("Weekly", "W-MON", 166)):
        cfg = lv.TIMEFRAMES[tf]
        c = 100 + np.cumsum(rng.normal(0, 1, n))
        raw = pd.DataFrame({"Open": c - 0.2, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1e6}, index=pd.date_range(end="2026-12-21", periods=n, freq=freq))
        shown, zones, sd, _, txt = _compute()(raw, cfg)
        assert abs((shown.index[-1] - pd.DateOffset(months=cfg["display_months"]) - shown.index[0]).days) <= 8
        last = raw[raw.index > raw.index[-1] - pd.DateOffset(months=cfg["zone_months"])]
        edges = lambda zs: [(z["low"], z["high"]) for z in zs]
        assert zones and edges(zones) == edges(lv.build_zones(last, cfg["pivot_window"], cfg["max_zones"]))
        assert all(z["x0"] >= last.index[0] for z in sd + txt)
