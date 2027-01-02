"""Streamlit page: enter a ticker, get interactive daily (2 years) and weekly (3 years) candlestick charts with the swing
support / resistance zones (spy_qqq_levels.py, unchanged) and supply / demand zones (zone_tools.py) drawn over them."""
import importlib
import warnings
from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st
import streamlit.components.v1 as components

import charts
import intraday
import pricefeed
import quotes
import spy_qqq_levels as lv
import zone_tools as wb

# Streamlit Cloud keeps its Python process across a redeploy, so a module imported before an update stays old:
# reload the helper modules on every run.
for _m in (wb, lv, charts, pricefeed, quotes, intraday):            # zone_tools and pricefeed before the modules that use them
    importlib.reload(_m)

st.set_page_config(page_title="Supply / Demand Levels", layout="wide")
ABOUT = """
<h4>How to read these charts</h4>
<h5>Zones</h5>
<p><b>Daily:</b> support / resistance and textbook zones come from 12 months of candles, in the 6-month view too; supply / demand zones come from the period shown. <b>Weekly:</b> every zone comes from the period shown.
Double-click for the next period. stdist has the same: supply / demand from 6 months and 1 year, the others from 12 months and 2 years. Only when the price has no support / resistance or no supply / demand zone on one side, and the
older candles have one, there is a longer period too, 18 months or 3 years, with the older zones added on that side.</p>
<p><b>Support / resistance</b> (green / red bands): swing levels where price turned before.</p>
<p><b>Supply / demand</b> (red box above the last close, black box below it): 3 or more candle wick tips and body edges
that line up within the <i>Connect</i> distance (x ATR). Close zones join into one box no taller than the <i>Box cap</i>.
Labels count tips, bases, rejections, supports and visits.</p>
<p><b>Textbook</b> (dotted blue / orange): a base of 1 to 6 small candles left by a strong move of 1.5 ATR or more
(RBR, DBR, RBD, DBD).</p>
<p>A <b>dashed</b> zone is one price broke through today (this week on the weekly chart); one price is still inside stays solid; a
<b>blinking</b> one is a breakout. Labels are short: point at one for its full description.</p>
<h5>Intraday: 5, 15 and 30 minutes, 4 hours</h5>
<p>The <i>Intraday</i> list adds a chart over the daily one, in regular hours and Central time. A double click
shows more: 5 minutes 2, 5, 10 days; 15 minutes 5, 10, 20 days; 30 minutes 10, 20 days; 4 hours (two candles a day) 1, 3, 6 months. EMA 9, EMA 21, SMA 50, SMA 200, Supertrend(10, 4) and VWAP (from each day's open, not on 4 hours), all of the chosen candles, with the daily chart's nearest levels: two supply, two demand, one textbook supply, one textbook demand, one support, one resistance, when the prices on screen reach them. The daily chart's levels stand
right of the candles: a short line or box at the level, light dots back over the newest candles, and its name, <b>D.</b> for daily. Filled tags are <b>D.ST</b>, the daily
Supertrend (green while the price is above it, red below), and the nearest daily average above and below the price; one off the screen has its tag at
that edge with an arrow. Nothing weekly is on it.</p>
<p><b>ORB H</b> and <b>ORB L</b> (dark cyan): the opening range, high and low of the newest day's first candle of the chosen size, once it is finished. <b>PDH</b>, <b>PDL</b>,
<b>PDC</b> (brown, dashed; on the daily chart too): the high, low and close of the last session before today, from the daily candles; ahead of the open and on days without a session too.</p>
<h5>Weekly levels on the daily chart</h5>
<p>Light dots at the right end with a bold <b>W.</b> name: the weekly averages. Light dotted boxes with such a name: the weekly chart's
nearest zone above and nearest below. Both only within 2 daily ATR of the price.</p>
<h5>Trend lines (intraday, daily and weekly)</h5>
<p>Dashed blue: a rising line under the price through swing lows. Dashed pink: a falling line over it through swing highs. The line joins the tips and bases (body ends) of
swing candles within 0.030 ATR (its own setting, not the <i>Connect</i> box), from any swing on. Three points or more go before two (and are thicker). Of these, one that reaches one of the two newest swings goes first, even with three points against an older one's four; then four before three. A swing is the lowest low or highest high
of 2 candles on both sides, among the candles of the period shown (a double click to a longer one finds the lines and the daily and weekly zones again); newer ones, the newest candle too, count as a point when they fit a line through two others, but never make one. Of several, one that no wick went through, then the nearest to the price, shows; one a candle has closed through blinks and stays for 5 more candles (weekly: one more week). The <i>Trends</i> box switches them all off.</p>
<h5>Volume</h5>
<p>Bars under the price (the intraday chart's too) show candles at 1.0x their 20-bar average volume or more, as tall as that multiple. Green for
up days, red for down days; a reversal wick flips the colour, Dojis get no bar. Hover a candle for its relative volume.</p>
<h5>Moving around</h5>
<p>Drag to move, scroll to zoom, drag an axis to stretch it. Double-click (or double-tap) steps through the last
6 and 12 months on the daily chart (18 when needed) and 1 and 2 years on the weekly one (3 when needed). The charts open with 6 months and 1 year; after a drag or zoom it first goes back to that. A dotted black line shows the last price outside the session: AH after the close, Pre (premarket) from 3 AM Central to the open. Type a ticker anywhere on the page and press Enter to
chart it. <i>Show charts</i> gets a new quote and draws everything again. <i>Auto refresh</i> gets one every 30 seconds and redraws only the newest candle of the intraday, daily and weekly charts, its averages, the trend lines (one the price crosses begins to blink) and the AH / Pre line; zones stay as they are until Show charts. Zooming out on the price axis makes the chart shorter;
<i>Height %</i> resizes a chart. The dashed lines follow the mouse, with its price at the right end.</p>
"""                                              # the title's hover help, in sections (owner, 2026-12-21)
st.markdown("<style>.lvtitle {position: relative; display: inline-block; font-size: 1.375rem; font-weight: 700; margin: 0 0 4px; cursor: help} "
            ".lvtitle .lvtip {display: none; position: absolute; left: 0; top: 100%%; z-index: 1000; width: min(760px, 90vw); "
            "background: #FFF9C4; border: 1px solid #B8A200; border-radius: 4px; padding: 8px 10px; font-size: 13px; font-weight: 400; "
            "line-height: 1.45; color: #222} .lvtitle:hover .lvtip {display: block} "
            ".lvtip h4 {font-size: 15px; margin: 0 0 6px; padding: 0} .lvtip h5 {font-size: 13.5px; margin: 10px 0 3px; padding: 0} "
            ".lvtip p {margin: 0 0 6px; font-size: 13px} "
            ".lvsub {font-size: 1.375rem; font-weight: 700; margin: 0; white-space: nowrap} "
            ".block-container, [data-testid='stMainBlockContainer'] {padding-top: 0.75rem; padding-left: 1rem} "   # no empty space above the title (owner, 2026-12-20)
            "header[data-testid='stHeader'], header[data-testid='stHeader'] div {background: transparent; pointer-events: none !important} "
            "header[data-testid='stHeader'] button, header[data-testid='stHeader'] a, header[data-testid='stHeader'] button * {pointer-events: auto !important} "   # the menu still works
            "[class*='st-key-toprow'] [data-testid='stColumn'], [class*='st-key-head_'] [data-testid='stColumn'] {flex: 0 0 auto !important; width: auto !important; min-width: 0} "
            "[class*='st-key-toprow'] [data-testid='stHorizontalBlock'], [class*='st-key-head_'] [data-testid='stHorizontalBlock'] {flex-wrap: wrap; gap: 0.6rem 1.2rem} [class*='st-key-toprow'] [data-testid='stHorizontalBlock'] {column-gap: 0.25rem} [class*='st-key-toprow'] {width: calc(100%% + 4rem) !important; max-width: none !important; margin-right: -4rem} "
            "[class*='st-key-toprow'] [data-testid='stColumn']:nth-child(11) {width: 0 !important; overflow: hidden} "   # the script's column (KEYS_JS): no room, so that Last fetch stays on the line
            ".lvtime {font-size: 0.875rem; white-space: nowrap; line-height: 30px} "
            "[class*='st-key-toprow'] div[data-testid='stSelectbox'] {width: 108px} [class*='st-key-toprow'] div[data-testid='stSelectbox'] div[role='group'] {height: 30px; min-height: 30px} "
            "[class*='st-key-toprow'] div[data-testid='stSelectbox'] input {font-size: 0.875rem; padding: 0 0 0 8px; cursor: pointer} [class*='st-key-toprow'] div[data-testid='stSelectbox'] button {padding: 0 4px; min-width: 0} "
            "[class*='st-key-toprow'] div[data-testid='stTextInput'] {width: 80px} [class*='st-key-toprow'] label p {white-space: nowrap} "   # content-sized, never cut off
            "div[data-testid='stTextInputRootElement'] {height: 30px; min-height: 30px} "
            "div[data-testid='stTextInput'] input {height: 30px; padding: 2px 8px} "
            "div[data-testid='stButton'] button {min-height: 30px; height: 30px; padding: 0 10px} "   # ticker box and Show the same small height (owner, 2026-12-20)
            "div[data-testid='stNumberInput'] > div:last-child {width: 120px; flex: 0 0 120px} "   # narrow number boxes, both labels show (owner, 2026-12-20)
            "div[data-testid='stNumberInput'] {display: flex; flex-direction: row; align-items: center; gap: 6px} "
            "div[data-testid='stNumberInput'] > label, div[data-testid='stNumberInput'] [data-testid='stWidgetLabel'] {margin: 0 0 0 8px; min-width: fit-content; white-space: nowrap}</style>"
            "<div class='lvtitle'>Supply / demand levels<div class='lvtip'>%s</div></div>" % ABOUT,
            unsafe_allow_html=True)            # title at half size; the long description shows when pointing at it (owner, 2026-12-20)


