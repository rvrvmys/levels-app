"""Streamlit page: enter a ticker, get interactive daily (1Y) and weekly (2Y) candlestick charts with the swing
support / resistance zones (spy_qqq_levels.py, unchanged) and supply / demand zones (zone_tools.py) drawn over them."""
import html
import importlib
import warnings

import streamlit as st
import streamlit.components.v1 as components

import charts
import spy_qqq_levels as lv
import zone_tools as wb

# Streamlit Cloud keeps its Python process across a redeploy, so a module imported before an update stays old:
# reload the helper modules on every run.
for _m in (wb, lv, charts):                       # zone_tools first: the other two use it
    importlib.reload(_m)

st.set_page_config(page_title="Supply / Demand Levels", layout="wide")
ABOUT = ("Support / resistance zones (green / red bands) with supply / demand zones over them. A supply / demand zone is where 3 or more candle "
           "tips and body edges from 2 candles or more line up within the Connect box (x ATR) (above the price candle bottoms, below it "
           "candle tops), ignition candles (1.5 ATR range on 1.5x volume) included; one on its own is a zone too. Zones close together "
           "join into one box (lines within 0.1 ATR, boxes within 0.05 ATR), no taller than the Box cap. Price inside a zone keeps the colour it had (dashed). A long upper wick (a quarter of the candle or more) above the price, or a long lower wick below it, connects by its tip too, and the weekly chart connects within 2.5x the connect box. Labels also count rejections (upper wicks, a quarter of the candle or more, that reached a supply zone and closed below it), supports (lower wicks that dipped into a demand zone and closed above) and visits (separate times price came into the zone). Dotted blue / orange boxes are textbook zones: the 1 to 6 small "
           "candles (the base) a big candle (1.5 ATR or more), or 2-3 strong candles of one colour moving 1.5 ATR together, left from, body to wick, fresh or tested once, nearest 3 a side. Black box = below the last close (demand), "
           "red box = above it (supply). A dashed box is a zone the last close broke through today, or this week on the weekly chart (a supply zone it went above is now demand). Zone labels are short; point at one for its full description. Drag the chart to move it, scroll to zoom, drag an axis to stretch it, the daily chart opens zoomed in 50% (double-click or double-tap shows all candles, again zooms back), double-click resets the weekly; dashed "
           "horizontal and vertical lines follow your mouse, with the price on the left axis. Hovering a candle "
           "also shows its relative volume: its volume over the 20-day average (daily) or 20-week average (weekly). Bars under the price: candles at 1.0x their average volume or more, as tall as that "
           "multiple; green for an up day, red for a down day, except a reversal wick flips it (a red candle with a long lower wick is green, "
           "a small green candle with a long upper wick is red); Dojis get no bar.")
