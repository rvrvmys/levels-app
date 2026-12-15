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
            if move < p.depart_atr or not prior_ok:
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


def wick_levels(df: pd.DataFrame, window: int, display_bars: int, tol_atr: float = 0.15, min_wicks: int = 2,
                max_lines: int = 16, half_life: float = 0.5) -> list[dict]:
    """Horizontal lines connecting swing wicks (highs with highs, lows with lows) that sit within tol_atr x ATR of
    each other. The newest wick of a line sets its price and older wicks join it when they are within the tolerance,
    so recent wicks have precedence over old ones. Lines are ranked by wicks joined, each weighted by recency
    (half_life = fraction of the chart window after which a wick counts half), and the best max_lines kept.
    Each: price, kind "H" | "L", x0 (oldest wick's label), x_last (newest), wicks, score."""
    n = len(df)
    a = float(atr_series(df).iloc[-1])
    if not a > 0:
        return []
    start = n - display_bars
    ps = [p for p in pivots(df, window) if p[0] >= start]
    lines = []
    for kind in ("H", "L"):
        mine = sorted((p for p in ps if p[2] == kind), key=lambda p: -p[0])     # newest first
        used = set()
        for k, (i, price, _) in enumerate(mine):
            if k in used:
                continue
            group = [k]
            for m in range(k + 1, len(mine)):
                if m not in used and abs(mine[m][1] - price) <= tol_atr * a:
                    group.append(m)
            if len(group) < min_wicks:
                continue
            used.update(group)
            idx = [mine[g][0] for g in group]
            weights = [0.5 ** ((n - 1 - j) / (half_life * display_bars)) for j in idx]
            lines.append({"price": price, "kind": kind, "x0": df.index[min(idx)], "x_last": df.index[max(idx)],
                          "wicks": len(group), "score": float(sum(weights))})
    lines.sort(key=lambda z: z["score"], reverse=True)
    return lines[:max_lines]


def color_lines(lines: list[dict], zones: list[dict], atr_value: float, tol_atr: float = 0.25) -> list[dict]:
    """Black for every wick line; blue for a line through swing HIGHS that sits in (or within tol_atr x ATR of) a supply /
    resistance zone: the wicks that reversed down from supply."""
    out = []
    for w in lines:
        supply = w["kind"] == "H" and any(z["type"] in ("Supply", "Resistance")
                                          and z["low"] - tol_atr * atr_value <= w["price"] <= z["high"] + tol_atr * atr_value
                                          for z in zones)
        out.append(dict(w, color="#0057FF" if supply else "#000000", supply=supply))
    return out
