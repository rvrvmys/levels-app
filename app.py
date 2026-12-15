"""Streamlit page: enter a ticker, compare two ways of drawing zones on interactive daily (1Y) and weekly (2Y) charts.

A  swing support / resistance zones (spy_qqq_levels.py, as before: pivots clustered by price)
B  demand / supply zones from a base followed by a strong departure (demand_supply.py)
Both with bold black horizontal lines connecting swing wicks."""
import warnings

import streamlit as st
import streamlit.components.v1 as components

import charts
import demand_supply as ds
import spy_qqq_levels as lv

st.set_page_config(page_title="Demand / Supply Levels", layout="wide")
st.title("Demand / supply levels")
st.caption("Two zone methods side by side on the same bars. Scroll to zoom, drag an axis to stretch it, "
           "double-click to reset; a dashed horizontal line follows your mouse with the price under it. "
           "Bold black lines connect swing wicks (newest wicks set the price); bold blue = highs that reversed from a supply zone.")

WINDOW = {"Daily": 252, "Weekly": 104}      # bars the zones are found in: the chart's 1 year / 2 years


@st.cache_data(ttl=900, show_spinner=False)
def load(ticker: str) -> dict:
    warnings.filterwarnings("ignore")
    return {tf: lv.fetch_data(ticker, cfg["fetch_period"], cfg["interval"]) for tf, cfg in lv.TIMEFRAMES.items()}


def compute(raw, tf: str, cfg: dict, min_wicks: int):
    shown = lv.prepare(raw, cfg)                                   # the chart's bars, SMAs on the full history
    swing = [dict(z, label=f"{z['type']} {z['low']:.2f}–{z['high']:.2f} ({z['touches']}x)")
             for z in lv.build_zones(shown, cfg["pivot_window"], cfg["max_zones"])]
    weekly = tf == "Weekly"
    new = [dict(z, label=f"{z['type']} {z['low']:.2f}–{z['high']:.2f} · {z['status']}"
                         + (f" ×{z['tests']}" if z["tests"] else "") + f" · {z['depart_atr']:.1f} ATR")
           for z in ds.demand_supply_zones(raw, len(shown), weight=1.0 if weekly else 0.0)]
    wicks = [dict(w, label=f"{w['price']:.2f} ({w['wicks']} wicks)")
             for w in ds.wick_levels(raw, cfg["pivot_window"], len(shown), min_wicks=min_wicks)]
    atr_now = float(ds.atr_series(raw).iloc[-1])
    smas = {n: shown[f"SMA{n}"] for n in cfg["smas"]}
    return shown, swing, new, wicks, smas, atr_now


with st.form("f"):
    c1, c2, c3 = st.columns([2, 2, 2])
    ticker = c1.text_input("Ticker", value="SPY", max_chars=10).strip().upper()
    min_wicks = c2.number_input("Wick line: minimum wicks to connect", 1, 5, 2)
    layout = c3.radio("Layout", ["Side by side", "Stacked"], horizontal=True)
    st.form_submit_button("Show charts")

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
    shown, swing, new, wicks, smas, atr_now = compute(data[tf], tf, cfg, int(min_wicks))
    st.header(f"{tf} ({'1 year' if tf == 'Daily' else '2 years'})")
    cols = st.columns(2) if layout == "Side by side" else [st.container(), st.container()]
    height = 780 if layout == "Side by side" else 820
    for col, name, zones in ((cols[0], "A: swing support / resistance", swing), (cols[1], "B: demand / supply (base + departure)", new)):
        with col:
            page = charts.chart_html(shown, f"{ticker} {tf} – {name}", zones, ds.color_lines(wicks, zones, atr_now), smas, tf == "Weekly", height)
            if hasattr(st, "iframe"):                  # components.html is removed in current Streamlit
                st.iframe(page, height=height + 10)
            else:
                components.html(page, height=height + 10)
    with st.expander(f"{tf}: zones and wick lines"):
        st.write("**A swing zones**", [z["label"] for z in swing])
        st.write("**B demand / supply zones**", [z["label"] for z in new])
        st.write("**Wick lines (black)**", [w["label"] for w in wicks])