st.markdown("<style>.lvtitle {position: relative; display: inline-block; font-size: 1.375rem; font-weight: 700; margin: 0 0 4px; cursor: help} "
            ".lvtitle .lvtip {display: none; position: absolute; left: 0; top: 100%%; z-index: 1000; width: min(760px, 90vw); "
            "background: #FFF9C4; border: 1px solid #B8A200; border-radius: 4px; padding: 8px 10px; font-size: 13px; font-weight: 400; "
            "line-height: 1.45; color: #222} .lvtitle:hover .lvtip {display: block} "
            ".lvsub {font-size: 1.375rem; font-weight: 700; margin: 0; white-space: nowrap} "
            ".block-container, [data-testid='stMainBlockContainer'] {padding-top: 0.75rem; padding-left: 1rem} "   # no empty space above the title (owner, 2026-12-20)
            "header[data-testid='stHeader'], header[data-testid='stHeader'] div {background: transparent; pointer-events: none !important} "
            "header[data-testid='stHeader'] button, header[data-testid='stHeader'] a, header[data-testid='stHeader'] button * {pointer-events: auto !important} "   # the menu still works
            "[class*='st-key-toprow'] [data-testid='stColumn'], [class*='st-key-head_'] [data-testid='stColumn'] {flex: 0 0 auto !important; width: auto !important; min-width: 0} "
            "[class*='st-key-toprow'] [data-testid='stHorizontalBlock'], [class*='st-key-head_'] [data-testid='stHorizontalBlock'] {flex-wrap: wrap; gap: 0.6rem 1.2rem} "
            "[class*='st-key-toprow'] div[data-testid='stTextInput'] {width: 80px} [class*='st-key-toprow'] label p {white-space: nowrap} "   # content-sized, never cut off
            "div[data-testid='stTextInputRootElement'] {height: 30px; min-height: 30px} "
            "div[data-testid='stTextInput'] input {height: 30px; padding: 2px 8px} "
            "div[data-testid='stButton'] button {min-height: 30px; height: 30px; padding: 0 10px} "   # ticker box and Show the same small height (owner, 2026-12-20)
            "div[data-testid='stNumberInput'] > div:last-child {width: 120px; flex: 0 0 120px} "   # narrow number boxes, both labels show (owner, 2026-12-20)
            "div[data-testid='stNumberInput'] {display: flex; flex-direction: row; align-items: center; gap: 6px} "
            "div[data-testid='stNumberInput'] > label, div[data-testid='stNumberInput'] [data-testid='stWidgetLabel'] {margin: 0 0 0 8px; min-width: fit-content; white-space: nowrap}</style>"
            "<div class='lvtitle'>Supply / demand levels<div class='lvtip'>%s</div></div>" % html.escape(ABOUT),
            unsafe_allow_html=True)            # title at half size; the long description shows when pointing at it (owner, 2026-12-20)


@st.cache_data(ttl=900, show_spinner=False)
def load(ticker: str) -> dict:
    warnings.filterwarnings("ignore")
    return {tf: lv.fetch_data(ticker, cfg["fetch_period"], cfg["interval"]) for tf, cfg in lv.TIMEFRAMES.items()}


def compute(raw, cfg: dict, connect_atr: float = wb.SD_CONNECT_ATR, box_atr: float = wb.SD_BOX_ATR):
    shown = lv.prepare(raw, cfg)                                   # the chart's bars, SMAs on the full history
    shown = shown.assign(VolAvg20=raw["Volume"].rolling(charts.VOL_AVG_BARS).mean().reindex(shown.index))   # candle hover: relative volume (owner, 2026-12-20)
    zones = [dict(z, label=f"{z['type']} {z['low']:.2f}–{z['high']:.2f} ({z['touches']}x)")
             for z in lv.build_zones(shown, cfg["pivot_window"], cfg["max_zones"])]
    sd_zones = wb.classify(wb.supply_demand_zones(raw, cfg["pivot_window"], len(shown), connect_atr=connect_atr, box_atr=box_atr), float(shown["Close"].iloc[-1]), float(shown["Close"].iloc[-2]),
                           "this week" if cfg["interval"] == "1wk" else "today", closes=shown["Close"])   # price inside keeps its side
    smas = {n: shown[f"SMA{n}"] for n in cfg["smas"]}
    txt = wb.txtbook_zones(raw, len(shown), keep_broken=True)      # (broken today kept, to blink) the books' base + departure zones (owner, 2026-12-18)
    return shown, zones, sd_zones, smas, txt


row = st.container(key="toprow").columns(8, vertical_alignment="center")   # one line, each part as wide as it needs (owner, 2026-12-20)
ticker = row[0].text_input("Ticker", value="SPY", max_chars=10, label_visibility="collapsed", placeholder="Ticker").strip().upper()
row[1].button("Show charts")                     # Enter in the box shows them too
show_sr = row[2].checkbox("Support / resistance", value=True)   # which zone methods to draw, all on by default (owner, 2026-12-18)
show_sd = row[3].checkbox("Supply / demand", value=True)
show_txt = row[4].checkbox("Textbook", value=True)
connect_atr = row[5].number_input("Connect", min_value=0.001, max_value=3.0, value=float(wb.SD_CONNECT_ATR), step=0.01, format="%.3f",
                                  help="Supply / demand: candle tips and bases this close to each other (x ATR) connect into a zone.")
