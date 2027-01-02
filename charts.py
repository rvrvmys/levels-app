"""Interactive candlestick charts (Plotly) for the levels app, returned as self-contained HTML for st.components.

* candles drawn from the bars, y axis fitted to the candles (not the zones), re-fitted to the visible candles when you
  zoom the x axis; scroll to zoom, drag an axis to stretch it, double-click for the next period (ZOOM_STEPS)
* a horizontal and a vertical line follow the mouse with the price (and % from the last close) and the date under it
* zones as bands from where they start to the right edge; small unfilled supply / demand zones where wicks overlap (black / red); dotted textbook zones (blue / orange); SMAs
"""
import json

import pandas as pd
import plotly.graph_objects as go
from plotly.utils import PlotlyJSONEncoder
import pricefeed
import zone_tools as wb

SMA_COLORS = {"EMA(9)": "#81C784", 21: "#9C4DCC", 35: "#FB8C00", 50: "#000000", 200: "#64B5F6"}   # EMA 9 light green; 21 light purple, 50 black, 200 light blue (owner, 2026-12-21), 35 orange (2026-12-23)
GREEN, RED = "#2E9E4F", "#E04646"
UP, DOWN = "#26A69A", "#EF5350"


def _missing_days(df: pd.DataFrame) -> list[str]:
    days = pd.bdate_range(df.index[0], df.index[-1])
    return [d.strftime("%Y-%m-%d") for d in days.difference(df.index.normalize())]


VOL_AVG_BARS = 20                             # relative volume: the candle's volume over the 20-bar average (20 days / 20 weeks)


def candle_hover(df: pd.DataFrame) -> list[str]:
    """The candle hover in 3 lines (owner, 2026-12-21): 'OHL: 34.50, 38.00, 33.00', then 'C: 36.00 ▲ +2.50%' (arrow and
    % green up / red down, from the previous close), then 'Rel Vol: 1.35x; 21/12/26' (the date dd/mm/yy; no volume: the date alone)."""
    vol = df["Volume"].astype(float) if "Volume" in df else pd.Series(0.0, index=df.index)
    avg = df["VolAvg20"] if "VolAvg20" in df else vol.rolling(VOL_AVG_BARS).mean()
    prev = df["Close"].shift()
    out = []
    for d, o, h, low, c, p, v, a in zip(df.index, df["Open"], df["High"], df["Low"], df["Close"], prev, vol, avg):
        lines = [f"OHL: {o:,.2f}, {h:,.2f}, {low:,.2f}"]
        if p == p and p:
            pct = (c / p - 1) * 100
            col, arrow = (GREEN, "▲") if pct > 0 else (RED, "▼") if pct < 0 else ("#222", "")
            lines.append(f"C: {c:,.2f} <span style='color:{col}'>{arrow} {pct:+.2f}%</span>")
        else:
            lines.append(f"C: {c:,.2f}")
        day = f"{d:%d/%m/%y}"                       # the candle's date, dd/mm/yy (owner, 2026-12-21)
        lines.append(f"Rel Vol: {v / a:.2f}x; {day}" if v > 0 and a > 0 else day)
        out.append("<br>".join(lines))
    return out


VOL_PANE_PX, VOL_GAP_PX = 130, 8              # the volume pane's height and the gap above it, in pixels (a taller chart for a big
#                                               mover grows the price pane, not the volume bars)


def vol_pane(height: int, has_volume: bool = True) -> tuple[float, float]:
    """(volume pane top, price pane bottom) as shares of the plot area; (0, 0) when the data has no volume (an index):
    no volume pane, the price pane takes it all."""
    if not has_volume:
        return 0.0, 0.0
    plot = max(height - 120, 300)                 # the plot area: the chart's height less its top / bottom margins
    return VOL_PANE_PX / plot, (VOL_PANE_PX + VOL_GAP_PX) / plot
VOL_MIN = 1.0                                 # owner, 2026-12-20: a bar only for a candle at 1.0x its 20-bar average volume or more
VOLUME_WICK, SMALL_BODY, DOJI_BODY = 0.5, 0.3, 0.1   # AutoTasks' shared volume-candle rule (markethealth/marketdata.volume_study)


def volume_side(o: float, h: float, l: float, c: float) -> str:
    """'green' / 'red' / '' (Doji) for a candle's volume bar, AutoTasks' shared rule (owner, 2026-12-20: red on down days,
    except a reversal wick flips it): a red candle with a lower wick of half the range or more (LW Red) counts green, a
    small-body green one (body 30% of the range or less) with an upper wick of half the range or more (UW Green) counts
    red; a Doji (body 10% of the range or less) gets no bar."""
    rng = h - l
    if not rng > 0:
        return ""
    body, top, bottom = abs(c - o), max(o, c), min(o, c)
    if body / rng <= DOJI_BODY:
        return ""
    if c < o:
        return "green" if (bottom - l) / rng >= VOLUME_WICK else "red"
    return "red" if (h - top) / rng >= VOLUME_WICK and body / rng <= SMALL_BODY else "green"


def volume_bars(df: pd.DataFrame) -> tuple[list, list, list, list]:
    """(dates, heights, colours, hover) of the volume bars: candles at VOL_MIN x their 20-bar average volume or more (the
    "VolAvg20" column, else worked out from the bars shown), height = that ratio, coloured by volume_side."""
    if "Volume" not in df:
        return [], [], [], []
    vol = df["Volume"].astype(float)
    avg = df["VolAvg20"] if "VolAvg20" in df else vol.rolling(VOL_AVG_BARS).mean()
    xs, ys, cols, hov = [], [], [], []
    for d, o, h, l, c, v, a in zip(df.index, df["Open"], df["High"], df["Low"], df["Close"], vol, avg):
        if not (v > 0 and a > 0) or v / a < VOL_MIN:
            continue
        side = volume_side(float(o), float(h), float(l), float(c))
        if not side:
            continue
        flipped = (side == "green") != (c >= o)
        xs.append(d); ys.append(round(v / a, 2)); cols.append(UP if side == "green" else DOWN)
        hov.append(f"{v / a:.2f}x volume" + (" (reversal wick: counted " + side + ")" if flipped else ""))
    return xs, ys, cols, hov


ST_PERIOD, ST_MULT = 10, 4.0                  # Supertrend(10, 4) (owner, 2026-12-21), the stdist rule (AutoTasks stdist/core.py)
ST_BULL, ST_BEAR = "#43A047", "#B71C1C"      # mid green bull line, dark red bear line (owner, 2026-12-23; were cyan / orange)


