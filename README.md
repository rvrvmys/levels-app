# Support / resistance levels

Enter a ticker, see the daily (1Y) and weekly (2Y) support/resistance chart.
`spy_qqq_levels.py` is the original script, unchanged apart from removing the AutoTasks report block and downloading dividend-adjusted bars (Adj Close / Close, as TradingView with ADJ on); `app.py` is the page. Tests: `pytest tests`.

Run locally: `pip install -r requirements.txt && streamlit run app.py`
Deploy: share.streamlit.io -> New app -> pick this repo, branch main, file `app.py`.

## Supply / demand zones over the support / resistance zones (2026-12-15)

For the ticker typed, the page draws interactive daily (1Y) and weekly (2Y) candlestick charts with the swing support /
resistance zones from `spy_qqq_levels.py` (unchanged) and supply / demand zones from `zone_tools.py` on top. A wick runs from the base
of the candle body to its tip; 2 to 6 swing wicks that overlap (lows with lows, highs with highs, newest first) make one
unfilled box (a supply / demand zone) from the lowest to the highest point where they connect. Ignition candles (range 1.5 ATR or more on 1.5x
average volume or more) count as wicks too and their boxes rank first. A zone below the last close is demand (black), one
above it supply (red). Drag the chart to move it, scroll to zoom, drag an axis to stretch it, double-click to reset; dashed horizontal and vertical lines follow the mouse
with the price. `charts.py` builds the Plotly charts. Tests: `pytest tests`.

`zone_tools.py` (supply / demand zones, the broken-zone rule, chart height) is shared with the AutoTasks repo (`markethealth/zone_tools.py`, used for the report email, Telegram post and stdist Candle tab): the two files are byte-identical, so change both together. Zones price went straight through twice are dropped, as in the reports (owner, 2026-12-15); charts of tickers with a big price range are taller. `requirements.txt` must list matplotlib (`spy_qqq_levels.py` imports it); `tests/test_requirements.py` checks every import is listed.