@st.cache_data(ttl=900, show_spinner=False)
def history(ticker: str) -> dict:
    """Yahoo's dividend-adjusted bars per timeframe, every session checked (quotes.whole), kept 15 minutes."""
    warnings.filterwarnings("ignore")
    at, out = datetime.now(quotes.NY), {tf: lv.fetch_data(ticker, cfg["fetch_period"], cfg["interval"], keep_blank_close=True)
                                        for tf, cfg in lv.TIMEFRAMES.items()}
    for df in out.values():
        df.attrs["at"] = at
    return out


@st.cache_data(ttl=20, show_spinner=False)
def load(ticker: str) -> dict:
    """The history with today's candle from the real-time quote, asked again on every Show (owner, 2026-12-23). The daily bars' attrs: "ah" the
    AH / Pre line, "at" when the newest price was fetched (Yahoo's kept history, when no other source had today's)."""
    raw, now = history(ticker), datetime.now(quotes.NY)
    tfs = {cfg["interval"]: tf for tf, cfg in lv.TIMEFRAMES.items()}
    d, w = tfs.get("1d"), tfs.get("1wk")
    if d:                                          # today's candle the stdist way: Tradier, Yahoo, Finnhub (owner, 2026-12-21)
        found = raw[d].attrs
        raw[d] = quotes.today_candle(ticker, raw[d])
        fresh = raw[d].attrs.get("live")
        if w:
            raw[w] = pricefeed.week_from_days(raw[w], raw[d], ticker)
        line = quotes.after_hours(ticker)
        if line:                                   # its change is from the last official close, on the weekly chart too
            line["close"] = float(raw[d]["Close"].iloc[-1])
        raw[d].attrs = {**found, "ah": line, "at": now if fresh or line else found.get("at", now)}       # the AH / Pre line (owner, 2026-12-23, 12-31)
    return raw