def supertrend(df: pd.DataFrame, period: int = ST_PERIOD, multiplier: float = ST_MULT) -> pd.DataFrame:
    """TradingView's Supertrend (ATR = RMA of the true range), as stdist's core.supertrend: columns supertrend and
    trend (1 bull, -1 bear), NaN for the first `period` bars."""
    high, low, close = df["High"].to_numpy(float), df["Low"].to_numpy(float), df["Close"].to_numpy(float)
    pc = df["Close"].shift()
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / period, adjust=False).mean().to_numpy()
    hl2 = (high + low) / 2
    n = len(close)
    up, dn, trend, line = [0.0] * n, [0.0] * n, [1] * n, [float("nan")] * n
    for i in range(n):
        up[i], dn[i] = hl2[i] - multiplier * atr[i], hl2[i] + multiplier * atr[i]
        if i == 0:
            line[i] = up[i]
            continue
        if close[i - 1] > up[i - 1]:
            up[i] = max(up[i], up[i - 1])
        if close[i - 1] < dn[i - 1]:
            dn[i] = min(dn[i], dn[i - 1])
        trend[i] = trend[i - 1]
        if trend[i] == -1 and close[i] > dn[i - 1]:
            trend[i] = 1
        elif trend[i] == 1 and close[i] < up[i - 1]:
            trend[i] = -1
        line[i] = up[i] if trend[i] == 1 else dn[i]
    out = pd.DataFrame({"supertrend": line, "trend": trend}, index=df.index)
    out.iloc[:period] = float("nan")
    return out


HOVER_BG, HOVER_EDGE = "#FFF9C4", "#B8A200"   # hover boxes: light yellow, dark text (owner, 2026-12-20)
def price_px(top: float) -> int:
    """Pixels the mouse line's price needs right of the candles (12 px bold, _JS tag), for a chart whose highest price is
    top; 6 characters at least, for the volume pane's '12.34x' (owner, 2026-12-30: the price is on the right)."""
    return round(max(len(f"{top * 1.05:.2f}"), 6) * 6.7) + 6


def right_margin(sd_zones: list[dict], top: float, weekly_zones: list[dict] | None = None) -> int:
    """Pixels right of the candles: room for the supply / demand labels and the mouse line's price, so they never cover a
    candle (owner, 2026-12-23). Support / resistance labels sit inside their bands (owner, 2026-12-20)."""
    return max([price_px(top)] + [round(len(short_label(z)) * 5.7) + 12 for z in sd_zones] + [round((len(z["label"]) + 2) * 6.3) + 12 for z in weekly_zones or []])


def short_label(z: dict) -> str:
    """A zone's short label on the chart (owner, 2026-12-20: the long ones wasted the right side); the full label shows
    when the pointer is on it. 'Res 241.04–244.93', 'Supply 170.14–171.61', 'Txt supply DBD 199.81–208.81'; a zone broken
    today / this week gets a '*' (not one with price inside; owner, 2026-12-22)."""
    rng = f"{z['low']:.2f}–{z['high']:.2f}"
    if "type" in z:                                                   # support / resistance (spy_qqq_levels)
        return f"{'Sup' if z['type'] == 'Support' else 'Res'} {rng}"
    star = "*" if z.get("breakout") or z.get("broken") else ""
    if "pattern" in z:                                                # textbook (zone_tools.txtbook_zones)
        return f"Txt {z['kind']} {z['pattern']} {rng}{star}"
    return f"{z.get('side', 'Zone')} {rng}{star}"                     # supply / demand (zone_tools.classify)


def _full(label: str) -> dict:
    """The annotation's hover: the full label, a little bigger, on light yellow."""
    return dict(hovertext=label, hoverlabel=dict(bgcolor=HOVER_BG, bordercolor=HOVER_EDGE, font=dict(size=13, color="#222")))


LABEL_PX = 15                                 # a zone label's height in pixels (10 px font + padding)
BOX_MIN_PX = 8                                # a zone close to the next one is still a box when it is this tall with the whole chart shown (owner, 2026-12-26)


BLINK_ALPHA = 0.996                          # a zone broken today / this week: its line has this opacity, which app.BLINK_CSS
#                                              finds in the chart's SVG and blinks (owner, 2026-12-19)


BLINK_CSS = ("@keyframes zoneblink {0%, 100% {opacity: 1} 50% {opacity: 0.1}} "
             f".shapelayer path[style*='stroke-opacity: {BLINK_ALPHA}'], .scatterlayer path[style*='stroke-opacity: {BLINK_ALPHA}'] {{animation: zoneblink 1.2s ease-in-out infinite}}")


def _blink(color: str) -> str:
    """'#D32F2F' -> 'rgba(211,47,47,0.996)': the same colour, marked for blinking."""
    h = color.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{BLINK_ALPHA})" if len(h) == 6 else color


def txt_label_spots(taken: list[tuple[float, float]], txt_zones: list[dict], label_h: float) -> list[tuple[float, str]]:
    """(y, yanchor) for each textbook zone's label (owner, 2026-12-19: they ran into the supply / demand labels): under the
    box (its low, "top") as before; if that band of label_h (price) overlaps a label already placed (taken: (low, high)
    bands) put it over the box (its high, "bottom"); if both are taken, under the box anyway."""
    taken, out = list(taken), []
    hits = lambda a, b: any(a < hi and lo < b for lo, hi in taken)
    for tz in txt_zones:
        under, over = (tz["low"] - label_h, tz["low"]), (tz["high"], tz["high"] + label_h)
        (y, anchor), band = ((tz["high"], "bottom"), over) if hits(*under) and not hits(*over) else ((tz["low"], "top"), under)
        taken.append(band)
        out.append((y, anchor))
    return out


