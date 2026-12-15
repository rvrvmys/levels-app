"""Wick boxes: horizontal boxes where swing wicks connect.

A wick runs from the candle's base (the edge of its body) to its tip: for a swing low from the tip up to the bottom of the
body, for a swing high from the top of the body up to the tip. Two or more wicks (up to MAX_WICKS) that overlap (within a
small tolerance) are connected into one box. The box runs from the lowest to the highest point where wicks connect (the
stretch covered by two or more of them). Lows connect with lows, highs with highs. Newest wicks are taken first.
Ignition candles (a range of ign_range_atr x ATR or more on ign_vol_mult x average volume or more; none when the data has no volume) count as wicks
even when they are not swing points, and boxes holding one rank first.
A box below the last close is demand (black), one above it supply (red): see classify().

Shared file: the same text lives in rvrvmys/levels-app (wick_boxes.py) and rvrvmys/AutoTasks (markethealth/wick_boxes.py).
Change both together.
"""
import numpy as np
import pandas as pd

MAX_WICKS = 6
DEMAND_COLOR, SUPPLY_COLOR = "#000000", "#D32F2F"


def atr_series(df: pd.DataFrame, length: int = 14) -> pd.Series:
    """The script's atr() (simple average of the true range) as a series; tests hold the two equal."""
    pc = df["Close"].shift(1)
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(length).mean()


try:                                          # one swing-point finder: the script's own
    from .spy_qqq_levels import find_pivots   # AutoTasks: markethealth/spy_qqq_levels.py
except ImportError:
    from spy_qqq_levels import find_pivots    # the levels app


def pivots(df: pd.DataFrame, window: int):
    """(bar position, price, "H" | "L") for every swing high / low, from spy_qqq_levels.find_pivots (dates -> positions)."""
    pos = {d: i for i, d in enumerate(df.index)}
    return [(pos[d], float(p), k) for d, p, k in find_pivots(df, window)]


def ignition_bars(df: pd.DataFrame, range_atr: float = 1.5, vol_mult: float = 1.5, vol_bars: int = 20) -> set[int]:
    """Positions of candles whose range is at least range_atr x the ATR before them on at least vol_mult x the average
    volume of the vol_bars before (an empty set when the data has no volume)."""
    h, l = df["High"].to_numpy(float), df["Low"].to_numpy(float)
    v = df["Volume"].to_numpy(float) if "Volume" in df else np.zeros(len(df))
    a = atr_series(df).to_numpy(float)
    if not np.nansum(v) > 0:                 # no volume data (an index): "high volume" cannot be checked, so no ignition candles
        return set()
    out = set()
    for i in range(15, len(df)):
        if not a[i - 1] > 0 or h[i] - l[i] < range_atr * a[i - 1]:
            continue
        vb = v[max(0, i - vol_bars):i]
        if not (len(vb) and vb.mean() > 0 and v[i] >= vol_mult * vb.mean()):
            continue
        out.add(i)
    return out


def wick_boxes(df: pd.DataFrame, window: int, display_bars: int, tol_atr: float = 0.1, max_wicks: int = MAX_WICKS,
               max_boxes: int = 20, half_life: float = 0.5, ign_range_atr: float = 1.5, ign_vol_mult: float = 1.5) -> list[dict]:
    """Boxes in the last display_bars bars of df (pivots use `window` bars each side). Each: kind "L" (made of low wicks)
    / "H" (high wicks), low, high, x0 (oldest wick's index label), x_last, wicks (2..max_wicks), ign (an ignition candle
    is in it), score (recency-weighted wicks, doubled with an ignition candle)."""
    df = df[~df.index.duplicated(keep="last")]                 # pivots() maps dates to positions: labels must be unique
    n = len(df)
    a = float(atr_series(df).iloc[-1])
    if not a > 0 or n < 20:
        return []
    o, h, l, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    tol = tol_atr * a
    start = n - display_bars
    ign = {i for i in ignition_bars(df, ign_range_atr, ign_vol_mult) if i >= start}
    swing = {(i, k) for i, _, k in pivots(df, window) if i >= start}
    out = []
    for kind in ("L", "H"):
        pts = sorted({i for i, k in swing if k == kind} | ign, reverse=True)            # newest first
        span = {i: ((l[i], min(o[i], c[i])) if kind == "L" else (max(o[i], c[i]), h[i])) for i in pts}
        touches = lambda i, j: span[i][0] <= span[j][1] + tol and span[j][0] <= span[i][1] + tol
        used = set()
        for seed in pts:
            if seed in used:
                continue
            members, edges = [seed], []
            grown = True
            while grown and len(members) < max_wicks:
                grown = False
                for j in pts:
                    if j in used or j in members:
                        continue
                    hit = [m for m in members if touches(m, j)]
                    if hit:
                        members.append(j)
                        edges += [(m, j) for m in hit]
                        grown = True
                        break
            if len(members) < 2:
                continue
            used.update(members)
            los, his = [], []
            for i, j in edges:                                                           # where two wicks connect
                lo, hi = max(span[i][0], span[j][0]), min(span[i][1], span[j][1])
                if hi < lo:                                                              # only within the tolerance: a point
                    lo = hi = (lo + hi) / 2
                los.append(lo)
                his.append(hi)
            lo, hi = min(los), max(his)
            if hi - lo < 0.1 * a:
                mid = (lo + hi) / 2
                lo, hi = mid - 0.05 * a, mid + 0.05 * a
            has_ign = any(m in ign for m in members)
            out.append({"kind": kind, "low": float(lo), "high": float(hi), "x0": df.index[min(members)],
                        "x_last": df.index[max(members)], "wicks": len(members), "ign": has_ign,
                        "score": float(sum(0.5 ** ((n - 1 - j) / (half_life * display_bars)) for j in members)) * (2.0 if has_ign else 1.0)})
    out.sort(key=lambda z: z["score"], reverse=True)
    return out[:max_boxes]


def classify(boxes: list[dict], close: float) -> list[dict]:
    """Below the last close: demand (black). Above it: supply (red). A box the close is inside goes by its middle."""
    out = []
    for b in boxes:
        demand = (b["low"] + b["high"]) / 2 <= close
        out.append(dict(b, side="Demand" if demand else "Supply", color=DEMAND_COLOR if demand else SUPPLY_COLOR,
                        label=f"{'Demand' if demand else 'Supply'} {b['low']:.2f}–{b['high']:.2f} "
                              f"({b['wicks']} wicks{', ignition' if b['ign'] else ''})"))
    return out
