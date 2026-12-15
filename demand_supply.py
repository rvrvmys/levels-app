"""Demand / supply zones from base + departure patterns, and horizontal wick levels.

Pure numpy / pandas, no plotting. Input: OHLC(V) bars, oldest first, with a DatetimeIndex.

Demand zone (price declines, bases, then leaves up):   Supply zone (price rallies, bases, then leaves down):
  1. the close before the base is below its close PRIOR_BARS earlier   (opposite for supply)
  2. a base of BASE_MIN..BASE_MAX small candles (range <= BASE_CANDLE_ATR x ATR, whole base <= BASE_HEIGHT_ATR x ATR)
  3. the first candle after the base is a momentum candle that closes beyond the base (body >= MOMENTUM_BODY_ATR x ATR)
  4. within DEPART_BARS candles a close at least DEPART_ATR x ATR beyond the base
  Zone: top = highest high of the base, bottom = lowest low of the base (wicks included), drawn from the base's first
  candle to the right.
Status after the departure: fresh (price has not come back), tested (traded back into it, closes held outside),
invalidated (a close through the far side: dropped).
Score: departure size, narrow base, volume on the departure, departure breaking the prior swing, freshness.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Params:
    atr_len: int = 14
    base_min: int = 1
    base_max: int = 5
    base_candle_atr: float = 0.8      # a base candle's high-low range at most this many ATR
    base_height_atr: float = 1.5      # the whole base's high-low at most this many ATR
    momentum_body_atr: float = 0.7    # the leaving candle's body at least this many ATR
    depart_atr: float = 2.0           # a close this many ATR beyond the base ...
    depart_bars: int = 3              # ... within this many candles after the base
    prior_bars: int = 8               # the move into the base: close before the base vs this many bars earlier
    require_prior: bool = True        # False: no decline-before-demand / rally-before-supply requirement
    swing_bars: int = 20              # departure must close beyond the highest high / lowest low of this many bars before the base
    vol_bars: int = 20
    max_zones: int = 6


DEFAULT = Params()


def atr_series(df: pd.DataFrame, length: int = 14) -> pd.Series:
    pc = df["Close"].shift(1)
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(length).mean()


def _touch_episodes(touch: np.ndarray) -> int:
    """Number of separate runs of True."""
    t = touch.astype(int)
    return int(((t[1:] == 1) & (t[:-1] == 0)).sum() + (1 if len(t) and t[0] == 1 else 0))


def detect(df: pd.DataFrame, window: int | None = None, p: Params = DEFAULT, include_invalid: bool = False) -> list[dict]:
    """All demand / supply zones whose base starts in the last `window` bars (default: all bars), strongest first,
    before the max_zones cut (see select). Each zone: type "Demand" / "Supply", low, high, mid, x0 / x1 (index
    labels of the base's first candle and the departure candle), status, tests, depart_atr, base_bars, vol_ratio,
    structure, score."""
    n = len(df)
    if n < p.atr_len + p.prior_bars + p.base_max + p.depart_bars + 2:
        return []
    o, h, l, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    v = df["Volume"].to_numpy(float) if "Volume" in df else np.zeros(n)
    a = atr_series(df, p.atr_len).to_numpy(float)
    first = max(p.atr_len + p.prior_bars, 0 if window is None else n - window)
    found = []
    for d in range(first + 1, n):                       # d: the candle that leaves the base
        for length in range(p.base_max, p.base_min - 1, -1):
            s = d - length                              # the base is bars s .. d-1
            if s < p.atr_len + p.prior_bars or s < first:
                continue
            ref = a[s - 1]                              # ATR before the base: what "small" is judged against
            if not ref > 0:
                continue
            hi, lo = h[s:d].max(), l[s:d].min()
            if (h[s:d] - l[s:d]).max() > p.base_candle_atr * ref or hi - lo > p.base_height_atr * ref:
                continue
            body = abs(c[d] - o[d])
            up = c[d] > hi and c[d] > o[d]
            dn = c[d] < lo and c[d] < o[d]
            if not (up or dn) or body < p.momentum_body_atr * ref:
                continue
            end = min(d + p.depart_bars, n - 1)
            if up:
                move = (c[d:end + 1].max() - hi) / ref
                prior_ok = c[s - 1] < c[s - 1 - p.prior_bars]
                lookback = h[max(0, s - p.swing_bars):s].max()
                structure = bool(c[d:end + 1].max() > lookback)
            else:
                move = (lo - c[d:end + 1].min()) / ref
                prior_ok = c[s - 1] > c[s - 1 - p.prior_bars]
                lookback = l[max(0, s - p.swing_bars):s].min()
                structure = bool(c[d:end + 1].min() < lookback)
            if move < p.depart_atr or (p.require_prior and not prior_ok):
                continue
            vb = v[max(0, s - p.vol_bars):s]
            vol_ratio = float(v[d:end + 1].mean() / vb.mean()) if len(vb) and vb.mean() > 0 else float("nan")
            z = {"type": "Demand" if up else "Supply", "low": float(lo), "high": float(hi), "mid": float((lo + hi) / 2),
                 "x0": df.index[s], "x1": df.index[d], "i0": s, "i1": d, "depart_atr": float(move), "base_bars": length,
                 "base_atr": float((hi - lo) / ref), "vol_ratio": vol_ratio, "structure": structure}
            # freshness: after the departure window
            j0 = min(d + p.depart_bars + 1, n)
            status, tests = "fresh", 0
            if j0 < n:
                if up:
                    touch, broken = l[j0:] <= hi, c[j0:] < lo
                else:
                    touch, broken = h[j0:] >= lo, c[j0:] > hi
                if broken.any():
                    status = "invalidated"
                    touch = touch[:int(np.argmax(broken))]
                if touch.any():
                    tests = _touch_episodes(touch)
                    if status != "invalidated":
                        status = "tested"
            z["status"], z["tests"] = status, tests
            if status == "invalidated" and not include_invalid:
                break
            z["score"] = score(z)
            found.append(z)
            break                                       # longest valid base for this departure
    # the same area found twice (neighbouring departures): keep the stronger one
    found.sort(key=lambda z: z["score"], reverse=True)
    kept = []
    for z in found:
        if not any(k["type"] == z["type"] and z["low"] <= k["high"] and k["low"] <= z["high"] for k in kept):
            kept.append(z)
    return kept


def score(z: dict) -> float:
    vol = 1.0 if np.isnan(z["vol_ratio"]) else min(z["vol_ratio"], 3.0) / 3.0 * 2.0
    fresh = {"fresh": 2.0, "tested": 1.0 if z["tests"] < 3 else 0.0, "invalidated": 0.0}[z["status"]]
    return float(min(z["depart_atr"], 6.0) / 6.0 * 3.0 + max(0.0, 1.0 - z["base_atr"] / 1.5) + vol
                 + (1.0 if z["structure"] else 0.0) + fresh)


def select(zones: list[dict], max_zones: int = 6, weight: float = 0.0) -> list[dict]:
    """Strongest max_zones, at most half from each side first (as the swing-zone chart does). `weight` is added to
    every score (the weekly chart gets a timeframe bonus), shown in z["score"]."""
    zs = [dict(z, score=z["score"] + weight) for z in zones]
    zs.sort(key=lambda z: z["score"], reverse=True)
    half = max_zones // 2
    chosen = [z for z in zs if z["type"] == "Demand"][:half] + [z for z in zs if z["type"] == "Supply"][:half]
    chosen += [z for z in zs if z not in chosen][:max_zones - len(chosen)]
    chosen.sort(key=lambda z: z["mid"], reverse=True)
    return chosen


def demand_supply_zones(df: pd.DataFrame, window: int, p: Params = DEFAULT, weight: float = 0.0) -> list[dict]:
    return select(detect(df, window, p), p.max_zones, weight)


# --------------------------------------------------------------------------
# Version 2: ignition candle + the base it took off from
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class IgnitionParams:
    atr_len: int = 14
    depart_atr: float = 1.25          # a close this many ATR beyond the base ...
    depart_bars: int = 3              # ... within this many candles, the ignition candle included
    ign_range_atr: float = 1.0        # the ignition candle's high-low at least this many ATR
    ign_close_frac: float = 0.35      # and it closes in the top (up) / bottom (down) this fraction of its range
    vol_mult: float = 1.5             # the ignition candle's volume at least this x the average of vol_bars before (0 = off)
    vol_bars: int = 20
    base_max: int = 5                 # the base: up to this many candles before the ignition candle ...
    base_range_frac: float = 0.75     # ... each no taller than this fraction of the ignition candle's range and closing inside the base
    base_height_atr: float = 2.0      # the whole base no taller than this many ATR (oldest candles dropped until it fits)
    swing_bars: int = 20
    flips: int = 1                    # broken once it turns the other way (demand -> supply); broken again: dropped
    max_zones: int = 6


IGNITION = IgnitionParams()


def detect_ignition(df: pd.DataFrame, window: int | None = None, p: IgnitionParams = IGNITION,
                    include_invalid: bool = False) -> list[dict]:
    """Zones from ignition candles: a strong candle that takes off with volume out of a base. A bullish ignition marks
    its base (the candles just before, wicks included) as demand; a bearish one marks supply. The zone stays in force
    until a close goes through its far side; it then becomes the opposite kind (broken demand = supply, "flipped") and,
    broken again, is dropped. Zone dicts as detect(), plus "origin" (the kind it was born as), "flipped", "break_x"."""
    n = len(df)
    if n < p.atr_len + p.base_max + p.depart_bars + 3:
        return []
    o, h, l, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    v = df["Volume"].to_numpy(float) if "Volume" in df else np.zeros(n)
    has_vol = bool(np.nansum(v) > 0)
    a = atr_series(df, p.atr_len).to_numpy(float)
    first = max(p.atr_len + 1, 0 if window is None else n - window)
    found = []
    for d in range(first + 1, n):
        ref = a[d - 1]
        rng = h[d] - l[d]
        if not ref > 0 or rng < p.ign_range_atr * ref or c[d] == o[d]:
            continue
        up = c[d] > o[d]
        loc = (c[d] - l[d]) / rng if up else (h[d] - c[d]) / rng
        if loc < 1 - p.ign_close_frac:
            continue
        vb = v[max(0, d - p.vol_bars):d]
        vol_ratio = float(v[d] / vb.mean()) if has_vol and len(vb) and vb.mean() > 0 else float("nan")
        if p.vol_mult and has_vol and not (vol_ratio >= p.vol_mult):
            continue
        length = 1                                      # the base: the candles just before, not taller than the ignition's range
        while (length < p.base_max and d - length - 1 >= first - p.base_max
               and (h[d - length - 1] - l[d - length - 1]) <= p.base_range_frac * rng
               and l[d - length:d].min() <= c[d - length - 1] <= h[d - length:d].max()):   # it closed inside the base so far
            length += 1
        s = d - length
        while length > 1 and h[s:d].max() - l[s:d].min() > p.base_height_atr * ref:
            length -= 1
            s = d - length
        hi, lo = float(h[s:d].max()), float(l[s:d].min())
        if hi - lo > p.base_height_atr * ref or s < first:
            continue
        end = min(d + p.depart_bars - 1, n - 1)
        if up:
            if c[d] <= hi:
                continue
            move = (c[d:end + 1].max() - hi) / ref
            structure = bool(c[d:end + 1].max() > h[max(0, s - p.swing_bars):s].max())
        else:
            if c[d] >= lo:
                continue
            move = (lo - c[d:end + 1].min()) / ref
            structure = bool(c[d:end + 1].min() < l[max(0, s - p.swing_bars):s].min())
        if move < p.depart_atr:
            continue
        role, origin, flips, tests, touched, broke = ("Demand" if up else "Supply"), ("Demand" if up else "Supply"), 0, 0, False, None
        invalid = False
        for j in range(min(d + p.depart_bars, n), n):
            if role == "Demand":
                hit, through = l[j] <= hi, c[j] < lo
            else:
                hit, through = h[j] >= lo, c[j] > hi
            if through:
                if flips >= p.flips:
                    invalid = True
                    break
                flips, role, tests, touched, broke = flips + 1, ("Supply" if role == "Demand" else "Demand"), 0, False, df.index[j]
            elif hit:
                if not touched:
                    tests += 1
                touched = True
            else:
                touched = False
        if invalid and not include_invalid:
            continue
        status = "invalidated" if invalid else ("tested" if tests else "fresh")
        z = {"type": role, "origin": origin, "flipped": flips > 0, "break_x": broke, "low": lo, "high": hi, "mid": (lo + hi) / 2,
             "x0": df.index[s], "x1": df.index[d], "i0": s, "i1": d, "depart_atr": float(move), "base_bars": length,
             "base_atr": float((hi - lo) / ref), "vol_ratio": vol_ratio, "structure": structure, "status": status, "tests": tests}
        z["score"] = score_ignition(z)
        found.append(z)
    found.sort(key=lambda z: z["score"], reverse=True)
    kept = []
    for z in found:
        if not any(k["type"] == z["type"] and z["low"] <= k["high"] and k["low"] <= z["high"] for k in kept):
            kept.append(z)
    return kept


def score_ignition(z: dict) -> float:
    vol = 1.0 if np.isnan(z["vol_ratio"]) else min(z["vol_ratio"], 4.0) / 4.0 * 2.0
    fresh = {"fresh": 2.0, "tested": 1.0 if z["tests"] < 3 else 0.0, "invalidated": 0.0}[z["status"]]
    return float(min(z["depart_atr"], 4.0) / 4.0 * 3.0 + vol + (1.0 if z["structure"] else 0.0) + fresh
                 - (0.5 if z["flipped"] else 0.0))


def ignition_zones(df: pd.DataFrame, window: int, p: IgnitionParams = IGNITION, weight: float = 0.0) -> list[dict]:
    return select(detect_ignition(df, window, p), p.max_zones, weight)


# --------------------------------------------------------------------------
# Horizontal wick levels
# --------------------------------------------------------------------------
def pivots(df: pd.DataFrame, window: int):
    """(index position, price, "H" | "L") for every bar whose high / low is the extreme of `window` bars each side."""
    h, l = df["High"].to_numpy(float), df["Low"].to_numpy(float)
    out = []
    for i in range(window, len(df) - window):
        if h[i] == h[i - window:i + window + 1].max():
            out.append((i, float(h[i]), "H"))
        if l[i] == l[i - window:i + window + 1].min():
            out.append((i, float(l[i]), "L"))
    return out


def wick_boxes(df: pd.DataFrame, window: int, display_bars: int, tol_atr: float = 0.15, min_wicks: int = 2,
               max_boxes: int = 16, max_thick_atr: float = 0.5, half_life: float = 0.5) -> list[dict]:
    """Small rectangles where swing wicks overlap: lows with lows (kind "L", demand side, black) and highs with highs
    (kind "H", resistance side, blue). A low's wick runs from its tip up to the bottom of the candle body, a high's from
    the top of the body to its tip. Wicks join a box when any part of them overlaps (within tol_atr x ATR), so wicks
    whose tips are not level still connect through their shared stretch. The newest wick sets the box (precedence to
    recent wicks), older ones join it; the box is the stretch all of its wicks share (a thin band when they only touch
    within the tolerance), at most max_thick_atr x ATR thick, measured from the tip edge. Ranked by wicks joined, each
    weighted by recency (half_life = fraction of the chart window after which a wick counts half).
    Each: kind, low, high, x0 (oldest wick's label), x_last, wicks, score, color."""
    n = len(df)
    a = float(atr_series(df).iloc[-1])
    if not a > 0:
        return []
    o, h, l, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    tol = tol_atr * a
    start = n - display_bars
    ps = [p for p in pivots(df, window) if p[0] >= start]
    out = []
    for kind in ("L", "H"):
        # (bar, wick bottom, wick top)
        mine = sorted(((i, l[i], min(o[i], c[i])) if kind == "L" else (i, max(o[i], c[i]), h[i])
                       for i, _, k in ps if k == kind), key=lambda w: -w[0])           # newest first
        used = set()
        for k, (i, a_lo, a_hi) in enumerate(mine):
            if k in used:
                continue
            group = [k] + [m for m in range(k + 1, len(mine)) if m not in used
                           and mine[m][1] <= a_hi + tol and mine[m][2] >= a_lo - tol]
            if len(group) < min_wicks:
                continue
            used.update(group)
            lo = max(mine[g][1] for g in group)
            hi = min(mine[g][2] for g in group)
            if hi - lo < 0.1 * a:                                                   # only touching: a thin band
                mid = (lo + hi) / 2
                lo, hi = mid - 0.05 * a, mid + 0.05 * a
            if kind == "L":
                hi = min(hi, lo + max_thick_atr * a)
            else:
                lo = max(lo, hi - max_thick_atr * a)
            idx = [mine[g][0] for g in group]
            out.append({"kind": kind, "low": float(lo), "high": float(hi), "x0": df.index[min(idx)],
                        "x_last": df.index[max(idx)], "wicks": len(group),
                        "score": float(sum(0.5 ** ((n - 1 - j) / (half_life * display_bars)) for j in idx)),
                        "color": "#000000" if kind == "L" else "#0057FF"})
    out.sort(key=lambda z: z["score"], reverse=True)
    return out[:max_boxes]