def bars_shown(raw, cfg: dict):
    """The chart's bars with their SMAs and the 20-bar average volume, all from the full history."""
    shown = lv.prepare(raw, cfg)
    return shown.assign(VolAvg20=raw["Volume"].rolling(charts.VOL_AVG_BARS).mean().reindex(shown.index))   # candle hover: relative volume (owner, 2026-12-20)


def compute(raw, cfg: dict, connect_atr: float = wb.SD_CONNECT_ATR, box_atr: float = wb.SD_BOX_ATR, show: tuple = (True, True, True)):
    """(the chart's candles, [(support / resistance, supply / demand, textbook zones) of each period a double click shows], averages).
    A period's zones come from its own candles (owner, 2026-12-27), daily 6 and 12 months, weekly 1 and 2 years, except the daily
    support / resistance and textbook zones: from 12 months in the 6-month view too, as stdist (owner, 2026-12-27, 1:00 PM). The last, 18 months or
    3 years, is there only when the period before has no zone above the price, or none below it, and the older candles have
    one: that period's zones plus the older ones on that side (wb.fill_side, as stdist), each kind by itself; a textbook
    zone alone does not call for it (unless only those are drawn). show: which kinds are drawn."""
    shown = bars_shown(raw, cfg)
    close, before = float(shown["Close"].iloc[-1]), float(shown["Close"].iloc[-2])
    weekly = cfg["interval"] == "1wk"
    finds = (lambda seen: [dict(z, x0=seen.index[0], label=f"{z['type']} {z['low']:.2f}–{z['high']:.2f} ({z['touches']}x)")
                           for z in lv.build_zones(seen, cfg["pivot_window"], cfg["max_zones"])],
             lambda seen: wb.supply_demand_zones(raw, cfg["pivot_window"], len(seen), connect_atr=connect_atr, box_atr=box_atr),
             lambda seen: wb.txtbook_zones(raw, len(seen), keep_broken=True))      # (broken today kept, to blink) the books' base + departure zones (owner, 2026-12-18)
    starts = [start for start, _ in charts.zoom_steps(shown.index, [shown.index[0], shown.index[-1]], weekly)]
    since = lambda start: shown[shown.index > start] if start > shown.index[0] else shown      # a step starts the day before its first candle: that day's own candle is not in it
    found = [[find(since(start)) if on else [] for find, on in zip(finds, show)] for start in starts[:2]]
    if not weekly:                                                 # support / resistance and textbook: the 12 months' in both views
        found = [[found[-1][0], sd, found[-1][2]] for _, sd, _ in found]
    if len(starts) > 2:
        last = [wb.fill_side(zs, lambda: find(shown), close) if on else [] for zs, find, on in zip(found[1], finds, show)]
        if any(z.get("older") for zs in (last[:2] if any(show[:2]) else last) for z in zs):      # textbook zones often lack a side: alone they do not call for it
            found.append(last)
        else:                                                      # not needed: the chart ends with the period before
            shown = since(starts[1])
    periods = [(sr, wb.classify(sd, close, before, "this week" if weekly else "today", closes=shown["Close"]), txt)      # price inside keeps its side
               for sr, sd, txt in found]
    for zs in periods[-1]:
        for z in zs:
            if z.get("older"):
                z["label"] += f" - from before the last {'2 years' if weekly else '12 months'}"
    shown, smas = averages(raw, shown, cfg)
    return shown, periods, smas


