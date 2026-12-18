"""Zone tools shared by the levels app and the AutoTasks reports: supply / demand zones, the broken-zone rule and the chart height.

Supply / demand zones: horizontal boxes where swing wicks connect.

A wick runs from the candle's base (the edge of its body) to its tip: for a swing low from the tip up to the bottom of the
body, for a swing high from the top of the body up to the tip. Two or more wicks (up to MAX_WICKS) that overlap (within a
small tolerance) are connected into one box. Lows connect with lows, highs with highs. Newest wicks are taken first.
Box edges, wick tip to body edge (owner, 2026-12-18, from the supply / demand books): a demand box runs from its lowest wick
tip (distal, where a stop goes) up to its highest body bottom (proximal); a supply box from its lowest body top up to its
highest wick tip.
Ignition candles (a range of ign_range_atr x ATR or more on ign_vol_mult x average volume or more; none when the data has no volume) count as wicks
even when they are not swing points, and zones holding one rank first. An ignition candle on its own is a zone too (owner,
2026-12-18: a single wick is a base): an up candle's lower wick a demand box, a down candle's upper wick a supply box.

Textbook zones (txtbook_zones, owner 2026-12-18): the books' base + departure zones, drawn beside the wick boxes; see there.
A zone below the last close is demand (black), one above it supply (red): see classify().

Broken zones (owner, 2026-11-22 / 12-15): a support / resistance zone price went straight through RETIRE_CROSSINGS times since
its last swing point is dropped (build_zones_retiring).
Tall charts (owner, 2026-12-15): height_factor() grows a chart's height with the price range it shows so the zones do not overlap.

Shared file: the same text lives in rvrvmys/levels-app (zone_tools.py) and rvrvmys/AutoTasks (markethealth/zone_tools.py).
Change both together.
"""
import numpy as np
import pandas as pd

try:                                         # AutoTasks: the thresholds in common/settings.py (owner, 2026-12-18); the levels app
    import importlib                         # has no such file and keeps the same numbers below
    _S = importlib.import_module("common.settings")
except ImportError:
    _S = None
_get = lambda name, default: getattr(_S, name, default)

MAX_WICKS = _get("MAX_WICKS", 6)
MIN_WICKS = _get("MIN_WICKS", 2)             # swing wicks a box needs (1: any swing wick is a zone on its own)
LONE_IGNITION = _get("LONE_IGNITION", True)  # an ignition candle alone is a zone (owner, 2026-12-18)
IGNITION_VOL_BARS = _get("IGNITION_VOL_BARS", 20)        # sessions in the ignition candle's average volume
IGNITION_SCORE = _get("IGNITION_SCORE", 2.0)             # a box with an ignition candle: score x this (ranks first)
MIN_BOX_ATR = _get("MIN_BOX_ATR", 0.1)                   # a thinner box is widened to this many ATR around its middle
MAX_SD_ZONES = _get("MAX_SD_ZONES", 20)                  # boxes kept, highest score first
SD_HALF_LIFE = _get("SD_HALF_LIFE", 0.5)                 # a wick this share of the chart old counts half
TXT_LEG_BARS = _get("TXT_LEG_BARS", 5)                   # textbook pattern: the leg into the base (rally / drop) over this many bars
IGNITION_RANGE_ATR, IGNITION_VOL, WICK_TOL_ATR = _get("IGNITION_RANGE_ATR", 1.5), _get("IGNITION_VOL", 1.5), _get("WICK_TOL_ATR", 0.1)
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


def ignition_bars(df: pd.DataFrame, range_atr: float = IGNITION_RANGE_ATR, vol_mult: float = IGNITION_VOL, vol_bars: int = IGNITION_VOL_BARS,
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


def supply_demand_zones(df: pd.DataFrame, window: int, display_bars: int, tol_atr: float = WICK_TOL_ATR, max_wicks: int = MAX_WICKS,
                        max_sd_zones: int = MAX_SD_ZONES, half_life: float = SD_HALF_LIFE, ign_range_atr: float = IGNITION_RANGE_ATR,
                        ign_vol_mult: float = IGNITION_VOL) -> list[dict]:
    """Boxes in the last display_bars bars of df (pivots use `window` bars each side). Each: kind "L" (made of low wicks)
    / "H" (high wicks), low, high, x0 (oldest wick's index label), x_last, wicks (2..max_wicks; 1 for a lone ignition
    candle), ign (an ignition candle is in it), score (recency-weighted wicks, doubled with an ignition candle)."""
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
            members = [seed]
            grown = True
            while grown and len(members) < max_wicks:
                grown = False
                for j in pts:
                    if j in used or j in members:
                        continue
                    if any(touches(m, j) for m in members):
                        members.append(j)
                        grown = True
                        break
            lone_ign = LONE_IGNITION and len(members) == 1 and seed in ign and (c[seed] > o[seed]) == (kind == "L")
            if len(members) < MIN_WICKS and not lone_ign:                                # a lone ignition candle:
                continue                                                                 # its wick on the side it left from
            used.update(members)
            lo, hi = min(span[m][0] for m in members), max(span[m][1] for m in members)   # wick tip to body edge
            if hi - lo < MIN_BOX_ATR * a:
                mid = (lo + hi) / 2
                lo, hi = mid - MIN_BOX_ATR / 2 * a, mid + MIN_BOX_ATR / 2 * a
            has_ign = any(m in ign for m in members)
            out.append({"kind": kind, "low": float(lo), "high": float(hi), "x0": df.index[min(members)],
                        "x_last": df.index[max(members)], "wicks": len(members), "ign": has_ign,
                        "score": float(sum(0.5 ** ((n - 1 - j) / (half_life * display_bars)) for j in members)) * (IGNITION_SCORE if has_ign else 1.0)})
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
                              f"({b['wicks']} wick{'s' if b['wicks'] != 1 else ''}{', ignition' if b['ign'] else ''}){note}"))
    return out


