"""Zone tools shared by the levels app and the AutoTasks reports: supply / demand zones, the broken-zone rule and the chart height.

Supply / demand zones (supply_demand_zones, owner 2026-12-18): candle wick tips and body bases that line up, the side facing
the price only (above it candle bottoms, below it tops): SD_MIN_POINTS of them from two candles or more within SD_CONNECT_ATR
x ATR of each other; lines and boxes close together join into one box SD_BOX_ATR x ATR tall at most. Ignition candles (a
range of IGNITION_RANGE_ATR x ATR or more on IGNITION_VOL x average volume or more; none when the data has no volume) rank
first, and one on its own is a zone too (LONE_IGNITION).

Textbook zones (txtbook_zones, owner 2026-12-18): the books' base + departure zones, drawn beside them; see there.
A zone below the last close is demand (black), one above it supply (red): see classify().

Broken zones (owner, 2026-11-22 / 12-15): a support / resistance zone price went straight through RETIRE_CROSSINGS times since
its last swing point is dropped (build_zones_retiring).
Tall charts (owner, 2026-12-15): height_factor() grows a chart's height with the price range it shows so the zones do not overlap.

Shared file: the same text lives in rvrvmys/levels-app (zone_tools.py) and rvrvmys/AutoTasks (markethealth/zone_tools.py).
Change both together.
"""
import bisect

import numpy as np
import pandas as pd

try:                                         # AutoTasks: the thresholds in common/settings.py (owner, 2026-12-18); the levels app
    import importlib                         # has no such file and keeps the same numbers below
    _S = importlib.import_module("common.settings")
except ImportError:
    _S = None
_get = lambda name, default: getattr(_S, name, default)

LONE_IGNITION = _get("LONE_IGNITION", True)  # an ignition candle alone is a zone (owner, 2026-12-18)
IGNITION_VOL_BARS = _get("IGNITION_VOL_BARS", 20)        # sessions in the ignition candle's average volume
IGNITION_SCORE = _get("IGNITION_SCORE", 2.0)             # a box with an ignition candle: score x this (ranks first)
MIN_BOX_ATR = _get("MIN_BOX_ATR", 0.1)                   # a thinner box is widened to this many ATR around its middle
SD_HALF_LIFE = _get("SD_HALF_LIFE", 0.5)                 # a candle this share of the chart old counts half
TXT_LEG_BARS = _get("TXT_LEG_BARS", 5)                   # textbook pattern: the leg into the base (rally / drop) over this many bars
IGNITION_RANGE_ATR, IGNITION_VOL = _get("IGNITION_RANGE_ATR", 1.5), _get("IGNITION_VOL", 1.5)
SD_CONNECT_ATR = _get("SD_CONNECT_ATR", 0.02)            # points: tips / bases within this many ATR of each other connect
SD_LINE_ATR = _get("SD_LINE_ATR", 0.1)                   # a zone this many ATR tall or less is a "line" (owner, 2026-12-18) ...
SD_MERGE_LINE_ATR = _get("SD_MERGE_LINE_ATR", 0.1)       # ... a line this close to a zone of its side joins it in one box
SD_MERGE_BOX_ATR = _get("SD_MERGE_BOX_ATR", 0.05)        # boxes this close to each other join too (never over SD_BOX_ATR tall)
SD_DENSE_POINTS = _get("SD_DENSE_POINTS", 4)             # ... this many or more connected rank first
SD_MIN_POINTS = _get("SD_MIN_POINTS", 3)                 # a zone needs this many tips / bases, any mix (from 2 candles or more)
SD_POINT_WINDOW = _get("SD_POINT_WINDOW", 0)             # candles for the points: 0 = every candle (owner, 2026-12-18: META's
                                                         # 720.75 tips / bases were no swing points); n = swings of n bars each side
SD_BOX_ATR = _get("SD_BOX_ATR", 0.5)                     # owner, 2026-12-18: a joined supply / demand box is at most this many ATR tall
SD_FACING = _get("SD_FACING", True)                      # owner, 2026-12-18: above the price only candle BOTTOMS (low tip, body
                                                         # bottom) connect and count, below it only TOPS (high tip, body top)