def period_trends(shown, weekly: bool) -> list[list[dict]]:
    """The trend lines of each period a double click shows, from that period's candles (owner, 2027-01-01)."""
    starts = [start for start, _ in charts.zoom_steps(shown.index, [shown.index[0], shown.index[-1]], weekly)]
    return [intraday.trend_lines(shown, 1 if weekly else intraday.TREND_KEEP, first=int((shown.index <= start).sum()) if start > shown.index[0] else 0) for start in starts]


def averages(raw, shown, cfg: dict):
    """(the chart's bars with the Supertrend added, {name or length: average})."""
    st_ = charts.supertrend(raw).reindex(shown.index)                      # on the full history (owner, 2026-12-21)
    shown = shown.assign(ST=st_["supertrend"], STtrend=st_["trend"])
    smas = {"EMA(9)": raw["Close"].ewm(span=9, adjust=False).mean().reindex(shown.index)}   # EMA 9 too, daily and weekly (owner, 2026-12-21)
    smas.update({n: shown[f"SMA{n}"] for n in cfg["smas"]})
    return shown, smas


AUTO_SECONDS = 30


# --- the 5-minute chart (owner, 2026-12-31): intraday.py has all of it, these lines only put it on this page
def tradier_name(ticker: str) -> str | None:
    return quotes.INDEX_AT_TRADIER.get(ticker) or pricefeed.tradier_symbol(ticker)


@st.cache_data(ttl=43200, max_entries=200, show_spinner=False)
def five_history(ticker: str, day) -> tuple:
    """The finished days (intraday.FINE_DAYS) before day (New York's date), kept for the day: they do not change, and a new answer from Yahoo with other holes would redraw the page. Show charts asks again. With what SMA 200 needs."""
    return intraday.history(ticker, tradier_name(ticker), quotes._secret("TRADIER_TOKEN"))


@st.cache_data(ttl=20, show_spinner=False)
def five_today(ticker: str):
    return intraday.today(ticker, tradier_name(ticker), quotes._secret("TRADIER_TOKEN"))


@st.cache_data(ttl=43200, max_entries=200, show_spinner=False)
def five_longer(ticker: str, day) -> tuple:
    """The same and Yahoo's hourly candles before them (intraday.LONG_DAYS), for the 4-hour chart. With what SMA 200 needs."""
    past, notes = five_history(ticker, day)
    past, more = intraday.longer(ticker, past, intraday.us_hours(ticker, tradier_name(ticker)))
    return past, notes + more


def five_minutes(ticker: str, daily, minutes: int) -> tuple:
    """(the candles of so many minutes, notes); daily: the daily bars, for the official closes and their dividend-adjusted scale (the zones')."""
    past, notes = (five_longer if minutes >= 240 else five_history)(ticker, datetime.now(quotes.NY).date())
    return intraday.frame(ticker, past, five_today(ticker), daily, minutes, intraday.us_hours(ticker, tradier_name(ticker))), notes


def five_drawn(five) -> tuple:
    """Which days a drawn chart holds: a refresh in place needs the same ones."""
    return five.attrs["minutes"], five.index[0], five.attrs["base"]


FIVE_ZONES = {"Supply": 2, "Demand": 2, "Txt supply": 1, "Txt demand": 1, "Resistance": 1, "Support": 1}      # daily levels on the intraday chart (owner, 2026-12-31)
FIVE_NAMES = {"Res": "Resist", "Sup": "Support"}                     # after D. or W., of the daily or the weekly chart (owner)


def zone_kind(z: dict) -> str:
    return f"Txt {z['kind']}" if "pattern" in z else z.get("side") or z["type"]


def zone_gone(z: dict) -> bool:
    return bool(z.get("broken") or z.get("breakout"))                # broken today, on the weekly chart this week