# --------------------------------------------------------------------------
# Textbook supply / demand zones (base + departure)
# --------------------------------------------------------------------------
TXT_DEMAND_COLOR, TXT_SUPPLY_COLOR = "#1565C0", "#EF6C00"   # blue / orange, dotted: apart from the wick boxes (black / red)


def txtbook_zones(df: pd.DataFrame, display_bars: int, depart_atr: float = _get("TXT_DEPART_ATR", 1.5),
                  depart_body: float = _get("TXT_DEPART_BODY", 0.5), base_body: float = _get("TXT_BASE_BODY", 0.5),
                  max_base: int = _get("TXT_MAX_BASE", 6), min_base: int = _get("TXT_MIN_BASE", 1), max_touches: int = _get("TXT_MAX_TOUCHES", 1),
                  per_side: int = _get("TXT_PER_SIDE", 3)) -> list[dict]:
    """The books' supply / demand zones (owner, 2026-12-18; Seiden / Online Trading Academy, Wyckoff): where price LEFT fast.
    * Departure: a candle with a range of depart_atr x the ATR before it or more and a body of depart_body of its range or more.
      Up = demand, down = supply.
    * Base: the min_base (1) to max_base candles right before it whose bodies are under base_body of their range (no base, no zone).
    * Edges: demand from the lowest low of the base and the departure candle (distal) up to the highest body top of the
      base (proximal); supply from the lowest body bottom of the base (proximal) up to the highest high (distal). The
      departure must close beyond the proximal edge.
    * Pattern: the leg into the base (the close before the base vs 5 bars earlier): rally or drop, then base, then the
      departure: DBR / RBR (demand), RBD / DBD (supply).
    * Freshness: a touch is each time price comes back into the zone after leaving it; a zone touched more than
      max_touches times is used up, and one a close went through (beyond its distal edge) is gone. Both are dropped.
    * Shown: the per_side nearest left on each side (demand below the last close, supply above).
    Each: kind "demand" / "supply", low, high, x0 (first base candle), pattern, base (candles), touches, strength
    (departure range / ATR), color, label."""
    df = df[~df.index.duplicated(keep="last")]
    n = len(df)
    if n < 20:
        return []
    atr = atr_series(df).to_numpy(float)
    o, h, l, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    rng = h - l
    body = np.abs(c - o)
    small = (rng > 0) & (body < base_body * np.where(rng > 0, rng, 1))
    found = []
    for i in range(max(15, n - display_bars), n):
        a = atr[i - 1]
        if not a > 0 or rng[i] < depart_atr * a or body[i] < depart_body * rng[i] or not small[i - 1]:
            continue
        b0 = i - 1
        while b0 - 1 >= 0 and i - b0 < max_base and small[b0 - 1]:
            b0 -= 1
        if i - b0 < min_base:
            continue
        base = slice(b0, i)
        up = c[i] > o[i]
        if up:
            lo, hi = float(min(l[base].min(), l[i])), float(np.maximum(o[base], c[base]).max())
            if c[i] <= hi:
                continue
        else:
            lo, hi = float(np.minimum(o[base], c[base]).min()), float(max(h[base].max(), h[i]))
            if c[i] >= lo:
                continue
        if hi - lo <= 0:
            continue
        before = c[b0 - 1] - c[max(0, b0 - 1 - TXT_LEG_BARS)] if b0 >= 1 else 0.0
        pattern = ("R" if before > 0 else "D") + "B" + ("R" if up else "D")
        touches, inside, gone = 0, True, False      # the departure bar leaves the zone
        for j in range(i + 1, n):
            if (up and c[j] < lo) or (not up and c[j] > hi):
                gone = True
                break
            now = l[j] <= hi if up else h[j] >= lo
            if now and not inside:
                touches += 1
            inside = now
        if gone or touches > max_touches:
            continue
        found.append({"kind": "demand" if up else "supply", "low": lo, "high": hi, "x0": df.index[b0], "pattern": pattern,
                      "base": i - b0, "touches": touches, "strength": float(rng[i] / a)})
    last = float(c[-1])
    out = []
    for kind in ("demand", "supply"):
        side = [z for z in found if z["kind"] == kind]
        side.sort(key=lambda z: abs((z["low"] + z["high"]) / 2 - last))
        for z in side[:per_side]:
            fresh = "fresh" if z["touches"] == 0 else "tested once" if z["touches"] == 1 else f"tested {z['touches']}x"
            out.append(dict(z, color=TXT_DEMAND_COLOR if kind == "demand" else TXT_SUPPLY_COLOR,
                            label=f"Txtbook {kind} {z['pattern']} {z['low']:.2f}–{z['high']:.2f} ({z['base']}-candle base, "
                                  f"{z['strength']:.1f} ATR move, {fresh})"))
    return out


# --------------------------------------------------------------------------
# Broken support / resistance zones
# --------------------------------------------------------------------------
RETIRE_CROSSINGS = _get("RETIRE_CROSSINGS", 2)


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