SD_WEEKLY_CONNECT = _get("SD_WEEKLY_CONNECT", 2.5)       # owner, 2026-12-19: a weekly chart connects within this x SD_CONNECT_ATR (the box's value)
SD_REJECT_WICK = _get("SD_REJECT_WICK", 0.25)            # owner, 2026-12-19: a rejection (supply) / support (demand) wick is this share of the candle's range or more
SD_PER_SIDE = _get("SD_PER_SIDE", 4)                     # points boxes shown: the ones price is in, and this many nearest above
                                                         # and below the last close (owner, 2026-12-18, META: the zones near price)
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


def supply_demand_zones(df: pd.DataFrame, window: int, display_bars: int, per_side: int | None = None,
                        half_life: float = SD_HALF_LIFE, ign_range_atr: float = IGNITION_RANGE_ATR, ign_vol_mult: float = IGNITION_VOL,
                        connect_atr: float | None = None, dense_points: int = SD_DENSE_POINTS,
                        min_points: int = SD_MIN_POINTS, point_window: int | None = None,
                        facing: bool | None = None, box_atr: float | None = None,
                        reject_wick: float | None = None) -> list[dict]:
    """Supply / demand boxes in the last display_bars bars of df where candles' wick TIPS and body BASES line up (owner, 2026-12-18: narrow boxes, a
    connection only tip to tip, base to base or tip to base, never a tip in the middle of another wick).
    * Points: every candle but the last (point_window 0; else the swing highs / lows of min(point_window, window) bars each side) gives
      its high and low (tips) and its body top and bottom (bases). One pool: a price level is a level. facing (SD_FACING):
      above the close before the last (so a zone broken or entered today keeps its side) only the candles' low tips and body
      bottoms count, below it only high tips and body tops.
    * A zone: min_points (3) or more points, any mix of tips and bases, from two candles or more, all within connect_atr
      (SD_CONNECT_ATR, 0.02) x ATR of each other. dense_points (4) or more rank first.
    * Picked best first (dense, then recency-weighted points, + half per swing high / low candle (pivots of `window` bars),
      doubled with an ignition candle), each candle side in one
      zone. Shown: the zones the last close is in and the per_side nearest above and below it.
    * Box: the connected points (at least MIN_BOX_ATR x ATR tall: a "line"). Then merge_zones (owner, 2026-12-18): lines
      within SD_MERGE_LINE_ATR (0.1) x ATR of a zone and boxes within SD_MERGE_BOX_ATR (0.05) x ATR of each other join
      into one box, never taller than box_atr (SD_BOX_ATR, 0.5) x ATR.
    * A lone ignition candle (LONE_IGNITION): its own tip and base, box_atr x ATR from the base at most.
    * Rejection tips (owner, 2026-12-19): above the price a candle's HIGH tip also connects when its upper wick is
      SD_REJECT_WICK (a quarter) of its range or more; below it a long lower wick's low tip. A weekly chart (bars 4+ days
      apart) connects within SD_WEEKLY_CONNECT (2.5) x connect_atr.
    * Counted (owner, 2026-12-19): rejections = candles of the chart (not today's) whose upper wick
      (SD_REJECT_WICK, a quarter of the range or more) reached into or through a supply zone and closed below it; for
      a demand zone, lower wicks that dipped into it and closed above (price supporting). visits = separate times price
      came into the zone, from its first candle to today.
    Each: kind "L" / "H", low, high, x0, x_last, wicks (candles), points, tips, bases, dense, ign, rejections, visits, score."""
    per_side = SD_PER_SIDE if per_side is None else per_side
    point_window = SD_POINT_WINDOW if point_window is None else point_window
    facing = SD_FACING if facing is None else facing
    box_atr = SD_BOX_ATR if box_atr is None else box_atr
    connect_atr = SD_CONNECT_ATR if connect_atr is None else connect_atr
    df = df[~df.index.duplicated(keep="last")]
    n = len(df)
    reject_wick = SD_REJECT_WICK if reject_wick is None else reject_wick
    if n > 2 and isinstance(df.index, pd.DatetimeIndex) and pd.Series(df.index[-21:]).diff().dt.days.median() >= 4:
        connect_atr *= SD_WEEKLY_CONNECT                              # weekly bars (owner, 2026-12-19)
    atr = atr_series(df)
    a = float(atr.iloc[-1])
    if not a > 0 or n < 20:
        return []
    o, h, l, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    start = max(0, n - display_bars)
    ign = {i for i in ignition_bars(df, ign_range_atr, ign_vol_mult, atr=atr) if start <= i < n - 1}   # today's candle: no point
    swing = ({(i, k) for i in range(start, n - 1) for k in ("H", "L")} if point_window <= 0 else
             {(i, k) for i, _, k in pivots(df, min(point_window, window)) if i >= start})
    weight = lambda i: 0.5 ** ((n - 1 - i) / (half_life * display_bars))
    ref = float(c[-2])                                                # the side is the one facing yesterday's close, so a zone
    piv = {(i, k) for i, _, k in pivots(df, window)}                  # price broke or entered today keeps the side it had
    out = []
    rng = np.maximum(h - l, 1e-12)
    up_wick, low_wick = (h - np.maximum(o, c)) / rng >= reject_wick, (np.minimum(o, c) - l) / rng >= reject_wick
    pts = []                                                          # (price, candle, "tip" | "base" | "rej", "H" | "L"): swing
    for i in sorted({i for i, _ in swing} | ign):                     # highs and lows together (owner, 2026-12-18: a level is a
        for side in ("H", "L"):                                       # level, whichever way price turned there)
            if (i, side) in swing or i in ign:
                tip, base = (h[i], max(o[i], c[i])) if side == "H" else (l[i], min(o[i], c[i]))
                pts += [(float(x), i, what, side) for x, what in ((tip, "tip"), (base, "base"))
                        if not facing or (x > ref if side == "L" else x < ref)]   # the side facing the price only (none at it)
                if facing and (tip > ref if side == "H" else tip < ref) and (up_wick if side == "H" else low_wick)[i]:
                    pts.append((float(tip), i, "rej", "R" + side))    # owner, 2026-12-19: a rejection wick's tip above the price
                                                                      # (a support wick's below it) forms zones too; its own key,
                                                                      # so the candle's other side stays free
    weights = [weight(i) for i in range(n)]
    swings = [((i, "H") in piv) + ((i, "L") in piv) for i in range(n)]

    def rate(k: int) -> tuple | None:
        """The window starting at free[k]: (key, points, candles, ...); key None while it overlaps a zone already picked (one box
        there; it may not once some of its points are used). None: too few points, which stays so."""
        win = free[k:bisect.bisect_right(prices, prices[k] + connect_atr * a, k)]
        if len(win) < min_points:
            return None
        bars = {p[1] for p in win}
        if len(bars) < 2:
            return None
        if any(win[0][0] <= z["high"] and z["low"] <= win[-1][0] for z in out):
            return None, win
        is_dense, has_ign = len(win) >= dense_points, bool(bars & ign)
        n_sw = sum(swings[i] for i in bars)                           # swing candles: a stronger zone (owner, 2026-12-18)
        score = (sum(weights[i] for i in bars) * (1 + 0.5 * (len(win) - len(bars))) * (1 + 0.5 * n_sw)
                 * (IGNITION_SCORE if has_ign else 1.0))
        return (is_dense, score), win, bars, has_ign, is_dense, score

    used = set()                                                      # (candle, side) already in a zone
    free = sorted(pts)
    prices = [p[0] for p in free]
    rated = [rate(k) for k in range(len(free))]                       # every window starting at a point; after each pick only the
    while True:                                                       # windows it touched are rated again (2026-12-27: was all of them)
        best = max((r for r in rated if r and r[0]), key=lambda r: r[0], default=None)      # the first of equals
        if best is None:
            break
        _, win, bars, has_ign, is_dense, score = best
        gone = {(p[1], p[3]) for p in win}
        used |= gone
        lo, hi = min(p[0] for p in win), max(p[0] for p in win)
        nh = sum(p[3] in ("H", "RL") for p in win)                   # tops below the price (support tips too): "H" (demand)
        if hi - lo < MIN_BOX_ATR * a:
            mid = (lo + hi) / 2
            lo, hi = mid - MIN_BOX_ATR / 2 * a, mid + MIN_BOX_ATR / 2 * a
            lo = max([lo] + [z["high"] for z in out if z["high"] <= mid])        # the widening stops at a neighbour zone
            hi = min([hi] + [z["low"] for z in out if z["low"] >= mid])
        out.append({"kind": "H" if nh * 2 > len(win) else "L", "low": float(lo), "high": float(hi), "x0": df.index[min(bars)],
                    "x_last": df.index[max(bars)], "wicks": len(bars), "points": len(win),
                    "tips": sum(p[2] == "tip" for p in win), "bases": sum(p[2] == "base" for p in win),
                    "rej_tips": sum(p[2] == "rej" for p in win), "dense": is_dense,
                    "swing_lows": sum((i, "L") in piv for i in bars), "swing_highs": sum((i, "H") in piv for i in bars),
                    "ign": has_ign, "score": float(score) * (2.0 if is_dense else 1.0)})
        left = [(p, r) for p, r in zip(free, rated) if (p[1], p[3]) not in gone]
        free, new = [p for p, _ in left], out[-1]
        prices = [p[0] for p in free]
        rated = [r and (rate(k) if any((p[1], p[3]) in gone for p in r[1]) else
                        (None, r[1]) if r[1][0][0] <= new["high"] and new["low"] <= r[1][-1][0] else r) for k, (_, r) in enumerate(left)]
    used_bars = {i for i, _ in used}
    for kind in ("L", "H"):
        for i in sorted(ign - used_bars) if LONE_IGNITION else ():         # a lone ignition candle, on the side it left from
            if (c[i] > o[i]) != (kind == "L"):
                continue
            tip, base = (l[i], min(o[i], c[i])) if kind == "L" else (h[i], max(o[i], c[i]))
            lo, hi = min(tip, base), max(tip, base)
            lo, hi = (lo, min(hi, lo + box_atr * a)) if kind == "H" else (max(lo, hi - box_atr * a), hi)   # SD_BOX_ATR cap
            if hi - lo < MIN_BOX_ATR * a:
                mid = (lo + hi) / 2
                lo, hi = mid - MIN_BOX_ATR / 2 * a, mid + MIN_BOX_ATR / 2 * a
            if any(lo <= z["high"] and z["low"] <= hi for z in out):
                continue                                              # inside / over a connected zone already
            out.append({"kind": kind, "low": float(lo), "high": float(hi), "x0": df.index[i], "x_last": df.index[i], "wicks": 1,
                        "points": 2, "tips": 1, "bases": 1, "dense": False, "swing_lows": int((i, "L") in piv),
                        "swing_highs": int((i, "H") in piv), "ign": True, "score": weight(i) * IGNITION_SCORE})
    out = merge_zones(out, a, box_atr, ref=ref)
    for z in out:                                                     # owner, 2026-12-19: price rejections and visits
        w = slice(start, n - 1)
        z["rejections"] = int(np.sum((h[w] >= z["low"]) & (c[w] < z["low"]) & up_wick[w]))      # shown on supply
        z["supports"] = int(np.sum((l[w] <= z["high"]) & (c[w] > z["high"]) & low_wick[w]))      # shown on demand
        i0 = int(df.index.get_loc(z["x0"]))
        touch = (h[i0:] >= z["low"]) & (l[i0:] <= z["high"])
        z["visits"] = int(touch[0]) + int(np.sum(touch[1:] & ~touch[:-1]))
    last = float(c[-1])
    above = sorted((z for z in out if z["low"] > last), key=lambda z: z["low"])[:per_side]
    below = sorted((z for z in out if z["high"] < last), key=lambda z: -z["high"])[:per_side]
    keep = [z for z in out if z["low"] <= last <= z["high"]] + above + below
    keep.sort(key=lambda z: z["score"], reverse=True)
    return keep