def as_band(z: dict, weekly: bool = False) -> dict:
    """One zone in the look it has on its own chart: a daily one for intraday.chart_div, a weekly one for the daily chart (charts._draw_zones; a
    textbook one without its pattern, which the hover has: the name takes room from the candles)."""
    first, *rest = (x for x in charts.short_label(z).split(" ") if not weekly or x != z.get("pattern"))
    band = dict(low=z["low"], high=z["high"], label=("W." if weekly else "D.") + " ".join([FIVE_NAMES.get(first, first), *rest]),
                full=f"{'Weekly' if weekly else 'Daily'}: {z['label']}")
    if "type" in z:
        return {**band, "color": charts.GREEN if z["type"] == "Support" else charts.RED, "fill": True}
    return {**band, "color": z["color"], "blink": bool(z.get("breakout")), "dash": "dash" if zone_gone(z) else "dot" if "pattern" in z else "solid",
            "width": (2 if zone_gone(z) else 1.6 if "pattern" in z else 1.4)}


def as_bands(zones: list, sd_zones: list, txt: list, price: float) -> list[dict]:
    """The daily chart's zones for intraday.chart_div, in the same looks: of each kind the nearest to the price, as many as FIVE_ZONES says,
    ones broken today last. One outside the prices on screen does not show (the chart's scale follows its candles)."""
    away = lambda z: (zone_gone(z), max(z["low"] - price, price - z["high"], 0.0))      # a broken one only where standing ones do not fill the places
    return [as_band(z) for name, most in FIVE_ZONES.items()
            for z in sorted((z for z in zones + sd_zones + txt if zone_kind(z) == name), key=away)[:most]]


WEEKLY_NEAR_ATR = 2.0                          # the weekly zones and averages this near to the price, in daily ATRs, are on the daily chart (owner, 2027-01-01)


def weekly_bands(periods: list, price: float, reach: float) -> list[dict]:
    """For the daily chart, every day (owner, 2027-01-01): of the weekly chart's standing zones, of any kind, the nearest above the price and
    the nearest below, from the 1 year it opens with, from its longer periods when that has none on a side; none farther
    from the price than reach. One the price is in counts to
    the side it is for: supply and resistance above, demand and support below."""
    def side(z):
        if z["low"] <= price <= z["high"]:
            return "above" if zone_kind(z) in ("Supply", "Txt supply", "Resistance") else "below"
        return "above" if z["low"] > price else "below"
    away = lambda z: max(z["low"] - price, price - z["high"], 0.0)
    out = []
    for where in ("above", "below"):
        for kinds in periods:
            near = [z for zones in kinds for z in zones if not zone_gone(z) and side(z) == where and away(z) <= reach]
            if near:
                z = min(near, key=away)
                out.append(dict(as_band(z, weekly=True), x0=z["x0"]))
                break
    return out


def near_averages(shown, smas: dict) -> list[dict]:
    """Of the daily chart's averages, as they are now, the nearest one above the price and the nearest one below, for lines on the intraday chart."""
    price = float(shown["Close"].iloc[-1])
    ends = [(float(line.iloc[-1]), name) for name, line in smas.items() if line.iloc[-1] == line.iloc[-1]]
    near = (min((e for e in ends if e[0] > price), key=lambda e: e[0], default=None), max((e for e in ends if e[0] <= price), key=lambda e: e[0], default=None))
    return [dict(name=f"D.{n if isinstance(n, str) else f'SMA({n})'}", price=round(at, 4), color=charts.SMA_COLORS[n]) for at, n in filter(None, near)]


def weekly_averages(data: dict) -> list[dict]:
    """The weekly chart's averages as they are now, for the daily chart; near: within WEEKLY_NEAR_ATR of the price, only those are seen."""
    cfg = lv.TIMEFRAMES["Weekly"]
    _, smas = averages(data["Weekly"], bars_shown(data["Weekly"], cfg), cfg)
    price, reach = float(data["Daily"]["Close"].iloc[-1]), WEEKLY_NEAR_ATR * lv.atr(data["Daily"])
    return [dict(name=f"W.{n if isinstance(n, str) else f'SMA({n})'}", price=round(float(line.iloc[-1]), 4), color=charts.SMA_COLORS[n], near=bool(abs(float(line.iloc[-1]) - price) <= reach))
            for n, line in smas.items() if line.iloc[-1] == line.iloc[-1]]


def daily_marks(shown, smas: dict) -> list[dict]:
    """Lines on the intraday chart at the daily chart's levels as they are now (owner, 2026-12-31): its Supertrend and its nearest averages."""
    now = float(shown["ST"].iloc[-1])
    return ([dict(name="D.ST", price=round(now, 4))] if now == now else []) + near_averages(shown, smas)


def on_chart(data: dict) -> dict:
    """What the 30-second check compares: the newest candle's date of each chart, the day whose levels are marked as the previous one's, and
    which line is drawn (AH, Pre or none)."""
    line = data["Daily"].attrs.get("ah")
    prev = intraday.previous_day(data["Daily"])
    return {"prev": prev and prev["day"], "days": [df.index[-1] for df in data.values()], "line": line["kind"] if line else None}