def _draw_zones(fig: go.Figure, seen: pd.DataFrame, end, zones: list[dict], sd_zones: list[dict], txt_zones: list[dict],
                ah: dict | None, pane: float, prev: dict | None = None, weekly_zones: list[dict] | None = None, weekly_averages: list[dict] | None = None) -> None:
    """One period's zones and labels (and the after-hours line) on fig: seen = the candles of the period, end = the bands'
    right end, pane = the price pane's height in pixels, prev = the previous day's high, low and close (intraday.previous_day),
    weekly_zones = the weekly chart's nearest ones for the daily chart (app.weekly_bands), weekly_averages = its averages, near: seen (app.weekly_averages)."""
    for z in zones:
        support = z["type"] == "Support"
        col = GREEN if support else RED
        fig.add_shape(type="rect", x0=z.get("x0", seen.index[0]), x1=end, y0=z["low"], y1=z["high"], xref="x", yref="y",
                      fillcolor=col, opacity=0.12, line=dict(color=col, width=0.5), layer="below")
        fig.add_annotation(x=0.003, xref="paper", xanchor="left", y=(z["low"] + z["high"]) / 2, yref="y", showarrow=False,   # inside the band, at the
                           text=short_label(z), font=dict(size=10, color="#222"), align="left", bgcolor="rgba(255,255,255,0.6)",   # chart's left edge: no right
                           **_full(z["label"]))                                                                                    # margin (owner, 2026-12-20)
    lo, hi = float(seen["Low"].min()), float(seen["High"].max())
    if ah:
        lo, hi = min(lo, ah["price"]), max(hi, ah["price"])
    span = (hi - lo) or max(hi, 1.0) * 0.1
    label_h = LABEL_PX * span * 1.08 / pane   # one label's height in price (the price pane shows span + 8%)
    crowded = wb.crowded(sd_zones, label_h)
    taken = []                                # price bands the supply / demand labels use (the textbook labels avoid them)
    for k, hl in enumerate(sd_zones):         # supply / demand zones: unfilled, thin border (black = demand, below the last close; red = supply, above it)
        dash = "dash" if hl.get("broken") else "solid"                                  # dashed: broken today
        line_col = _blink(hl["color"]) if hl.get("breakout") else hl["color"]           # broke out / down: blinks
        mid = (hl["low"] + hl["high"]) / 2
        tall = hl["high"] - hl["low"] >= label_h * BOX_MIN_PX / LABEL_PX
        if k in crowded and not tall:         # thin and right under the next zone: a thick line (owner, 2026-12-26)
            fig.add_shape(type="line", x0=hl["x0"], x1=end, y0=mid, y1=mid, xref="x", yref="y",
                          line=dict(color=line_col, width=4, dash=dash))
            y, anchor = mid, "bottom"
        else:
            fig.add_shape(type="rect", x0=hl["x0"], x1=end, y0=hl["low"], y1=hl["high"], xref="x", yref="y",
                          fillcolor="rgba(0,0,0,0)", line=dict(color=line_col, width=2 if hl.get("broken") else 1.4, dash=dash))
            y, anchor = mid if k in crowded else hl["high"], "bottom"   # crowded: the label stays at the zone's middle, clear of the next label
        taken.append((y, y + label_h))
        fig.add_annotation(x=1, xref="paper", xanchor="left", xshift=2, y=y, yref="y", yanchor=anchor, showarrow=False,
                           text=short_label(hl), font=dict(size=10, color=hl["color"]), bgcolor="rgba(255,255,255,0.7)", **_full(hl["label"]))
    for z in weekly_zones or []:              # light and dotted, a bold "W." name right of the candles (owner, 2027-01-01)
        fig.add_shape(type="rect", x0=max(z["x0"], seen.index[0]), x1=end, y0=z["low"], y1=z["high"], xref="x", yref="y", opacity=0.6,
                      fillcolor="rgba(0,0,0,0)", line=dict(color=z["color"], width=2, dash="2px,4px"))
        y0, y1 = lo - span * 0.05, hi + span * 0.05      # the prices the view opens with
        out = 1 if z["low"] >= y1 else -1 if z["high"] <= y0 else 0
        if out:                               # beyond them: the name at that edge with an arrow
            y = y1 - label_h if out > 0 else y0
        else:                                 # over, under or in the middle of the box, where no other name is
            places = [min(z["high"], y1 - label_h), max(z["low"] - label_h, y0), (z["low"] + z["high"] - label_h) / 2]
            y = next((p for p in places if not any(p < b and a < p + label_h for a, b in taken)), places[0])
        while out and any(y < b - 1e-9 and a + 1e-9 < y + label_h for a, b in taken) and y0 <= y <= y1:
            y -= out * label_h / 2
        taken.append((y, y + label_h))
        fig.add_annotation(x=1, xref="paper", xanchor="left", xshift=2, y=y, yref="y", yanchor="bottom", showarrow=False, text=z["label"] + {1: " \u2191", -1: " \u2193", 0: ""}[out],
                           font=dict(size=10, color=z["color"], weight=700), bgcolor="rgba(255,255,255,0.7)", **_full(z["full"]))
    for m in sorted(weekly_averages or [], key=lambda m: not m["near"]):      # (the far ones are there unseen: Auto refresh shows one that comes near) light dots over the newest candles in the average's color, its name as the zones' (owner, 2027-01-01)
        name, y = m["name"], m["price"] - label_h / 2
        for step in range(1, 13):             # where no other name is: at the line, else the nearest free place over or under it
            if not any(y < b - 1e-9 and a + 1e-9 < y + label_h for a, b in taken):
                break
            y = m["price"] - label_h / 2 + (step + 1) // 2 * (1 if step % 2 else -1) * label_h / 2
        if m["near"]:
            taken.append((y, y + label_h))
        fig.add_shape(type="line", name=name, visible=m["near"], x0=0.9, x1=1, y0=m["price"], y1=m["price"], xref="paper", yref="y", opacity=0.8, line=dict(color=m["color"], width=2.5, dash="2px,4px"))
        fig.add_annotation(name=name, visible=m["near"], x=1, xref="paper", xanchor="left", xshift=2, y=y, yref="y", yanchor="bottom", showarrow=False, text=average_text(m),
                           font=dict(size=10, color=m["color"], weight=700), bgcolor="rgba(255,255,255,0.7)", **_full(f"Weekly chart's {name[2:]}: {m['price']:,.2f}"))
    spots = txt_label_spots(taken, txt_zones, label_h)
    for tz, (ty, tanchor) in zip(txt_zones, spots):   # textbook zones: dotted, label under the box's bottom left (over it if taken), or at the period's start: a daily one can be older
        fig.add_shape(type="rect", x0=tz["x0"], x1=end, y0=tz["low"], y1=tz["high"], xref="x", yref="y",
                      fillcolor="rgba(0,0,0,0)", line=dict(color=_blink(tz["color"]) if tz.get("breakout") else tz["color"], width=2 if tz.get("breakout") else 1.6,
                                                                dash="dash" if tz.get("breakout") else "dot"))   # dashed: broken
        fig.add_annotation(x=max(tz["x0"], seen.index[0]), xref="x", xanchor="left", y=ty, yref="y", yanchor=tanchor, showarrow=False,
                           text=short_label(tz), font=dict(size=10, color=tz["color"]), bgcolor="rgba(255,255,255,0.7)", **_full(tz["label"]))
    if prev:                                  # short dashed lines over the newest candles, the names at their left ends (owner, 2027-01-01)
        at = prev_spot(seen, prev, label_h)
        for k, place in (("high", dict(xanchor="left", yanchor="bottom")), ("low", dict(xanchor="left", yanchor="top")), ("close", dict(xanchor="right", yanchor="middle"))):
            fig.add_shape(type="line", x0=at, x1=1, y0=prev[k], y1=prev[k], xref="paper", yref="y", line=dict(color=PREV_COLOR, width=1.4, dash="dash"))
            fig.add_annotation(x=at, xref="paper", y=prev[k], yref="y", showarrow=False, text=f"PD{k[0].upper()} {prev[k]:,.2f}",
                               font=dict(size=10, color=PREV_COLOR), bgcolor="rgba(255,255,255,0.7)", borderpad=0, **place, **_full(f"Previous day's {k} ({prev['day']:%m/%d}): {prev[k]:,.2f}"))
    if ah:                                    # (drawn last: _JS moves it)
        band = (hi - lo) * LABEL_PX * 1.2 / pane       # the label's height in price
        fig.add_shape(type="line", x0=0, x1=1, y0=ah["price"], y1=ah["price"], xref="paper", yref="y", line=dict(color="#000", width=1.5, dash="dot"))
        fig.add_annotation(x=ah_spot(seen, ah["price"], band), xref="paper", xanchor="center", y=ah["price"], yref="y", yanchor="bottom", showarrow=False,
                           text=ah_text(ah), font=dict(size=12, color="#000"), bgcolor="rgba(255,255,255,0.7)",
                           **_full(pricefeed.outside_text(ah, ah.get("close") or float(seen["Close"].iloc[-1]))))


TREND_COLORS = {"up": "#1565C0", "down": "#D81B60"}      # as intraday.TREND_COLORS
PREV_COLOR = "#8D5524"                        # the previous day's levels: brown, as on the intraday chart (intraday.PREV_COLOR)