def merge_zones(zones: list[dict], a: float, box_atr: float = SD_BOX_ATR, line_atr: float | None = None,
                merge_line_atr: float | None = None, merge_box_atr: float | None = None, ref: float | None = None) -> list[dict]:
    """Owner, 2026-12-18: neighbouring zones of one side (both above ref or both below it; without ref, by kind) join into one box over both: a line (line_atr x ATR tall or
    less) within merge_line_atr x ATR of the next zone, any two boxes within merge_box_atr x ATR. A joined box is never
    taller than box_atr x ATR. Counts add up; the first candle, ignition and score carry over."""
    line_atr = SD_LINE_ATR if line_atr is None else line_atr
    merge_line_atr = SD_MERGE_LINE_ATR if merge_line_atr is None else merge_line_atr
    merge_box_atr = SD_MERGE_BOX_ATR if merge_box_atr is None else merge_box_atr
    out = sorted(zones, key=lambda z: z["low"])
    changed = True
    while changed:
        changed = False
        for k in range(len(out) - 1):
            x, y = out[k], out[k + 1]
            gap = y["low"] - x["high"]
            line = min(x["high"] - x["low"], y["high"] - y["low"]) <= line_atr * a + 1e-12
            side = (x["kind"] != y["kind"]) if ref is None else ((x["high"] + x["low"]) / 2 > ref) != ((y["high"] + y["low"]) / 2 > ref)
            if (side or gap > (merge_line_atr if line else merge_box_atr) * a
                    or max(x["high"], y["high"]) - min(x["low"], y["low"]) > box_atr * a + 1e-12):
                continue
            z = dict(x if x["score"] >= y["score"] else y, low=min(x["low"], y["low"]), high=max(x["high"], y["high"]),
                     x0=min(x["x0"], y["x0"]), x_last=max(x["x_last"], y["x_last"]), ign=x["ign"] or y["ign"],
                     dense=x["dense"] or y["dense"], score=x["score"] + y["score"])
            for f in ("wicks", "points", "tips", "bases", "rej_tips", "swing_lows", "swing_highs"):
                z[f] = x.get(f, 0) + y.get(f, 0)
            out[k:k + 2] = [z]
            changed = True
            break
    return out