def live(ticker: str):
    """The time of the last fetch, and with Auto refresh every 30 seconds a new quote (owner, 2026-12-31): only the newest candle, its averages,
    the trend lines and the AH / Pre line are redrawn, in the page (charts._JS); a new day's candle, or the line coming or going, redraws the page."""
    seen, script, failed = st.session_state, "", ""
    if not seen.pop("lv_page_run", False) and quotes.prices_move():      # (the page itself has just drawn the charts)
        try:
            data = load(ticker)
            daily, now = data["Daily"].attrs, on_chart(data)
            was = seen["lv_on_chart"]
            if daily["at"] > seen["lv_at"] and now["days"] >= was["days"]:      # not an older kept price after a failed request
                if now["days"] != was["days"] or now["prev"] != was["prev"] or (now["line"] and now["line"] != was["line"]) or (was["line"] and not now["line"] and quotes.in_session()):
                    st.rerun()
                seen["lv_at"] = daily["at"]
                updates = {}
                marks = []
                for tf, cfg in lv.TIMEFRAMES.items():
                    shown, smas = averages(data[tf], bars_shown(data[tf], cfg), cfg)
                    if tf == "Daily":
                        marks += daily_marks(shown, smas)
                    updates[tf] = charts.live_update(shown, smas, daily["ah"], f"{ticker} {tf}", weekly_averages(data) if tf == "Daily" else None,
                                                     period_trends(shown, tf == "Weekly") if seen.get("lv_trend", True) else None)
                if seen.get("lv_five") and (intraday.moving() or not intraday.us_hours(ticker, tradier_name(ticker))):
                    try:
                        five = five_minutes(ticker, data["Daily"], seen["lv_five"][0])[0]
                        if not seen.get("lv_trend", True):
                            five.attrs["trends"] = []
                        if five.attrs["base"] < len(five):   # today has candles
                            if seen["lv_five"] != five_drawn(five):
                                st.rerun()                   # drawn without them: the days shown have moved on
                            updates[intraday.HEAD] = intraday.live_update(five, ticker, marks)
                    except Exception:                        # the other charts still get theirs
                        failed = " (intraday failed)"
                script = charts.live_script(updates)
        except Exception:                                    # the next check may work
            failed = " (the last check failed)"
    at = seen["lv_at"].astimezone(ZoneInfo("America/Chicago"))
    st.html(f"<div class='lvtime'>Last fetch {f'{at:%I:%M:%S %p}'.lstrip('0')}{failed}</div>{script}", unsafe_allow_javascript=True)


KEYS_JS = """<script>(function () {   // type a ticker anywhere on the page, Enter draws it (owner, 2026-12-21)
  // each run takes the place of the one before: a page left open over an update of the app gets the new rules (owner, 2026-12-31)
  var first = !window.__lvKeys, turn = new AbortController();
  if (window.__lvKeys && window.__lvKeys.abort) window.__lvKeys.abort();
  window.__lvKeys = turn;
  document.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
    var t = e.target, tag = ((t && t.tagName) || "").toLowerCase();
    if (e.key === "Enter" && t && t.getAttribute && t.getAttribute("aria-label") === "Ticker") {
      setTimeout(function () { t.blur(); }, 50);    // drawn: the next ticker typed anywhere replaces this one
      return;
    }
    var typing = tag === "textarea" || tag === "select" || (t && t.isContentEditable) ||
                 (tag === "input" && !/^(checkbox|radio|button|submit|range)$/i.test(t.type || "") && t.getAttribute("aria-label") !== "Intraday chart");   // (its list is clicked)
    if (typing) return;              // a box being typed in; after a checkbox click the keys still go to the ticker
    if (!/^[A-Za-z0-9.^-]$/.test(e.key)) return;
    var box = document.querySelector("input[aria-label='Ticker']");
    if (!box) return;
    box.focus(); box.select();       // the key lands in the box and replaces the old ticker
    e.stopPropagation();             // not Streamlit's own one-key shortcuts (R reruns)
  }, {capture: true, signal: turn.signal});
  // Streamlit Cloud shows the app inside a frame, and a click on a chart does not move the keyboard there (Plotly keeps
  // the mouse-down to itself): any press on the page takes the keyboard into the app, and so does opening it.
  document.addEventListener("pointerdown", function (e) {
    if (!document.hasFocus()) window.focus();
    var a = document.activeElement, t = e.target;
    if (a && a.getAttribute && a.getAttribute("aria-label") === "Ticker" && t !== a) a.blur();   // a click elsewhere
  }, {capture: true, signal: turn.signal});
  if (first) try { window.focus(); } catch (err) {}
})();</script>"""