def prev_spot(seen: pd.DataFrame, prev: dict, label_h: float) -> float:
    """Where along the opening view the previous day's lines begin: the spot nearest the right end whose names cover no candle, else near the end."""
    n, low, high = len(seen), prev["low"] - label_h, prev["high"] + label_h
    for spot in (0.92, 0.88, 0.84, 0.8, 0.75, 0.7, 0.65, 0.6, 0.55, 0.5):
        part = seen.iloc[max(0, int((spot - 0.07) * n)):int((spot + 0.07) * n) + 1]
        if not ((part["High"] >= low) & (part["Low"] <= high)).any():
            return spot
    return 0.88


def average_text(m: dict) -> str:
    return f"{m['name']} {m['price']:.2f}"


def ah_text(ah: dict) -> str:
    return f"<b>{'Pre' if ah.get('kind') == 'Pre' else 'AH'} {ah['price']:,.2f}</b>"


def trend_traces(x, trends: list[list] | None) -> list[tuple[dict, int]]:
    """(Plotly trace, period) of each line of trends, intraday.trend_lines of each period a double click shows: to the newest candle; thicker with three
    touches, a crossed one blinks (owner, 2027-01-01)."""
    out = []
    for k, t in [(k, t) for k, found in enumerate(trends or []) for t in found]:
        at, crossed = [t["x0"], len(x) - 1], t["crossed"] is not None
        color = TREND_COLORS[t["side"]]
        out.append((dict(type="scatter", x=[f"{x[i]:%Y-%m-%dT%H:%M:%S}" for i in at], y=[t["y0"] + t["slope"] * (i - t["x0"]) for i in at], mode="lines", name=f"Trend {t['side']}{' crossed' if crossed else ''}",
                         hoverinfo="skip", showlegend=not crossed, line=dict(color=_blink(color) if crossed else color, width=2.6 if t["touches"] > 2 else 1.6, dash="8px,3px")), k))
    return out


def build_figure(df: pd.DataFrame, title: str, zones: list[dict], sd_zones: list[dict], smas: dict[int, pd.Series],
                 weekly: bool, height: int = 820, txt_zones: list[dict] | None = None, ah: dict | None = None,
                 more: list[tuple] | None = None, prev: dict | None = None, trends: list[list] | None = None, weekly_zones: list[dict] | None = None, weekly_averages: list[dict] | None = None) -> go.Figure:
    """zones: dicts with low, high, type ("Support" / "Resistance"), label, optional x0.
    sd_zones: supply / demand zones: low, high, x0 (oldest wick), color, label.
    txt_zones: textbook zones (zone_tools.txtbook_zones): dotted blue (demand) / orange (supply) boxes.
    ah: the last after-hours or premarket trade (quotes.after_hours): a dotted black line, "AH" / "Pre" on it inside the chart (owner, 2026-12-23, 12-31).
    These zones are the opening period's; more: (zones, sd_zones, txt_zones) of each later zoom_steps period, drawn when a
    double click shows it (owner, 2026-12-27: the zones come from the candles on screen)."""
    x = df.index
    fig = go.Figure()
    fig.add_trace(go.Candlestick(x=x, open=df["Open"], high=df["High"], low=df["Low"], close=df["Close"], name="Price",
                                 text=candle_hover(df), hoverinfo="text",   # 3 lines, the date on the x axis (owner, 2026-12-21)
                                 hoverlabel=dict(bgcolor=HOVER_BG, font_color="#222", bordercolor=HOVER_EDGE),
                                 increasing_line_color=UP, decreasing_line_color=DOWN,
                                 increasing_fillcolor=UP, decreasing_fillcolor=DOWN, line_width=1.2, whiskerwidth=0.5))
    vx, vy, vc, vh = volume_bars(df)          # owner, 2026-12-20: relative volume bars under the price, 1.0x and over only (lighter shade: 45% opacity)
    has_vol = "Volume" in df and float(df["Volume"].fillna(0).sum()) > 0
    v_top, p_bottom = vol_pane(height, has_vol)
    fig.add_trace(go.Bar(x=vx, y=vy, marker_color=vc, marker_opacity=0.45, name="Rel volume", yaxis="y2", hovertext=vh, hoverinfo="x+text",
                         hoverlabel=dict(bgcolor=HOVER_BG, font_color="#222", bordercolor=HOVER_EDGE),
                         showlegend=False))
    for length, s in smas.items():
        fig.add_trace(go.Scatter(x=x, y=s.reindex(x), mode="lines", name=length if isinstance(length, str) else f"SMA({length})",   # "EMA(9)" comes by name
                                 line=dict(color=SMA_COLORS.get(length, "#555"), width=1.6), hoverinfo="skip"))
    if "ST" in df.columns and df["ST"].notna().any():   # Supertrend(10, 4): mid green while bull, dark red while bear
        for side, col, name in ((1, ST_BULL, "Supertrend bull"), (-1, ST_BEAR, "Supertrend bear")):
            y = df["ST"].where(df["STtrend"] == side)
            fig.add_trace(go.Scatter(x=x, y=y.reindex(x), mode="lines", name=name, connectgaps=False,
                                     line=dict(color=col, width=1.6), hoverinfo="skip"))
    found = trend_traces(x, trends)           # the last traces (_JS newTrends)
    lines = [(len(fig.data) + i, k) for i, (_, k) in enumerate(found)]      # (trace number, period) of each, for _JS
    for t, k in found:
        fig.add_trace(dict(t, visible=k == 0))
    pad_days = 10 if weekly else 4            # the supply / demand labels have their own space right of it (right_margin)
    end = x[-1] + pd.Timedelta(days=pad_days)
    lo, hi = float(df["Low"].min()), float(df["High"].max())
    if ah:                                    # after a big move the line is outside the candles: the price axis takes it in (_JS too)
        lo, hi = min(lo, ah["price"]), max(hi, ah["price"])
    span = (hi - lo) or max(hi, 1.0) * 0.1
    x_full = [x[0] - pd.Timedelta(days=3 if not weekly else 10), end]
    y_full = [lo - span * 0.04, hi + span * 0.04]
    steps = zoom_steps(x, x_full, weekly)
    seen = df[x >= steps[0][0]]               # it opens with the first step, daily 6 months, weekly 1 year (owner, 2026-12-23), prices fitted like _JS fitY
    s_lo, s_hi = float(seen["Low"].min()), float(seen["High"].max())
    if ah:
        s_lo, s_hi = min(s_lo, ah["price"]), max(s_hi, ah["price"])
    pad = ((s_hi - s_lo) or s_hi * 0.02) * 0.05
    y_open = y_full if len(steps) == 1 else [s_lo - pad, s_hi + pad]
    pane = max((height - 120) * (1 - p_bottom), 100)                 # the price pane, in pixels
    periods = ([(zones, sd_zones, txt_zones)] + list(more or []))[:len(steps)]
    drawn = []                                # each period's zones as Plotly shapes and annotations, for _JS
    for (z, sd, txt), step in zip(periods, steps):
        layer = go.Figure()
        _draw_zones(layer, df[x >= step[0]], end, z, sd, txt or [], ah, pane, prev, weekly_zones, weekly_averages)
        drawn.append({k: layer.to_plotly_json()["layout"].get(k, []) for k in ("shapes", "annotations")})
    fig.update_layout(**drawn[0])
    fig.update_layout(
        title=dict(text=title, x=0.01, y=0.98, yanchor="top", font=dict(size=15)), height=height, margin=dict(l=60, r=right_margin([z for p in periods for z in p[1]], hi, (weekly_zones or []) + [dict(label=average_text(m)) for m in weekly_averages or []]), t=80, b=40),
        xaxis=dict(rangeslider=dict(visible=False), range=steps[0],
                   rangebreaks=[] if weekly else [dict(bounds=["sat", "mon"]), dict(values=_missing_days(df))],
                   showgrid=True, gridcolor="rgba(0,0,0,0.06)", tickformat="%b %d '%y" if not weekly else "%b '%y", anchor="y2" if has_vol else "y"),
        yaxis2=dict(domain=[0, max(v_top, 0.001)], range=[0, max(vy + [2.0]) * 1.08], side="left", fixedrange=True, ticksuffix="x",
                    nticks=4, showgrid=True, gridcolor="rgba(0,0,0,0.08)", zeroline=False, visible=has_vol),
        yaxis=dict(domain=[p_bottom, 1], range=y_open, side="left", nticks=26, tickformat=",.2f",
                   showgrid=True, gridcolor="rgba(0,0,0,0.10)", minor=dict(showgrid=True, gridcolor="rgba(0,0,0,0.04)", nticks=5),
                   fixedrange=False, showspikes=False),
        showlegend=True, legend=dict(orientation="h", x=0, xanchor="left", y=1.0, yanchor="bottom"), plot_bgcolor="white",
        hovermode="x", dragmode="pan", hoverlabel=dict(font_size=12, bgcolor=HOVER_BG, font_color="#222", bordercolor=HOVER_EDGE), bargap=0.25,
    )
    fig._levels_ranges = dict(y_full=y_full, steps=steps, names=period_names(x, steps, weekly), drawn=drawn, lines=lines, trends=found)   # for chart_html's double tap
    return fig