def crowded(sd_zones: list[dict], label_h: float) -> set[int]:
    """Positions of the supply / demand zones right under another one: the gap to the next zone up is less than one label's
    height (label_h, in price). Charts draw such a zone as a thick line only when it is thin too, else as a box (owner, 2026-12-26)."""
    order = sorted(range(len(sd_zones)), key=lambda k: sd_zones[k]["low"])
    return {k for k, nxt in zip(order, order[1:]) if sd_zones[nxt]["low"] - sd_zones[k]["high"] < label_h}


def _connects(b: dict, side: str = "") -> str:
    """'2 tips + 2 bases + 1 swing low, 3 rejections, visited 4 times' (swing lows / highs: the connected candles that
    are swing points; rejections on a supply zone, supports on a demand zone: owner, 2026-12-19)."""
    r = b.get("supports" if side == "Demand" else "rejections", 0) if side else 0
    v = b.get("visits", 0)
    word = "support" if side == "Demand" else "rejection"
    return (" + ".join(f"{n} {w}{'s' if n != 1 else ''}" for n, w in ((b["tips"], "tip"), (b["bases"], "base"),
                                                                    (b.get("rej_tips", 0), "support tip" if side == "Demand" else "rejection tip"),
                                                                    (b.get("swing_lows", 0), "swing low"),
                                                                    (b.get("swing_highs", 0), "swing high")) if n)
            + (f", {r} {word}{'s' if r != 1 else ''}" if r else "")
            + (f", visited {v} time{'s' if v != 1 else ''}" if v else ""))