box_atr = row[6].number_input("Box cap", min_value=0.05, max_value=3.0, value=float(wb.SD_BOX_ATR), step=0.05, format="%.2f",
                              help="Supply / demand: lines (thin zones) within 0.1 ATR of each other, and boxes within 0.05 ATR, join "
                                   "into one box no taller than this (x ATR).")      # this session only (owner, 2026-12-18)

st.markdown("<div style='color: #000; font-size: 0.85rem; margin: -0.7rem 0 -0.5rem'><b>Note:</b> a blinking box or line is a zone breakout: a supply zone broken up or a demand zone "
            "broken down, today on the daily chart, this week on the weekly chart.</div>",
            unsafe_allow_html=True)                    # owner, 2026-12-19; under the input row (owner, 2026-12-20)

if not ticker.replace("-", "").replace(".", "").replace("^", "").isalnum():
    st.error("Enter a valid ticker symbol, for example SPY or AAPL.")
    st.stop()
try:
    with st.spinner(f"Loading {ticker}…"):
        data = load(ticker)
except Exception as exc:
    st.error(f"Could not load {ticker}: {exc}")
    st.stop()

for tf, cfg in lv.TIMEFRAMES.items():
    head, hbox, _ = st.container(key=f"head_{tf}").columns(3, vertical_alignment="center")   # heading and Height % on one line (owner, 2026-12-21)
    head.markdown(f"<div class='lvsub'>{tf} ({'1 year' if tf == 'Daily' else '2 years'})</div>", unsafe_allow_html=True)   # the title's size (owner, 2026-12-20)
    pct = hbox.number_input("Height %", min_value=30, max_value=300, value=100, step=10, key=f"h_{tf}_{ticker}",   # per ticker: a new ticker starts at 100 (owner, 2026-12-21)
                            help="This chart's height as a % of its normal height; the page redraws at the new size (owner, 2026-12-21).")
    try:
        shown, zones, sd_zones, smas, txt = compute(data[tf], cfg, connect_atr, box_atr)
    except Exception as exc:                   # a new listing with too little history, say
        st.warning(f"Could not build the {tf.lower()} chart for {ticker}: {type(exc).__name__}: {exc}")
        continue
    height = int(784 * wb.height_factor(shown) * pct / 100)            # 784 = 80% of 980 (owner, 2026-12-21; was 820, 980): price pane plus the volume bars under it (owner, 2026-12-20); a big mover's chart is taller so the supply / demand and support / resistance zones do not pile up
    zones, sd_zones, txt = (zones if show_sr else []), (sd_zones if show_sd else []), (txt if show_txt else [])
    args = (shown, f"{ticker} {tf} – " + (", ".join(n for n, on in (("support / resistance zones", show_sr),
            ("supply / demand zones", show_sd), ("textbook zones", show_txt)) if on) or "no zones"),
            zones, sd_zones, smas, tf == "Weekly", height)
    try:                                       # the chart drawn into the page itself, no frame: no scroll bar inside it,
        st.html(charts.chart_div(*args, txt_zones=txt), unsafe_allow_javascript=True)   # the page reflows (owner, 2026-12-21)
    except TypeError:                          # an older Streamlit without JavaScript in st.html: the framed chart
        st.iframe(charts.chart_html(*args, txt_zones=txt), height=height + 10) if hasattr(st, "iframe") else \
            components.html(charts.chart_html(*args, txt_zones=txt), height=height + 10)
    with st.expander(f"{tf}: support / resistance, supply / demand and textbook zones"):
        st.write("**Support / resistance zones**", [z["label"] for z in zones])
        st.write("**Supply / demand zones**", [b["label"] for b in sd_zones])
        st.write("**Textbook zones**", [t["label"] for t in txt])