def ah_spot(seen: pd.DataFrame, price: float, band: float) -> float:
    """Where along the opening view (0 left, 1 right) the AH label covers no candle: the free spot nearest the right end, else the middle."""
    n = len(seen)
    for spot in (0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2):
        part = seen.iloc[max(0, int((spot - 0.05) * n)):int((spot + 0.05) * n) + 1]
        if not ((part["High"] >= price) & (part["Low"] <= price + band)).any():
            return spot
    return 0.5


ZOOM_STEPS = {"daily": (6, 12, 18), "weekly": (12, 24, 36)}  # months a double click shows, then from the start again; the chart ends with the second
#                                                              unless older zones are needed (app.compute; owner, 2026-12-27)


def zoom_steps(x, x_full: list, weekly: bool) -> list[list]:
    """The x ranges a double click goes through, the whole chart last; the first is the opening view. A step that a young ticker's history
    does not fill, or that is nearly all of it, is left out."""
    out = []
    for months in ZOOM_STEPS["weekly" if weekly else "daily"]:
        start = x[-1] - pd.DateOffset(months=months)
        if x[0] <= start - pd.Timedelta(days=20):
            out.append([x[x > start][0] - pd.Timedelta(days=1), x_full[1]])
    return out + [x_full]


def names_of(x, weekly: bool) -> list[str]:
    """period_names of a chart of these dates."""
    return period_names(x, zoom_steps(x, [x[0], x[-1]], weekly), weekly)


def period_names(x, steps: list, weekly: bool) -> list[str]:
    """What the heading over the chart says at each of zoom_steps: "6 months", "2 years"; "since Nov 19 '26" for the whole chart of a
    ticker listed later than the chart's period (owner, 2026-12-23)."""
    months = ZOOM_STEPS["weekly" if weekly else "daily"]
    names = [f"{m} months" if not weekly else f"{m // 12} year{'s' if m > 12 else ''}" for m in months]
    last = next((n for n, m in zip(names, months) if abs(x[0] - (x[-1] - pd.DateOffset(months=m))) <= pd.Timedelta(days=20)),
                f"since {x[0]:%b} {x[0].day} '{x[0]:%y}")
    return names[:len(steps) - 1] + [last]