row = st.container(key="toprow").columns(12, vertical_alignment="center")   # one line, each part as wide as it needs (owner, 2026-12-20)
ticker = quotes.yahoo_ticker(row[0].text_input("Ticker", value="SPY", max_chars=10, label_visibility="collapsed", placeholder="Ticker"))
pressed = row[1].button("Show charts")           # Enter in the box shows them too
show_sr = row[2].checkbox("Support / resistance", value=True)   # which zone methods to draw, all on by default (owner, 2026-12-18)
show_sd = row[3].checkbox("Supply / demand", value=True)
show_txt = row[4].checkbox("Textbook", value=True)
show_trend = row[5].checkbox("Trends", value=True, key="lv_trend")      # trend lines, on every chart (owner, 2027-01-01); a short name: the row stays one line
connect_atr = row[7].number_input("Connect", min_value=0.001, max_value=3.0, value=float(wb.SD_CONNECT_ATR), step=0.01, format="%.3f",
                                  help="Supply / demand: candle tips and bases this close to each other (x ATR) connect into a zone. Weekly charts use 2.5x. "
                                       "Trend lines have their own distance.")
box_atr = row[8].number_input("Box cap", min_value=0.05, max_value=3.0, value=float(wb.SD_BOX_ATR), step=0.05, format="%.2f",
                              help="Supply / demand: lines (thin zones) within 0.1 ATR of each other, and boxes within 0.05 ATR, join "
                                   "into one box no taller than this (x ATR).")      # this session only (owner, 2026-12-18)
if st.session_state.get("lv_ticker") != ticker:
    st.session_state.update(lv_ticker=ticker, lv_kind=15)
five_kind = row[6].selectbox("Intraday chart", [0, *intraday.KINDS], label_visibility="collapsed", key="lv_kind",    # 15 minutes at start-up and for a new ticker (owner, 2027-01-01)
                             format_func=lambda m: intraday.KINDS[m]["head"] if m else "Intraday off")     # the chart over the daily one (owner, 2026-12-31: a dropdown)
auto = row[9].checkbox("Auto refresh", value=False, help="Every 30 seconds, 3 AM to 7 PM Central on trading days: a new quote for the newest "
                       "candle, its averages and the AH / Pre line. Your zoom stays. Zones change only with Show charts. Last fetch: Central time.")   # owner, 2026-12-31
try:
    row[10].html(KEYS_JS, unsafe_allow_javascript=True)   # in the input row's spare column: no extra space
except TypeError:                                       # an older Streamlit: the box still works as before
    pass

st.markdown("<div style='color: #000; font-size: 0.85rem; margin: -0.7rem 0 -0.5rem'><b>Note:</b> a blinking box or line is a zone breakout: a supply zone broken up or a demand zone "
            "broken down, today on the daily chart, this week on the weekly chart.</div>",
            unsafe_allow_html=True)                    # owner, 2026-12-19; under the input row (owner, 2026-12-20)

if not ticker.replace("-", "").replace(".", "").replace("^", "").isalnum():
    st.error("Enter a valid ticker symbol, for example SPY or AAPL.")
    st.stop()
if pressed:                                            # always a new quote and the whole chart (owner, 2026-12-31)
    st.session_state["lv_presses"] = st.session_state.get("lv_presses", 0) + 1
    load.clear(ticker)
    five_today.clear(ticker)
    for kept in (five_history, five_longer):            # after a failed download too
        kept.clear(ticker, datetime.now(quotes.NY).date())
    if not (pricefeed.tradier_symbol(ticker) or ticker in quotes.INDEX_AT_TRADIER):      # today's price is in Yahoo's bars
        history.clear(ticker)
try:
    with st.spinner(f"Loading {ticker}…"):
        data = load(ticker)
except Exception as exc:
    st.error(f"Could not load {ticker}: {exc}")
    st.stop()
for df in data.values():                               # a day of prices nobody has: large; a day filled in: small (owner, 2026-12-23)
    if df.attrs.get("problems"):
        st.error("### Missing price data\n" + "\n".join(f"- {x}" for x in df.attrs["problems"]))
    if df.attrs.get("notes"):
        st.caption(" · ".join(df.attrs["notes"]))

st.session_state.update(lv_page_run=True, lv_at=data["Daily"].attrs["at"], lv_on_chart=on_chart(data), lv_five=None)
with row[11]:
    st.fragment(live, run_every=AUTO_SECONDS if auto else None)(ticker)

