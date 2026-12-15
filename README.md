# Demand / supply levels

Enter a ticker, see the daily (1Y) and weekly (2Y) support/resistance chart.
`spy_qqq_levels.py` is the original script, unchanged apart from removing the AutoTasks report block and downloading dividend-adjusted bars (Adj Close / Close, as TradingView with ADJ on); `app.py` is the page. Tests: `pytest tests`.

Run locally: `pip install -r requirements.txt && streamlit run app.py`
Deploy: share.streamlit.io -> New app -> pick this repo, branch main, file `app.py`.

## Two zone methods side by side (2026-12-15)

For the ticker typed, the page draws interactive daily (1Y) and weekly (2Y) candlestick charts twice:
**A** the swing support / resistance zones from `spy_qqq_levels.py` (unchanged), **B** demand / supply zones from
`demand_supply.py` (a base of 1-5 small candles, then a departure of 2+ ATR; edges = base wicks; fresh / tested /
invalidated; ranked by departure, narrow base, volume, structure, freshness). Both carry thin unfilled boxes where swing
wicks overlap (a low's wick runs from its tip up to the candle body, a high's from the body to its tip; newest wicks first):
black for lows (demand side), blue for highs (resistance side).
Scroll to zoom, drag an axis to stretch it, double-click to reset; a dashed line follows the mouse with the price.
`charts.py` builds the Plotly charts. Tests: `pytest tests`.