def came_from(closes, low: float, high: float) -> str | None:
    """Which side price came from into the zone low-high: "below" / "above", the side of the last of these closes (oldest
    first, up to the one before the judged bar) that was outside it; None when none was. The one rule for a zone's side
    and for what a break is (owner, 2026-12-22): from below it is supply / resistance and only a close above it breaks
    it; from above it is demand / support and only a close below it does. Back out the way it came: the zone held."""
    for x in reversed(list(closes)):
        if x < low:
            return "below"
        if x > high:
            return "above"
    return None


def fill_side(found: list[dict], wider, close: float) -> list[dict]:
    """found, plus wider()'s zones on a side of the price where found has none at all (owner, 2026-12-27: older candles count
    only where no recent zone is). They are marked older, never touch a zone of found, and stay while price is inside one."""
    above, below = any(z["low"] > close for z in found), any(z["high"] < close for z in found)
    if above and below:
        return found
    apart = lambda z: all(z["low"] > f["high"] or z["high"] < f["low"] for f in found)
    return found + [dict(z, older=True) for z in wider()
                    if (not above and z["high"] >= close or not below and z["low"] <= close) and apart(z)]


def classify(sd_zones: list[dict], close: float, prev_close: float | None = None, unit: str = "today",
             closes=None) -> list[dict]:
    """Below the last close: demand (black). Above it: supply (red). A zone the close is inside: see below.
    prev_close (the close before): a zone the last close broke through (up through a supply zone's top, or down through
    a demand zone's bottom) is "broken": drawn dashed in the colour it had, labelled, so the chart shows what an alert
    called a supply zone breakout (owner, 2026-12-17: the zone had flipped to demand and looked missing); it keeps its
    name too, "Supply ... - supply zone broken today", until the next bar (owner, 2026-12-21). unit names
    the bar in the label: "today" on a daily chart, "this week" on a weekly one (prev_close is then last week's close).
    Price inside a zone (owner, 2026-12-18): it keeps the side it had before price came in (from below: supply, from
    above: demand), drawn solid with its usual label (owner, 2026-12-22: dashed only once a close is all the way through)
    until a close goes through it; closes (the chart's closes, oldest first) find the last
    close outside the zone, else prev_close, else the zone's middle decides. The same close tells a break from a
    rejection when the close before was inside the zone: up from below into it and back down is supply that held, not a
    demand zone broken (owner, 2026-12-22: SPX, a gap down from inside), and the mirror for demand."""
    out = []
    hist = [float(x) for x in closes][:-1] if closes is not None else ([prev_close] if prev_close is not None else [])
    for b in sd_zones:
        inside = b["low"] <= close <= b["high"]
        came = came_from(hist, b["low"], b["high"])
        if inside and came:
            side = "Supply" if came == "below" else "Demand"
            out.append(dict(b, side=side, color=SUPPLY_COLOR if side == "Supply" else DEMAND_COLOR, broken=False, inside=True,
                            label=f"{side} {b['low']:.2f}–{b['high']:.2f} ({_connects(b, side)}{', ignition' if b['ign'] else ''})"
                                  f" - price inside the {side.lower()} zone"))
            continue
        demand = (b["low"] + b["high"]) / 2 <= close
        up = prev_close is not None and came != "above" and close > b["high"]    # supply zone broken today (demand from the next bar)
        down = prev_close is not None and came != "below" and close < b["low"]   # demand zone broken today (supply from the next bar)
        broken = up or down
        color = SUPPLY_COLOR if up else DEMAND_COLOR if down else DEMAND_COLOR if demand else SUPPLY_COLOR
        side = "Supply" if up else "Demand" if down else "Demand" if demand else "Supply"   # broken this bar: keeps its
        note = f" - supply zone broken {unit}" if up else f" - demand zone broken {unit}" if down else ""   # name (owner, 2026-12-21)
        out.append(dict(b, side=side, color=color, broken=broken, breakout="up" if up else "down" if down else "",
                        label=f"{side} {b['low']:.2f}–{b['high']:.2f} "
                              f"({_connects(b, side)}{', ignition' if b['ign'] else ''}){note}"))
    return out


