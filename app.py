"""Streamlit page: enter a ticker, get interactive daily (1Y) and weekly (2Y) candlestick charts with the swing
support / resistance zones (spy_qqq_levels.py, unchanged) and supply / demand zones (zone_tools.py) drawn over them."""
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
st.title("Supply / demand levels")
st.markdown("<style>@keyframes noteblink {0%, 100% {opacity: 1} 50% {opacity: 0.15}} "
            ".blinknote {color: #000; font-weight: 600; animation: noteblink 1.2s ease-in-out infinite}</style>"
            "<div class='blinknote'>A blinking box or line is a zone breakout: a supply zone broken up or a demand zone "
            "broken down, today on the daily chart, this week on the weekly chart.</div>",
            unsafe_allow_html=True)                    # owner, 2026-12-19
st.caption("Support / resistance zones (green / red bands) with supply / demand zones over them. A supply / demand zone is where 3 or more candle "
           "tips and body edges from 2 candles or more line up within the connect box's ATR (above the price candle bottoms, below it "
           "candle tops), ignition candles (1.5 ATR range on 1.5x volume) included; one on its own is a zone too. Zones close together "
           "join into one box (lines within 0.1 ATR, boxes within 0.05 ATR), no taller than the height cap. Price inside a zone keeps the colour it had (dashed). A long upper wick (a quarter of the candle or more) above the price, or a long lower wick below it, connects by its tip too, and the weekly chart connects within 2.5x the connect box. Labels also count rejections (upper wicks, a quarter of the candle or more, that reached a supply zone and closed below it), supports (lower wicks that dipped into a demand zone and closed above) and visits (separate times price came into the zone). Dotted blue / orange boxes are textbook zones: the 1 to 6 small "
           "candles (the base) a big candle (1.5 ATR or more), or 2-3 strong candles of one colour moving 1.5 ATR together, left from, body to wick, fresh or tested once, nearest 3 a side. Black box = below the last close (demand), "
           "red box = above it (supply). A dashed box is a zone the last close broke through today, or this week on the weekly chart (a supply zone it went above is now demand). Drag the chart to move it, scroll to zoom, drag an axis to stretch it, double-click to reset; dashed "
           "horizontal and vertical lines follow your mouse with the price, % from the last close and the date. Hovering a candle "
           "also shows its relative volume: its volume over the 20-day average (daily) or 20-week average (weekly). Bars under the price: candles at 1.0x their average volume or more, as tall as that "
           "multiple; green for an up day, red for a down day, except a reversal wick flips it (a red candle with a long lower wick is green, "
           "a small green candle with a long upper wick is red); Dojis get no bar.")


CHART_HEIGHT = 833                             # default chart height in px: 980 less 15% (owner, 2026-12-20)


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


with st.form("f"):
    box, _ = st.columns([1, 6])                        # a small ticker field, not the whole page width (owner, 2026-12-18)
    ticker = box.text_input("Ticker", value="SPY", max_chars=10).strip().upper()
    st.form_submit_button("Show charts")
c1, c2, c3, c4, c5, c6 = st.columns([1.3, 1.3, 1.3, 1.3, 1.3, 1.5])   # which zone methods to draw, all on by default (owner, 2026-12-18)
show_sr = c1.checkbox("Support / resistance", value=True)
show_sd = c2.checkbox("Supply / demand", value=True)
show_txt = c3.checkbox("Textbook zones", value=True)
connect_atr = c4.number_input("S/D connect within (x ATR)", min_value=0.001, max_value=3.0, value=float(wb.SD_CONNECT_ATR), step=0.01,
                              format="%.3f", help="Candle tips / bases this close to each other connect into a supply / demand zone.")
box_atr = c5.number_input("S/D box height cap (x ATR)", min_value=0.05, max_value=3.0, value=float(wb.SD_BOX_ATR), step=0.05,
                          format="%.2f", help="Lines (thin zones) within 0.1 ATR of each other, and boxes within 0.05 ATR, join "
                                              "into one box no taller than this.")      # this session only (owner, 2026-12-18)
chart_h = c6.number_input("Chart height (px)", min_value=400, max_value=3000, value=CHART_HEIGHT, step=50,
                          help="Height of each chart, price and volume panes together; a big mover's chart is taller by up to "
                               "2.5x so its zones do not pile up.")   # owner, 2026-12-20: 15% below the old 980, configurable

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
    st.header(f"{tf} ({'1 year' if tf == 'Daily' else '2 years'})")
    try:
        shown, zones, sd_zones, smas, txt = compute(data[tf], cfg, connect_atr, box_atr)
    except Exception as exc:                   # a new listing with too little history, say
        st.warning(f"Could not build the {tf.lower()} chart for {ticker}: {type(exc).__name__}: {exc}")
        continue
    height = int(chart_h * wb.height_factor(shown))        # the height box (default CHART_HEIGHT); a big mover's chart is taller so the supply / demand and support / resistance zones do not pile up
    zones, sd_zones, txt = (zones if show_sr else []), (sd_zones if show_sd else []), (txt if show_txt else [])
    page = charts.chart_html(shown, f"{ticker} {tf} – " + (", ".join(n for n, on in (("support / resistance zones", show_sr),
                             ("supply / demand zones", show_sd), ("textbook zones", show_txt)) if on) or "no zones"),
                             zones, sd_zones, smas, tf == "Weekly", height, txt_zones=txt)
    if hasattr(st, "iframe"):                  # components.html is removed in current Streamlit
        st.iframe(page, height=height + 10)
    else:
        components.html(page, height=height + 10)
    with st.expander(f"{tf}: support / resistance, supply / demand and textbook zones"):
        st.write("**Support / resistance zones**", [z["label"] for z in zones])
        st.write("**Supply / demand zones**", [b["label"] for b in sd_zones])
        st.write("**Textbook zones**", [t["label"] for t in txt])
