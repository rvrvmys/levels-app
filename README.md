# Demand / supply levels

Enter a ticker, see the daily (1Y) and weekly (2Y) support/resistance chart.
`spy_qqq_levels.py` is the original script, unchanged apart from removing the AutoTasks report block and downloading dividend-adjusted bars (Adj Close / Close, as TradingView with ADJ on); `app.py` is the page. Tests: `pytest tests`.

Run locally: `pip install -r requirements.txt && streamlit run app.py`
Deploy: share.streamlit.io -> New app -> pick this repo, branch main, file `app.py`.

## Wick boxes over the support / resistance zones (2026-12-15)

For the ticker typed, the page draws interactive daily (1Y) and weekly (2Y) candlestick charts with the swing support /
resistance zones from `spy_qqq_levels.py` (unchanged) and wick boxes from `wick_boxes.py` on top. A wick runs from the base
of the candle body to its tip; 2 to 6 swing wicks that overlap (lows with lows, highs with highs, newest first) make one
unfilled box from the lowest to the highest point where they connect. Ignition candles (range 1.5 ATR or more on 1.5x
average volume or more) count as wicks too and their boxes rank first. A box below the last close is demand (black), one
above it supply (red). Drag the chart to move it, scroll to zoom, drag an axis to stretch it, double-click to reset; dashed horizontal and vertical lines follow the mouse
with the price. `charts.py` builds the Plotly charts. Tests: `pytest tests`.

`wick_boxes.py` is shared with the AutoTasks repo (`markethealth/wick_boxes.py`, used for the report email, Telegram post and stdist Candle tab): the two files are identical, so change both together. `requirements.txt` must list matplotlib (`spy_qqq_levels.py` imports it); `tests/test_requirements.py` checks every import is listed.

The base + departure and ignition-candle demand / supply zones tried before were dropped (backtests in AutoTasks
`backtest/results/44-zones-compare.md`); they are in git history (`demand_supply.py`).
