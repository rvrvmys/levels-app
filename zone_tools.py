"""Zone tools shared by the levels app and the AutoTasks reports: supply / demand zones, the broken-zone rule and the chart height.

Supply / demand zones: horizontal boxes where swing wicks connect.

A wick runs from the candle's base (the edge of its body) to its tip: for a swing low from the tip up to the bottom of the
body, for a swing high from the top of the body up to the tip. Two or more wicks (up to MAX_WICKS) that overlap (within a
small tolerance) are connected into one box. The box runs from the lowest to the highest point where wicks connect (the
stretch covered by two or more of them). Lows connect with lows, highs with highs. Newest wicks are taken first.
Ignition candles (a range of ign_range_atr x ATR or more on ign_vol_mult x average volume or more; none when the data has no volume) count as wicks
even when they are not swing points, and zones holding one rank first.
A zone below the last close is demand (black), one above it supply (red): see classify().

Broken zones (owner, 2026-11-22 / 12-15): a support / resistance zone price went straight through RETIRE_CROSSINGS times since
its last swing point is dropped (build_zones_retiring).
Tall charts (owner, 2026-12-15): height_factor() grows a chart's height with the price range it shows so the zones do not overlap.

Shared file: the same text lives in rvrvmys/levels-app (zone_tools.py) and rvrvmys/AutoTasks (markethealth/zone_tools.py).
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


def pivots(df: pd.DataFrame, window: int):
    """(bar position, price, "H" | "L") for every swing high / low: the bars whose high is the highest (low the lowest) of the
    `window` bars each side and itself, the same points as spy_qqq_levels.find_pivots (ties count), in the same order
    (bar by bar, high before low), worked out with numpy windows (about four times quicker, owner 2026-12-17)."""
    h, l = df["High"].to_numpy(float), df["Low"].to_numpy(float)
    n, w = len(h), window
    if n <= 2 * w:
        return []
    win = 2 * w + 1
    view = np.lib.stride_tricks.sliding_window_view
    hi = h[w:n - w] == view(h, win).max(axis=1)
    lo = l[w:n - w] == view(l, win).min(axis=1)
    out = []
    for k in np.flatnonzero(hi | lo):
        i = int(k) + w
        if hi[k]:
            out.append((i, float(h[i]), "H"))
        if lo[k]:
            out.append((i, float(l[i]), "L"))
    return out


def ignition_bars(df: pd.DataFrame, range_atr: float = 1.5, vol_mult: float = 1.5, vol_bars: int = 20,
                  atr: pd.Series | None = None) -> set[int]:
    """Positions of candles whose range is at least range_atr x the ATR before them on at least vol_mult x the average
    volume of the vol_bars before (an empty set when the data has no volume)."""
    h, l = df["High"].to_numpy(float), df["Low"].to_numpy(float)
    v = df["Volume"].to_numpy(float) if "Volume" in df else np.zeros(len(df))
    a = (atr_series(df) if atr is None else atr).to_numpy(float)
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


def supply_demand_zones(df: pd.DataFrame, window: int, display_bars: int, tol_atr: float = 0.1, max_wicks: int = MAX_WICKS,
                        max_sd_zones: int = 20, half_life: float = 0.5, ign_range_atr: float = 1.5, ign_vol_mult: float = 1.5) -> list[dict]:
    """Boxes in the last display_bars bars of df (pivots use `window` bars each side). Each: kind "L" (made of low wicks)
    / "H" (high wicks), low, high, x0 (oldest wick's index label), x_last, wicks (2..max_wicks), ign (an ignition candle
    is in it), score (recency-weighted wicks, doubled with an ignition candle)."""
    df = df[~df.index.duplicated(keep="last")]                 # the zones' x0 / x_last labels (and the tests) want unique dates
    n = len(df)
    atr = atr_series(df)
    a = float(atr.iloc[-1])
    if not a > 0 or n < 20:
        return []
    o, h, l, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    tol = tol_atr * a
    start = n - display_bars
    ign = {i for i in ignition_bars(df, ign_range_atr, ign_vol_mult, atr=atr) if i >= start}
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
    return out[:max_sd_zones]


def classify(sd_zones: list[dict], close: float, prev_close: float | None = None, unit: str = "today") -> list[dict]:
    """Below the last close: demand (black). Above it: supply (red). A zone the close is inside goes by its middle.
    prev_close (the close before): a zone the last close broke through (up through a supply zone's top, or down through
    a demand zone's bottom) is "broken": drawn dashed in the colour it had, labelled, so the chart shows what an alert
    called a supply zone breakout (owner, 2026-12-17: the zone had flipped to demand and looked missing). unit names
    the bar in the label: "today" on a daily chart, "this week" on a weekly one (prev_close is then last week's close)."""
    out = []
    for b in sd_zones:
        demand = (b["low"] + b["high"]) / 2 <= close
        up = prev_close is not None and prev_close <= b["high"] < close          # supply zone broken today (now demand)
        down = prev_close is not None and prev_close >= b["low"] > close         # demand zone broken today (now supply)
        broken = up or down
        color = SUPPLY_COLOR if up else DEMAND_COLOR if down else DEMAND_COLOR if demand else SUPPLY_COLOR
        side = "Demand" if demand else "Supply"
        note = f" - supply zone broken {unit}" if up else f" - demand zone broken {unit}" if down else ""
        out.append(dict(b, side=side, color=color, broken=broken,
                        label=f"{side} {b['low']:.2f}–{b['high']:.2f} "
                              f"({b['wicks']} wicks{', ignition' if b['ign'] else ''}){note}"))
    return out


# --------------------------------------------------------------------------
# Broken support / resistance zones
# --------------------------------------------------------------------------
RETIRE_CROSSINGS = 2


def crossings(closes: np.ndarray, low: float, high: float) -> int:
    """How many times closes went straight through [low, high]: from below low to above high, or back."""
    side = np.where(closes > high, 1, np.where(closes < low, -1, 0))
    side = side[side != 0]
    return int((side[1:] != side[:-1]).sum()) if len(side) > 1 else 0


def build_zones_retiring(given_build_zones, df: pd.DataFrame, window: int, max_zones: int, retire: int | None = RETIRE_CROSSINGS):
    """The script's build_zones (`given_build_zones`) without the zones price went straight through `retire` times since their
    last pivot; the same choice of the strongest (half each side of the price) over the zones left. Each zone also gets
    "flipped": crossed once since its last pivot. retire None keeps every zone, as the script was given."""
    if retire is None:
        return given_build_zones(df, window, max_zones)
    every = given_build_zones(df, window, 10 ** 6)        # all of them (the cut below is the script's own)
    if not every:
        return every
    closes = df["Close"].to_numpy(float)
    swings = pivots(df, window)
    kept = []
    for z in every:
        last = max((i for i, p, _ in swings if z["low"] <= p <= z["high"]), default=None)
        crossed = crossings(closes[last + 1:], z["low"], z["high"]) if last is not None else 0
        if crossed < retire:
            kept.append(dict(z, flipped=crossed == 1))
    kept.sort(key=lambda z: z["score"], reverse=True)       # the script's choice, as in build_zones
    supports = [z for z in kept if z["type"] == "Support"]
    resists = [z for z in kept if z["type"] == "Resistance"]
    half = max_zones // 2
    chosen = supports[:half] + resists[:half]
    leftovers = [z for z in kept if z not in chosen]
    chosen += leftovers[:max_zones - len(chosen)]
    chosen.sort(key=lambda z: z["mid"], reverse=True)
    return chosen


# --------------------------------------------------------------------------
# Chart height
# --------------------------------------------------------------------------
def height_factor(df: pd.DataFrame, base_log_range: float = 0.25, per_log: float = 1.5, cap: float = 2.5) -> float:
    """1.0 for a chart whose bars span up to about a quarter in price (SPY's year), growing with the log of high / low beyond
    that, at most `cap`: multiply the chart's usual height by it so sd_zones and zones of a big mover do not pile up."""
    lo, hi = float(df["Low"].min()), float(df["High"].max())
    if not lo > 0 or hi <= lo:
        return 1.0
    return float(min(cap, max(1.0, 1.0 + per_log * (np.log(hi / lo) - base_log_range))))