_JS = r"""
(function(){
  var gd = document.getElementById("%(id)s");
  var T = %(times)s, LO = %(lows)s, HI = %(highs)s, Y0 = %(y0)s, XS = %(steps)s, XF = XS[XS.length - 1], NAMES = %(names)s, HEAD = %(head)s, AH = %(ah)s, ZONES = %(drawn)s, SHOWN = 0, LINES = %(lines)s, OFF = {}, TRENDS = JSON.stringify(%(trends)s);
  // Plotly's date strings ("2026-02-23 09:18:58.0165") are tz-naive, like the epoch-ms times in T (pandas, read as UTC): parse them as UTC
  function ts(v){ return typeof v === "number" ? v : Date.parse(String(v).replace(" ", "T") + "Z"); }
  var wrap = gd.parentElement; wrap.style.position = "relative";
  var line = document.createElement("div"), vline = document.createElement("div"), tag = document.createElement("div");
  line.style.cssText = "position:absolute;height:0;border-top:1.5px dashed #111;pointer-events:none;display:none;z-index:50";
  vline.style.cssText = "position:absolute;width:0;border-left:1.5px dashed #111;pointer-events:none;display:none;z-index:50";
  tag.style.cssText = "position:absolute;pointer-events:none;display:none;z-index:51;background:#fff;color:#000;font:600 12px/1.2 sans-serif;padding:1px 2px;white-space:nowrap";   // the price at the line's right end, plain black (owner, 2026-12-30; was on the left axis)
  wrap.appendChild(line); wrap.appendChild(vline); wrap.appendChild(tag);
  function hide(){ line.style.display = vline.style.display = tag.style.display = "none"; }
  gd.addEventListener("mousemove", function(e){
    var fl = gd._fullLayout; if (!fl || !fl._size) return;
    var r = gd.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, s = fl._size;
    if (x < s.l || x > s.l + s.w || y < s.t || y > s.t + s.h) { hide(); return; }
    var ya = fl.yaxis, y2 = fl.yaxis2, txt;                      // the price pane, or the volume pane under it
    if (y2 && y2.visible && y > ya._offset + ya._length && y < y2._offset) { hide(); return; }   // the gap between the panes
    if (y2 && y2.visible && y >= y2._offset) {
      var r2 = y2.range; txt = (r2[1] - (y - y2._offset) / y2._length * (r2[1] - r2[0])).toFixed(2) + "x";
    } else {
      var rg = ya.range, price = rg[1] - (y - ya._offset) / ya._length * (rg[1] - rg[0]);
      txt = price.toFixed(2);
    }
    var vx = x;                                                   // the vertical line jumps to the nearest candle
    try {
      var ms = ts(fl.xaxis.p2d(x - s.l)), lo = 0, hi = T.length - 1;
      while (hi - lo > 1) { var mid = (lo + hi) >> 1; if (T[mid] <= ms) lo = mid; else hi = mid; }
      var k = Math.abs(T[lo] - ms) <= Math.abs(T[hi] - ms) ? lo : hi;
      var px = fl.xaxis._offset + fl.xaxis.d2p(T[k]);
      if (isFinite(px)) { vx = px; }
    } catch (err) {}
    line.style.display = vline.style.display = tag.style.display = "block";
    line.style.left = s.l + "px"; line.style.width = s.w + "px"; line.style.top = y + "px";
    vline.style.left = vx + "px"; vline.style.top = s.t + "px"; vline.style.height = s.h + "px";
    tag.textContent = txt; tag.style.left = Math.min(s.l + s.w + 2, wrap.clientWidth - tag.offsetWidth) + "px"; tag.style.top = (y - tag.offsetHeight / 2) + "px";   // right of the candles (price_px keeps room for it)
  });
  gd.addEventListener("mouseleave", hide);
  // double tap / double click (owner, 2026-12-23): the next step of XS (daily 6, 12 months; weekly 1, 2 years; 18 months / 3 years when needed; the last
  // is the whole chart), prices fitted, with the zones found in that period (owner, 2026-12-27); it opens with the first, and any other view (dragged, zoomed, shorter) goes back to that
  function fitY(a, b){
    var lo = Infinity, hi = -Infinity;
    for (var i = 0; i < T.length; i++) if (T[i] >= a && T[i] <= b) { if (LO[i] < lo) lo = LO[i]; if (HI[i] > hi) hi = HI[i]; }
    if (!isFinite(lo)) return Y0.slice();
    if (AH !== null && b >= T[T.length - 1]) { lo = Math.min(lo, AH); hi = Math.max(hi, AH); }    // the after-hours line, with the last candle in view
    var pad = (hi - lo || hi * 0.02) * 0.05; return [lo - pad, hi + pad];
  }
  function zonesOf(k){ SHOWN = Math.min(k, ZONES.length - 1); return {"shapes": ZONES[SHOWN].shapes, "annotations": ZONES[SHOWN].annotations}; }
  // another period: its zones and its trend lines (owner, 2027-01-01); a line switched off in the legend stays off
  function noteOff(){ LINES.forEach(function(l){ var t = gd._fullData[l[0]]; if (l[1] === SHOWN) OFF[t.name] = t.visible === "legendonly"; }); }
  function seenAs(k, name){ return k === SHOWN ? (OFF[name] ? "legendonly" : true) : false; }
  function swap(k, more){
    noteOff();
    var upd = Object.assign(zonesOf(k), more);
    if (!LINES.length) return Plotly.relayout(gd, upd);
    return Plotly.update(gd, {visible: LINES.map(function(l){ return seenAs(l[1], gd._fullData[l[0]].name); })}, upd, LINES.map(function(l){ return l[0]; })).then(heading);
  }
  // the trend lines as the newest price leaves them (Auto refresh; owner, 2027-01-01): they are the chart's last traces; fresh: trend_traces
  function newTrends(fresh){
    var now = JSON.stringify(fresh); if (now === TRENDS) return;
    noteOff(); TRENDS = now;
    var old = LINES.map(function(l){ return l[0]; }), from = gd.data.length - old.length;
    LINES = fresh.map(function(f, i){ return [from + i, f[1]]; });
    return Promise.resolve(old.length ? Plotly.deleteTraces(gd, old) : 0).then(function(){
      return fresh.length ? Plotly.addTraces(gd, fresh.map(function(f){ return Object.assign({visible: seenAs(f[1], f[0].name)}, f[0]); })) : 0; });
  }
  function near(u, v){ return Math.abs(ts(u) - ts(v)) <= 864e5; }
  // the page's heading says the period on screen (owner, 2026-12-23): "Daily (6 months)"; dragged or zoomed: its first and last day
  function heading(){
    var el = document.querySelector(".lvsub-" + HEAD), cur = gd._fullLayout.xaxis.range; if (!el) return;
    var i = XS.findIndex(function(r){ return near(cur[0], r[0]) && near(cur[1], r[1]); }), name = NAMES[i];
    if (i < 0) {
      var a = ts(cur[0]), b = ts(cur[1]), seen = T.filter(function(t){ return t >= a && t <= b; }); if (!seen.length) return;
      var day = function(t){ var d = new Date(t); return d.toLocaleString("en-US", {month: "short", timeZone: "UTC"}) + " " + d.getUTCDate() + " '" + String(d.getUTCFullYear()).slice(2); };
      name = day(seen[0]) + " to " + day(seen[seen.length - 1]) + (HEAD === "Daily" ? ", supply / demand zones " : ", zones ") + (NAMES[SHOWN].indexOf("since") ? "from " : "") + NAMES[SHOWN];   // dragged: the last period's zones stay
    } else if (Math.min(i, ZONES.length - 1) !== SHOWN) swap(i, {});       // all candles by the toolbar, say
    var text = HEAD + " (" + name + ")", node = document.createTreeWalker(el, NodeFilter.SHOW_TEXT).nextNode();
    if (node) { if (node.nodeValue !== text) node.nodeValue = text; } else el.textContent = text;     // the text only: the element is Streamlit's
  }
  gd.on("plotly_relayout", heading); heading();
  gd.on("plotly_doubleclick", function(){
    var fl = gd._fullLayout, cur = fl.xaxis.range;
    var yOf = function(k){ return k === XS.length - 1 ? Y0.slice() : fitY(ts(XS[k][0]), ts(XS[k][1])); }, yr = fl.yaxis.range;
    var at = Math.abs(fl.yaxis._length - LP0) < 2 ? XS.findIndex(function(r, i){
      var y = yOf(i), tol = (y[1] - y[0]) * 0.03;                  // a price axis stretched by hand is another view too
      return near(cur[0], r[0]) && near(cur[1], r[1]) && Math.abs(yr[0] - y[0]) < tol && Math.abs(yr[1] - y[1]) < tol; }) : -1;
    var k = (at + 1) %% XS.length, r = XS[k];
    var upd = Object.assign(paneHeight(LP0), {"xaxis.range": r.slice(), "yaxis.range": yOf(k)});
    busy = true; swap(k, upd).then(done, done);
  });
  // The chart's own height follows a y zoom-out: the price pane shrinks (volume pane and gap keep their pixels) and the
  // frame on the page with it; double tap / all candles brings the full height back.
  var H0 = gd._fullLayout.height, LP0 = gd._fullLayout.yaxis._length, MIN_PANE = Math.min(160, gd._fullLayout.yaxis._length), M = gd._fullLayout.margin;
  function paneHeight(Lp){
    var fl = gd._fullLayout, y2 = fl.yaxis2, vis = y2 && y2.visible, ya = fl.yaxis;
    var vol = vis ? y2._length : 0, gap = vis ? (y2._offset - ya._offset - ya._length) : 0;
    if (vis && gap < 0) gap = ya._offset - y2._offset - y2._length;     // the volume pane is under the price pane
    var plot = Lp + vol + gap, H = Math.round(plot + M.t + M.b), out = {"height": H};
    if (vis) { out["yaxis2.domain"] = [0, vol / plot]; out["yaxis.domain"] = [(vol + gap) / plot, 1]; }
    gd.style.height = H + "px"; wrap.style.height = H + "px";      // the page reflows around the chart (no frame, owner 2026-12-21)
    return out;
  }
  // the 30-second check (owner, 2026-12-31): only the newest candle, its averages, its volume bar, the trend lines and the AH / Pre line change; zoom, height and
  // zones stay. u: live_update's answer. app.live calls it.
  (window.__lvLive = window.__lvLive || {})[HEAD] = function(u){
    var n = T.length - 1, full = gd._fullData;
    if (!full || !document.body.contains(gd) || u.key !== %(key)s || u.t !== T[n]) return false;      // another ticker or day: not this chart's
    var fl = gd._fullLayout, a = ts(fl.xaxis.range[0]), b = ts(fl.xaxis.range[1]), yr = fl.yaxis.range, was = fitY(a, b), tol = (was[1] - was[0]) * 0.01;
    var fitted = Math.abs(yr[0] - was[0]) < tol && Math.abs(yr[1] - was[1]) < tol, lay = {};
    function put(v, x){ var all = Array.from(v); all[n] = x; return all; }
    LO[n] = u.low; HI[n] = u.high;
    ZONES.forEach(function(z){                                     // the weekly averages on the daily chart, their names move along
      z.shapes.forEach(function(s){
        var w = s.name && u.weekly[s.name], l = w && z.annotations.find(function(t){ return t.name === s.name; });
        if (!w || !l || (s.y0 === w[0] && s.visible === w[2])) return;
        l.y += w[0] - s.y0; l.text = w[1]; s.visible = l.visible = w[2];      // (only those near the price are seen)
        s.y0 = s.y1 = w[0]; Object.assign(lay, zonesOf(SHOWN));
      });
    });
    if (u.ah && AH !== null) {
      AH = u.ah.price;
      ZONES.forEach(function(z){                                   // the line and its label are the last ones drawn (_draw_zones)
        Object.assign(z.shapes[z.shapes.length - 1], {y0: AH, y1: AH});
        Object.assign(z.annotations[z.annotations.length - 1], {y: AH, text: u.ah.text, hovertext: u.ah.hover});
      });
      Object.assign(lay, zonesOf(SHOWN));
    }
    var all = fitY(-Infinity, Infinity);
    if (Math.min(u.low, AH === null ? u.low : AH) < Y0[0]) Y0[0] = all[0];
    if (Math.max(u.high, AH === null ? u.high : AH) > Y0[1]) Y0[1] = all[1];
    if (fitted) { var y = fitY(a, b); if (y[0] !== was[0] || y[1] !== was[1]) lay["yaxis.range"] = y; }      // a view stretched by hand stays
    var p = full[0], ys = [], at = [];
    full.forEach(function(tr, i){ if (tr.name in u.lines) { ys.push(put(tr.y, u.lines[tr.name])); at.push(i); } });
    var v = gd.data[1], vx = Array.from(full[1].x || []), vy = Array.from(full[1].y || []), vc = Array.from((v.marker || {}).color || []), vh = Array.from(v.hovertext || []);
    if (vx.length && ts(vx[vx.length - 1]) === u.t) [vx, vy, vc, vh].forEach(function(l){ l.pop(); });
    if (u.vol) { vx.push(u.day); vy.push(u.vol[0]); vc.push(u.vol[1]); vh.push(u.vol[2]); if (u.vol[0] * 1.08 > fl.yaxis2.range[1]) lay["yaxis2.range"] = [0, u.vol[0] * 1.08]; }
    busy = true;
    Plotly.restyle(gd, {open: [put(p.open, u.open)], high: [put(p.high, u.high)], low: [put(p.low, u.low)], close: [put(p.close, u.close)], text: [put(p.text, u.text)]}, [0])
      .then(function(){ return at.length ? Plotly.restyle(gd, {y: ys}, at) : 0; })
      .then(function(){ return Plotly.restyle(gd, {x: [vx], y: [vy], "marker.color": [vc], hovertext: [vh]}, [1]); })
      .then(function(){ return u.trends ? newTrends(u.trends.filter(function(f){ return f[1] < ZONES.length; })) : 0; })
      .then(function(){ return Object.keys(lay).length ? Plotly.relayout(gd, lay) : 0; }).then(done, done);
    return true;
  };
  var busy = false;
  function done(){ busy = false; }                       // a failed relayout must not stop the y re-fit for good
  // After any zoom or pan: never show empty dates past the first / last candle, nor empty prices past the candles in view
  // (owner, 2026-12-21: zooming out shrinks the candles instead of adding empty range). Zooming IN on either axis is kept.
  gd.on("plotly_relayout", function(ev){
    if (busy) return;
    var keys = Object.keys(ev);
    if (!keys.some(function(k){ return k.indexOf("xaxis") === 0 || k.indexOf("yaxis") === 0 || k === "autosize"; })) return;
    var fl = gd._fullLayout, xr = fl.xaxis.range, upd = {};
    var a = ts(xr[0]), b = ts(xr[1]), f0 = ts(XF[0]), f1 = ts(XF[1]);
    if (ev["xaxis.autorange"]) { a = f0; b = f1; upd["xaxis.range"] = XF.slice(); }   // autoscale: all candles; a window
    //                                                                                   resize (autosize) keeps the zoom
    else if (a < f0 || b > f1) {                                   // past the candles: clamp to them
      var na = Math.max(a, f0), nb = Math.min(b, f1);
      if (nb - na < 864e5 * 3) { na = f0; nb = f1; }               // panned off entirely: all candles
      upd["xaxis.range"] = [na === f0 ? XF[0] : xr[0], nb === f1 ? XF[1] : xr[1]];
      if (na === f0 && nb === f1) upd["xaxis.range"] = XF.slice();
      a = na; b = nb;
    }
    var lo = Infinity, hi = -Infinity;
    for (var i = 0; i < T.length; i++) if (T[i] >= a && T[i] <= b) { if (LO[i] < lo) lo = LO[i]; if (HI[i] > hi) hi = HI[i]; }
    if (!isFinite(lo)) return;
    if (AH !== null && b >= T[T.length - 1]) { lo = Math.min(lo, AH); hi = Math.max(hi, AH); }
    var pad = (hi - lo || hi * 0.02) * 0.05, y0 = lo - pad, y1 = hi + pad;
    var yOnly = keys.some(function(k){ return k.indexOf("yaxis") === 0; }) && !keys.some(function(k){ return k.indexOf("xaxis") === 0; });
    if (yOnly && !ev["yaxis.autorange"]) {                         // a manual y zoom / stretch
      var yr = fl.yaxis.range, want = (yr[1] - yr[0]) || 1, fit = y1 - y0, Lp = fl.yaxis._length, perPx = Lp / want;
      var Ln = Math.max(MIN_PANE, Math.min(LP0, perPx * fit));      // the price pane's height at the asked scale, all candles shown
      if (want > fit || Lp < LP0) {                                 // zooming out (or back in from a shorter chart): the CHART gets
        upd = Object.assign(upd, paneHeight(Ln));                   // shorter / taller, never empty prices (owner, 2026-12-21)
        upd["yaxis.range"] = (perPx * fit > LP0) ? yr.slice() : [y0, y1];
      }
    } else upd["yaxis.range"] = [y0, y1];                          // x moved: fit the candles in view
    if (!Object.keys(upd).length) return;
    busy = true; Plotly.relayout(gd, upd).then(done, done);
  });
})();
"""