ah = next((df.attrs["ah"] for df in data.values() if df.attrs.get("ah")), None)   # the last after-hours or premarket trade: a line on both charts, nothing else uses it
five_box = st.container() if five_kind else None       # over the daily chart, whose zones it shows
made = {}                                      # the weekly chart's parts, when the intraday one needs them first
for tf, cfg in lv.TIMEFRAMES.items():
    head, hbox, _ = st.container(key=f"head_{tf}").columns(3, vertical_alignment="center")   # heading and Height % on one line (owner, 2026-12-21)
    head.markdown(f"<div class='lvsub lvsub-{tf}'>{tf} ({'6 months' if tf == 'Daily' else '1 year'})</div>", unsafe_allow_html=True)   # the title's size (owner, 2026-12-20); the chart writes the period it shows into it (charts.period_names)
    pct = hbox.number_input("Height %", min_value=50, max_value=300, value=100, step=10, key=f"h_{tf}_{ticker}",   # per ticker: a new ticker starts at 100 (owner, 2026-12-21)
                            help="This chart's height as a % of its normal height; the page redraws at the new size (owner, 2026-12-21).")
    try:
        shown, periods, smas = made.get(tf) or compute(data[tf], cfg, connect_atr, box_atr, (show_sr, show_sd, show_txt))
    except Exception as exc:                   # a new listing with too little history, say
        st.warning(f"Could not build the {tf.lower()} chart for {ticker}: {type(exc).__name__}: {exc}")
        continue
    week = []                                  # the weekly chart's nearest zone above and below, on the daily chart (owner, 2027-01-01)
    if tf == "Daily":
        try:
            made["Weekly"] = compute(data["Weekly"], lv.TIMEFRAMES["Weekly"], connect_atr, box_atr, (show_sr, show_sd, show_txt))
            week = weekly_bands(made["Weekly"][1], float(shown["Close"].iloc[-1]), WEEKLY_NEAR_ATR * lv.atr(data[tf]))
        except Exception:                      # too little history for a weekly chart: it says so itself below
            pass
    if tf == "Daily" and five_kind:
        with five_box:
            head, hbox, _ = st.container(key="head_five").columns(3, vertical_alignment="center")
            head.markdown("<div class='lvsub lvsub-five'>{title} ({names[0]})</div>".format(**intraday.KINDS[five_kind]), unsafe_allow_html=True)
            tall = hbox.number_input("Height %", min_value=50, max_value=300, value=100, step=10, key=f"h_five_{ticker}")
            try:
                with st.spinner(f"Loading {ticker}'s {intraday.KINDS[five_kind]['head']} candles…"):
                    five, notes = five_minutes(ticker, data[tf], five_kind)
                if notes:
                    st.caption(" · ".join(notes))
                if not show_trend:
                    five.attrs["trends"] = []
                price = float(five["Close"].iloc[-1])
                bands, marks = as_bands(*periods[0], price), daily_marks(shown, smas)
                st.html(intraday.chart_div(five, ticker, bands, int(560 * tall / 100), ".lvsub-five", marks=marks)
                        + f"<!-- {st.session_state.get('lv_presses', 0)} -->", unsafe_allow_javascript=True)
                st.session_state["lv_five"] = five_drawn(five)
            except Exception as exc:
                st.warning(f"Could not draw the {intraday.KINDS[five_kind]['head']} chart for {ticker}: {exc}")
    height = int(784 * wb.height_factor(shown) * pct / 100)            # 784 = 80% of 980 (owner, 2026-12-21; was 820, 980): price pane plus the volume bars under it (owner, 2026-12-20); a big mover's chart is taller so the supply / demand and support / resistance zones do not pile up
    zones, sd_zones, txt = periods[0]                                  # the chart opens with these; a double click draws the next period's
    own = dict(trends=period_trends(shown, tf == "Weekly") if show_trend else [])      # and on the daily chart the previous day's high, low and close (owner, 2027-01-01)
    if tf == "Daily":
        own.update(prev=intraday.previous_day(data[tf]), weekly_zones=week)
        try:
            own["weekly_averages"] = weekly_averages(data)
        except Exception:                      # too little history
            pass
    args = (shown, f"{ticker} {tf} – " + (", ".join(n for n, on in (("support / resistance zones", show_sr),
            ("supply / demand zones", show_sd), ("textbook zones", show_txt)) if on) or "no zones"),
            zones, sd_zones, smas, tf == "Weekly", height)
    try:                                       # the chart drawn into the page itself, no frame: no scroll bar inside it,
        st.html(charts.chart_div(*args, txt_zones=txt, ah=ah, more=periods[1:], **own) + f"<!-- {st.session_state.get('lv_presses', 0)} -->", unsafe_allow_javascript=True)   # the page reflows (owner, 2026-12-21)
    except TypeError:                          # an older Streamlit without JavaScript in st.html: the framed chart
        st.iframe(charts.chart_html(*args, txt_zones=txt, ah=ah, more=periods[1:], **own), height=height + 10) if hasattr(st, "iframe") else \
            components.html(charts.chart_html(*args, txt_zones=txt, ah=ah, more=periods[1:], **own), height=height + 10)
    with st.expander(f"{tf}: support / resistance, supply / demand and textbook zones"):
        names = charts.names_of(shown.index, tf == "Weekly")
        for name, (zones, sd_zones, txt) in zip(names, periods):
            st.write(f"**{name[0].upper()}{name[1:]}**" + (f" (support / resistance and textbook: {names[1]})" if name == "6 months" and len(names) > 1 else ""))
            st.write("Support / resistance zones", [z["label"] for z in zones])
            st.write("Supply / demand zones", [b["label"] for b in sd_zones])
            st.write("Textbook zones", [t["label"] for t in txt])