# --------------------------------------------------------------------------
# Textbook supply / demand zones (base + departure)
# --------------------------------------------------------------------------
TXT_DEMAND_COLOR, TXT_SUPPLY_COLOR = "#1565C0", "#EF6C00"   # blue / orange, dotted: apart from the supply / demand boxes (black / red)


def txtbook_zones(df: pd.DataFrame, display_bars: int, depart_atr: float = _get("TXT_DEPART_ATR", 1.5),
                  depart_body: float = _get("TXT_DEPART_BODY", 0.5), base_body: float = _get("TXT_BASE_BODY", 0.5),
                  max_base: int = _get("TXT_MAX_BASE", 6), min_base: int = _get("TXT_MIN_BASE", 1), max_touches: int = _get("TXT_MAX_TOUCHES", 1),
                  per_side: int = _get("TXT_PER_SIDE", 3), depart_bars: int = _get("TXT_DEPART_BARS", 3),
                  keep_broken: bool = False) -> list[dict]:
    """The books' supply / demand zones (owner, 2026-12-18; Seiden / Online Trading Academy, Wyckoff): where price LEFT fast.
    * Departure: never today's candle (owner, 2026-12-19: it may still be forming; supply_demand_zones skips it too).
      A candle with a range of depart_atr x the ATR before it or more and a body of depart_body of its range or more,
      or (owner, 2026-12-19, an expert's rally-base-drop guide) 2 to depart_bars (3) such strong candles of one colour
      that move depart_atr x ATR together, first open to last close. Up = demand, down = supply. Departure volume
      TXT_DEPART_VOL (1.2) x the TXT_VOL_BARS (20) candles before the base or more is named in the label.
    * Base: the min_base (1) to max_base candles right before it whose bodies are under base_body of their range (no base, no zone).
    * Edges: demand from the lowest low of the base and the departure candle (distal) up to the highest body top of the
      base (proximal); supply from the lowest body bottom of the base (proximal) up to the highest high (distal). The
      departure must close beyond the proximal edge.
    * Pattern: the leg into the base (the close before the base vs 5 bars earlier): rally or drop, then base, then the
      departure: DBR / RBR (demand), RBD / DBD (supply).
    * Freshness: a touch is each time price comes back into the zone after leaving it; a zone touched more than
      max_touches times is used up, and one a close went through (beyond its distal edge) is gone. Both are dropped.
    * Shown: the per_side nearest left on each side (demand below the last close, supply above). keep_broken (the levels
      app, owner 2026-12-19): a zone the LAST close went through is kept too, breakout "up" (supply) / "down" (demand),
      so the chart can blink it; otherwise breakout is "".
    Each: kind "demand" / "supply", low, high, x0 (first base candle), pattern, base (candles), touches, strength
    (departure move / ATR), depart (candles), vol (departure volume x, 0 under TXT_DEPART_VOL)."""
    df = df[~df.index.duplicated(keep="last")]
    n = len(df)
    if n < 20:
        return []
    atr = atr_series(df).to_numpy(float)
    o, h, l, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    v = df["Volume"].to_numpy(float) if "Volume" in df else np.zeros(n)
    rng = h - l
    body = np.abs(c - o)
    small = (rng > 0) & (body < base_body * np.where(rng > 0, rng, 1))
    found = []
    for i in range(max(15, n - display_bars), n - 1):                # today's (maybe still forming) candle is no departure, as
                                                                      # in supply_demand_zones (owner, 2026-12-19)
        a = atr[i - 1]
        if not a > 0 or body[i] < depart_body * rng[i] or not small[i - 1]:
            continue
        up = c[i] > o[i]
        e, move = i, rng[i]                                           # e: the departure's last candle
        if rng[i] < depart_atr * a:
            e = None
            for k in range(i + 1, min(n - 1, i + depart_bars)):           # a run of strong candles of one colour
                if (c[k] > o[k]) != up or rng[k] <= 0 or body[k] < depart_body * rng[k]:
                    break
                if abs(c[k] - o[i]) >= depart_atr * a:
                    e, move = k, abs(c[k] - o[i])
                    break
            if e is None:
                continue
        b0 = i - 1
        while b0 - 1 >= 0 and i - b0 < max_base and small[b0 - 1]:
            b0 -= 1
        if i - b0 < min_base:
            continue
        lo, hi = ((float(min(l[b0:i].min(), l[i])), float(np.maximum(o[b0:i], c[b0:i]).max())) if up else
                  (float(np.minimum(o[b0:i], c[b0:i]).min()), float(max(h[b0:i].max(), h[i]))))
        if (up and c[e] <= hi) or (not up and c[e] >= lo) or hi - lo <= 0:
            continue
        before = c[b0 - 1] - c[max(0, b0 - 1 - TXT_LEG_BARS)] if b0 >= 1 else 0.0
        pattern = ("R" if before > 0 else "D") + "B" + ("R" if up else "D")
        touches, inside, gone, broke = 0, True, False, ""      # the departure bars leave the zone
        for j in range(e + 1, n):
            if (up and c[j] < lo) or (not up and c[j] > hi):
                gone = not (keep_broken and j == n - 1)
                broke = "" if gone else "down" if up else "up"
                break
            now = l[j] <= hi if up else h[j] >= lo
            if now and not inside:
                touches += 1
            inside = now
        if gone or touches > max_touches:
            continue
        z = {"kind": "demand" if up else "supply", "low": lo, "high": hi, "x0": df.index[b0], "pattern": pattern,
             "base": i - b0, "touches": touches, "strength": float(move / a), "depart": e - i + 1, "breakout": broke}
        pv = v[max(0, b0 - _get("TXT_VOL_BARS", 20)):b0]                 # departure volume, named in the label
        vol = float(v[i:e + 1].mean() / pv.mean()) if len(pv) and pv.mean() > 0 else 0.0
        z["vol"] = vol if vol >= _get("TXT_DEPART_VOL", 1.2) else 0.0
        found.append(z)
    last = float(c[-1])
    unit = "this week" if n > 2 and isinstance(df.index, pd.DatetimeIndex) and pd.Series(df.index[-21:]).diff().dt.days.median() >= 4 else "today"
    lo_b, hi_b = np.minimum(o, c)[max(0, n - display_bars):], np.maximum(o, c)[max(0, n - display_bars):]
    h_d, l_d = h[max(0, n - display_bars):], l[max(0, n - display_bars):]
    out = []
    for kind in ("demand", "supply"):
        side = [z for z in found if z["kind"] == kind]
        side.sort(key=lambda z: abs((z["low"] + z["high"]) / 2 - last))
        for z in side[:per_side]:
            fresh = "fresh" if z["touches"] == 0 else "tested once" if z["touches"] == 1 else f"tested {z['touches']}x"
            inn = lambda x: int(((x >= z["low"]) & (x <= z["high"])).sum())      # the chart's tips / bases inside (owner, 2026-12-18)
            z = (dict(z, tips=inn(l_d), bases=inn(lo_b)) if kind == "supply" else dict(z, tips=inn(h_d), bases=inn(hi_b))) \
                if SD_FACING else dict(z, tips=inn(h_d) + inn(l_d), bases=inn(lo_b) + inn(hi_b))   # supply: bottoms, demand: tops
            extra = f", {z['vol']:.1f}x volume" if z.get("vol") else ""
            out.append(dict(z, color=TXT_DEMAND_COLOR if kind == "demand" else TXT_SUPPLY_COLOR,
                            inside=z["low"] <= last <= z["high"],
                            label=f"Txtbook {kind} {z['pattern']} {z['low']:.2f}–{z['high']:.2f} ({z['base']}-candle base, "
                                  f"{z['strength']:.1f} ATR {str(z['depart']) + '-candle ' if z['depart'] > 1 else ''}move{extra}, "
                                  f"{fresh}; {z['tips']} tips + {z['bases']} bases inside)"
                                  + (" - price inside" if z["low"] <= last <= z["high"] else "")
                                  + (f" - broken {unit}" if z["breakout"] else "")))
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
    """_build_zones_retiring's zones, one the price is inside named by where price came from (came_from; owner, 2026-12-22:
    the same rule as the supply / demand zones): from below resistance, from above support; the script's own name (by the
    zone's middle) when no close shown was outside it. Which zones are drawn does not change."""
    closes = df["Close"].to_numpy(float)
    out = []
    for z in _build_zones_retiring(given_build_zones, df, window, max_zones, retire):
        came = came_from(closes[:-1], z["low"], z["high"]) if z["low"] <= closes[-1] <= z["high"] else None
        out.append(dict(z, type="Resistance" if came == "below" else "Support") if came else z)
    return out


def _build_zones_retiring(given_build_zones, df: pd.DataFrame, window: int, max_zones: int, retire: int | None = RETIRE_CROSSINGS):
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