def live_update(df: pd.DataFrame, smas: dict, ah: dict | None, key: str, weekly_averages: list[dict] | None = None, trends: list[list] | None = None) -> dict:
    """What the 30-second check sends to a chart already on the page (_JS __lvLive): the newest candle with its hover, the last value of every
    average, its volume bar (None under VOL_MIN) and the AH / Pre line. key: "SPY Daily", the start of the chart's title.
    weekly_averages: app.weekly_averages, for the daily chart. trends: as build_figure's (None: they stay as they are)."""
    day, bar = df.index[-1], df.iloc[-1]
    num = lambda v: float(v) if v == v and v is not None else None
    lines = {n if isinstance(n, str) else f"SMA({n})": num(s.reindex(df.index).iloc[-1]) for n, s in smas.items()}
    if "ST" in df.columns:
        lines.update({name: num(bar["ST"]) if bar["STtrend"] == side else None for side, name in ((1, "Supertrend bull"), (-1, "Supertrend bear"))})
    vx, vy, vc, vh = volume_bars(df.iloc[-1:]) if "VolAvg20" in df else ([], [], [], [])
    return dict(key=key, trends=None if trends is None else trend_traces(df.index, trends), weekly={m["name"]: [m["price"], average_text(m), m["near"]] for m in weekly_averages or []}, t=int(day.value // 10 ** 6), day=f"{day:%Y-%m-%d %H:%M:%S}", text=candle_hover(df.iloc[-2:])[-1], lines=lines,
                vol=[vy[0], vc[0], vh[0]] if vx else None, **{k.lower(): float(bar[k]) for k in ("Open", "High", "Low", "Close")},
                ah=dict(price=ah["price"], text=ah_text(ah), hover=pricefeed.outside_text(ah, ah.get("close") or float(bar["Close"]))) if ah else None)


def live_script(updates: dict) -> str:
    """The script that hands live_update's answers ({"Daily": ..., "Weekly": ...}) to the charts on the page."""
    return ("<script>(function(){ var u = " + json.dumps(updates).replace("<", "\\u003c") + ", f = window.__lvLive || {};"      # (no tag in it: st.html would drop the script)
            " for (var k in u) if (f[k]) f[k](u[k]); })();</script>")


def chart_html(df: pd.DataFrame, title: str, zones: list[dict], sd_zones: list[dict], smas: dict[int, pd.Series],
               weekly: bool, height: int = 820, inline_js: bool = False, txt_zones: list[dict] | None = None,
               ah: dict | None = None, more: list[tuple] | None = None, prev: dict | None = None, trends: list[list] | None = None, weekly_zones: list[dict] | None = None, weekly_averages: list[dict] | None = None) -> str:
    fig = build_figure(df, title, zones, sd_zones, smas, weekly, height, txt_zones, ah, more, prev, trends, weekly_zones, weekly_averages)
    div_id = "chart-" + str(abs(hash((title, len(df), float(df['Close'].iloc[-1])))) % 10 ** 8)
    html = fig.to_html(include_plotlyjs=True if inline_js else "cdn", full_html=False, div_id=div_id,
                       config=dict(scrollZoom=True, displaylogo=False, doubleClick=False,   # the double tap is ours (_JS)
                                   modeBarButtonsToRemove=["lasso2d", "select2d"]))
    rg = fig._levels_ranges
    day = lambda t: pd.Timestamp(t).strftime("%Y-%m-%d %H:%M:%S")
    r = rg["y_full"]
    js = _JS % dict(id=div_id, key=json.dumps(title.split(" – ")[0]), times=json.dumps([int(t.value // 10 ** 6) for t in df.index]),
                    lows=json.dumps([float(v) for v in df["Low"]]), highs=json.dumps([float(v) for v in df["High"]]),
                    y0=json.dumps([float(r[0]), float(r[1])]),
                    steps=json.dumps([[day(t) for t in r] for r in rg["steps"]]), names=json.dumps(rg["names"]), head=json.dumps("Weekly" if weekly else "Daily"),
                    ah=json.dumps(ah["price"] if ah else None), lines=json.dumps(rg["lines"]), trends=json.dumps(rg["trends"]), drawn=json.dumps(rg["drawn"], cls=PlotlyJSONEncoder).replace("<", "\\u003c"))   # a tag in it (the AH label's <b>) and st.html drops the whole script: no chart
    return f"<!doctype html><html><head><style>{BLINK_CSS}</style></head><body style='margin:0'>{html}<script>{js}</script></body></html>"


def chart_div(df: pd.DataFrame, title: str, zones: list[dict], sd_zones: list[dict], smas: dict[int, pd.Series],
              weekly: bool, height: int = 820, txt_zones: list[dict] | None = None, lib_url: str | None = None,
              ah: dict | None = None, more: list[tuple] | None = None, prev: dict | None = None, trends: list[list] | None = None, weekly_zones: list[dict] | None = None, weekly_averages: list[dict] | None = None) -> str:
    """The chart as a piece of the page itself, no frame (owner, 2026-12-21: no scroll bar inside the chart, the page
    redraws): for st.html(..., unsafe_allow_javascript=True). plotly.js loads once from its CDN (lib_url: another copy,
    for tests); every chart on the page waits for it."""
    import re
    from plotly.offline import get_plotlyjs_version
    page = chart_html(df, title, zones, sd_zones, smas, weekly, height, inline_js=False, txt_zones=txt_zones, ah=ah, more=more, prev=prev, trends=trends, weekly_zones=weekly_zones, weekly_averages=weekly_averages)
    body = page.split("<body style='margin:0'>", 1)[1].rsplit("</body>", 1)[0]
    scripts = [m.group(2) for m in re.finditer(r"<script([^>]*)>(.*?)</script>", body, re.S) if "src=" not in m.group(1)]
    markup = re.sub(r"<script[^>]*>.*?</script>", "", body, flags=re.S)
    run = "\n".join(scripts)
    cdn = lib_url or f"https://cdn.plot.ly/plotly-{get_plotlyjs_version()}.min.js"
    loader = ("(function(){ function run(){ " + run + " }\n"
              "  if (window.Plotly) { run(); return; }\n"
              "  var q = window.__lvPlotlyWait = window.__lvPlotlyWait || []; q.push(run);\n"
              "  if (document.getElementById('lv-plotly-js')) return;\n"
              "  var s = document.createElement('script'); s.id = 'lv-plotly-js'; s.src = " + json.dumps(cdn) + ";\n"
              "  s.onload = function(){ (window.__lvPlotlyWait || []).splice(0).forEach(function(f){ f(); }); };\n"
              "  document.head.appendChild(s); })();")
    return (f"<style>{BLINK_CSS}</style><div style='position:relative'>{markup}</div>"
            f"<script>{loader}</script>")
