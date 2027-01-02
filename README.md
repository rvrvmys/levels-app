# Supply / demand levels

Enter a ticker, see the daily (12 months) and weekly (2 years) chart with supply / demand, textbook and support / resistance zones.
`spy_qqq_levels.py` is the original script, unchanged apart from removing the AutoTasks report block and downloading dividend-adjusted bars (Adj Close / Close, as TradingView with ADJ on) by start / end dates, not `period=` (Yahoo can serve those a session behind; glue block at the end); `app.py` is the page. Tests: `pytest tests`.

Run locally: `pip install -r requirements.txt && streamlit run app.py`
Live: https://dslevels.streamlit.app/ (was stocklevels until 2026-12-19; the subdomain is set in Streamlit Cloud, app Settings -> General -> App URL).
Deploy: share.streamlit.io -> New app -> pick this repo, branch main, file `app.py`.

## Zones on the chart (updated 2026-12-27)

**How zones are found in this app and in the others (stdist, market health), side by side: AutoTasks' `ZONE_RULES.md`**
(https://github.com/rvrvmys/AutoTasks/blob/main/ZONE_RULES.md).

For the ticker typed, the page draws interactive daily (6 and 12 months) and weekly (1 and 2 years) candlestick charts. On the weekly chart
every zone is found in the candles of the period shown (owner, 2026-12-27): a double click to the next period brings that period's zones. On the daily chart that holds
for supply / demand; support / resistance and textbook zones come from 12 months in the 6-month view too, exactly stdist's and the market health report's.
Supply / demand of the opening 6 months and 1 year, and weekly support / resistance and textbook of the 2 years, are theirs as well. A third period, 18 months or 3 years, is there only when it is needed (owner, 2026-12-27,
MSTR): the price has no zone above it, or none below it, in 12 months / 2 years and the older candles have one there. It shows the zones of
12 months / 2 years plus the older ones on that side (`zone_tools.fill_side`, stdist's rule; support / resistance, supply / demand and textbook each by
itself, only the kinds ticked; a missing textbook zone alone does not call for it, as they often lack a side: 3 of 100 tickers daily, 5 weekly). Without it the older candles are not on the chart at all. A dragged view
keeps the zones of the last period, named in the heading; the lists under each chart have every period's. The weekly chart has no SMA 200, and its SMA 50 starts
where it has 50 weeks; daily downloads 3 years, so that the SMA 200 is there from the first candle shown and
the weekly bars can be made from the daily ones (owner, 2026-12-27, as stdist: Yahoo's own weekly bar is too high in a week with a dividend; it is used only where days are missing).
Today's candle (owner, 2026-12-21, as AutoTasks stdist): Tradier's real-time quote when `TRADIER_TOKEN` is set (Streamlit
app Settings -> Secrets), else after the close Tradier's daily bar, else Finviz's numbers (`FINVIZ_AUTH`), else Yahoo's bar; just after the close Yahoo's bar has no close yet, so it comes from Finnhub
(`FINNHUB_API_KEY`) or Yahoo's last price (`quotes.py`). History is
Yahoo's, dividend-adjusted, kept 15 minutes; the quote is asked again on every Show (20 seconds). Every weekly bar is made from its days (`pricefeed.week_from_days`).
Every NYSE day from the first bar to yesterday is checked (owner, 2026-12-23: Yahoo lost 12/22 for every ticker, and the change was
measured from 12/21). A day Yahoo lacks is filled for that ticker from Tradier, else Finviz (`FINVIZ_AUTH`, optional), else Yahoo's
hourly bars; small text over the charts says so, and a day nobody has is a large red error. Today's candle of the S&P 500 (`^SPX`, `^GSPC`) and `^VIX` comes from Tradier's real-time `SPX` / `VIX` quote like a stock's (owner, 2026-12-31: Yahoo's `^SPX` and `^VIX` are 15 minutes late; `quotes.INDEX_AT_TRADIER`), with Yahoo's volume; their history, and everything of the other indexes, is Yahoo's. `SPX`, `GSPC`, `VIX` and `NDX` can be typed without the `^`; NIFTY and six other foreign indexes are checked against their own exchange's days, futures and currencies against NYSE's.
SPY and QQQ only (owner, 2026-12-23): every finished day, volume above all, is from updateHistData's adjusted .csv files in the private
IndexStrats repo, read with the Streamlit secret `INDEXSTRATS_TOKEN` (a fine-grained GitHub token for IndexStrats only, *Contents:
Read-only*). Without it, or when a file ends too early, Yahoo's bars are used and small text over the charts says so.
The code is `pricefeed.py`, the same file as in AutoTasks (`common/`), IndexStrats and portMonitor: change it in AutoTasks and run
`python -m common.sync_pricefeed` there. The rules, the same for every app, are in AutoTasks' `PRICE_DATA_RULES.md` (https://github.com/rvrvmys/AutoTasks/blob/main/PRICE_DATA_RULES.md); `tests/test_pricefeed_copy.py` fails when the copies differ.
Candle hover: `OHL: o, h, l`, `C: close ▲/▼ %` (green / red, from the previous close), `Rel Vol: 1.35x; dd/mm/yy`.
Lines: EMA 9 (light green), SMA 21 (light purple), SMA 35 (orange), SMA 50 (black), SMA 200 (light blue) and Supertrend(10, 4) (mid green while
bullish, dark red while bearish; TradingView's rule, the same as stdist), all on the full history.

* **Support / resistance** (green / red bands): the swing zones from `spy_qqq_levels.py` (unchanged).
* **Supply / demand** (black / red boxes, `zone_tools.supply_demand_zones`): 3 or more candle wick tips and body edges
  from 2+ candles within the "connect" box's ATR (default 0.02; weekly charts use 2.5x it). Above the price only candle
  bottoms count, below it only tops; a long upper wick's tip (a quarter of the candle or more) above the price, or a long
  lower wick's tip below it, connects too. Close zones join (lines within 0.1 ATR, boxes within 0.05 ATR) up to the
  "box height cap". Labels: tips, bases, rejection / support tips, swing lows / highs, rejections (upper wicks into a
  supply zone that closed below it) or supports (the demand mirror), and how many times price visited the zone.
* **Textbook** (dotted blue / orange, `zone_tools.txtbook_zones`): a base of 1-6 small-body candles, then a departure of
  one 1.5 ATR candle or 2-3 strong candles of one colour moving 1.5 ATR together; distal edge at the base's far wick,
  proximal at its near body edge; never today's (maybe still forming) candle as the departure; RBR / DBR / RBD / DBD; departure volume of 1.2x or more is named; fresh or tested once.
* Below the last close is demand, above it supply; a zone price broke through today is dashed (one price is still inside stays solid) and keeps the
  side it came from. Supply / demand zones are boxes, also when they nearly touch; only a thin one (under 8 pixels tall with the whole chart shown, `charts.BOX_MIN_PX`) right under another is a thick line. Their labels are outside the chart, right of the candles (owner, 2026-12-26); a textbook label that would hit a supply / demand label goes over its box. A supply zone
  the last close broke above, or a demand zone it broke below (today on daily, this week on weekly; supply / demand and
  textbook), blinks, box or line (`charts.BLINK_CSS`).

## Page and chart layout (final, owner 2026-12-20: keep it, do not revert)

* **Top of the page:** the title is small and at the very top; point at it for the full description of the zones and
  the chart. One input row (each part as wide as its text; wraps on a narrow screen instead of cutting labels): ticker box (no label; Enter or **Show charts**; typing a ticker anywhere on the page goes into it, Enter draws it), the three zone checkboxes (Support /
  resistance, Supply / demand, Textbook), then **Connect** and **Box cap** (supply / demand settings in ATRs, this session
  only; the ? explains each). Under it a plain **Note:** that a blinking box or line is a zone breakout. Daily and Weekly
  headings are the title's size, each with a **Height %** box (50-300, step 10): that chart redraws at that % of its
  normal height and the page reflows (the charts are drawn into the page itself, `charts.chart_div` via
  `st.html(..., unsafe_allow_javascript=True)`, no frame, so never a scroll bar inside a chart); a new ticker starts again at 100; the page has only a small left padding so the charts get the width.
* **Labels:** short (`Res 241.04–244.93`, `Supply 170.14–171.61`, `Txt supply DBD 199.81–208.81`, `*` = broken or price
  inside); point at one for its full label on light yellow. Support / resistance labels sit inside their bands at the
  chart's left edge, supply / demand labels in their own space right of the candles (owner, 2026-12-23: they covered the newest ones), textbook labels under (or over) their box's
  left end. That space is as wide as the longest label, and never narrower than the mouse line's price (46 px at 600.00); a textbook label may reach into it.
* **Mouse:** dashed horizontal and vertical lines follow it (the vertical one snaps to the nearest candle); the price
  shows as plain black text at the right end of the line (owner, 2026-12-30) (`N.NNx` in the volume pane). Hover boxes are light yellow.
* **Zoom:** drag to move, scroll to zoom, drag an axis to stretch it. The daily chart opens with 6 months and the weekly with 1 year
  (owner, 2026-12-23), for every ticker entered. Double-click
  or double-tap steps through periods (owner, 2026-12-23; `charts.ZOOM_STEPS`): daily 6 and 12 months (18 when needed) and again, weekly 1 and 2 years (3 when needed) and
  again; from any other view (dragged, zoomed, shorter) it goes back to the opening view first. The heading over the chart follows: `Daily (6 months)`, or the first and last
  day shown after a drag or zoom with the period its zones are from, or `since Nov 19 '26` for a newly listed ticker. The price axis
  re-fits the candles in view. Zooming out never adds empty space: dates stop at the first / last candle; zooming the price
  axis out makes the chart itself shorter (price pane down to 160 px, the frame on the page with it; volume pane unchanged),
  zooming back in makes it taller again up to its normal height, then zooms in as usual; double-tap restores
  the full height (owner, 2026-12-21).
* **After hours (AH) and premarket (Pre) line:** from the close until 4 AM New York (3 AM Central) of the next session, a dotted black line at the last after-hours
  trade, bold `AH 734.87` on it inside the chart, on both charts (owner, 2026-12-23; hover: change from the close, time). From
  then until the 9:30 open (8:30 Central) the same line at the last premarket trade, `Pre 734.87` (owner, 2026-12-31). Both from
  Tradier's one-minute bars (`pricefeed.outside_trade`, the same code as stdist's charts; needs `TRADIER_TOKEN`). Candles, zones and averages keep the official close. No
  line for indexes and coins, or without such a trade. The price axis takes the line in, also after a big move.
* **Intraday** (dropdown; 15 min at start-up and for every new ticker, owner, 2027-01-01): 5 min, 15 min, 30 min or 4 hour candles in a chart over the daily one. Regular
  hours, Central time, candles side by side with no gap for nights or weekends. A double click shows more: 5 min 2 / 5 / 10 days, 15 min
  5 / 10 / 20 days, 30 min 10 / 20 days, 4 hour 1 / 3 / 6 months (two candles a day, 8:30 to 12:30 and 12:30 to 3:00, as TradingView). EMA 9,
  EMA 21, SMA 50, SMA 200 and Supertrend(10, 4) of the chosen candles (owner, 2026-12-31) and VWAP (from each day's open; none on 4 hour, for an index or a coin), with the daily chart's
  levels nearest to the price (owner, 2026-12-31): two supply, two demand, one textbook supply, one
  textbook demand, one support, one resistance; one broken today only where standing ones do not fill the places (`FIVE_ZONES` in
  `app.py`). One outside the prices on screen does not show; labels stay in view while a part of the zone is. Hover: the change is from the day before's official close.
  - The daily chart's levels (owner, 2026-12-31) stand in a strip right of the candles (`STRIP`, 60 px, 16 in a window under 700): a short line or box at the level,
    light dots from it back over the newest candles (120 px, 40 in such a window, at least 8 candles), then its name with **D.** for daily (D.Supply, D.Demand, D.Txt supply, D.Resist, D.Support); names that would meet
    go apart, a thin line leads to the level. Filled tags (`app.daily_marks`): **D.ST**, the daily Supertrend, green while the newest price is
    over it, red under it, and the nearest daily average above and the nearest below the price in their colors. One beyond the prices on
    screen has its tag at that edge with an arrow. Auto refresh moves, picks and colors the tags; the zones change with Show charts.
  - Nothing weekly is on it (owner, 2027-01-01). The **daily chart** has the weekly chart's levels, every day, with bold **W.** names right of the candles: its averages
    within 2 daily ATR of the price (`weekly_averages`, `WEEKLY_NEAR_ATR`; light dots over the newest candles; Auto refresh moves, shows and hides them), and its nearest standing
    zone above and below the price, also only within 2 daily ATR (from its near edge; so there may be none; as of Show charts), of any kind, 1 year first, then its longer periods (`weekly_bands`: light dotted boxes, a textbook one named without its pattern; at the edge with an arrow when off the opening view).
  - **ORB H / ORB L** (owner, 2027-01-01): high and low of the newest day's first candle of the chart's own size (5, 15 or 30 minutes, 4 hours), from when it is
    finished; regular-hours tickers only. **PDH / PDL / PDC**: the daily candle of the newest session before today (New York; `previous_day`), on the
    intraday and the daily chart alike (owner, 2027-01-01, 7:18 PM): ahead of the open and on a day without a session that is the last one. Lines from the day's first candle to the right
    edge, tags in the strip (`day_levels`); while the intraday chart still ends with that session's own candles, only from its last candle on. The daily chart has them as short dashed lines at its right end. The hover names the date.
  - **Trend lines** (owner, 2027-01-01; `trend_lines`, the daily and weekly charts too, each from its own candles): at most one rising line under the price through swing lows (blue) and one
    falling line over it through swing highs (pink). Points: the tips and bases (body ends) of the swing candles, in any mix, within the
    line's own 0.030 ATR (14) of the chart's candles, weekly too (`TREND_CONNECT`, owner 3:34 PM; apart from supply / demand's Connect box); lines only, never a box. A line can begin at any swing, not only at the highest or
    lowest. The order (owner, 3:43 PM; recent: it reaches one of the two newest swings, `TREND_RECENT`): recent with four points or more (`TREND_POINTS`), recent with three, older with four, older with three, recent with two, older with two (three or more are thicker); of several one that no wick went through, then the nearest to the price. A swing: the lowest /
    highest of 2 candles on both sides, among the candles of the period on screen: every double click step of every chart has its own lines (owner, 3:50 PM; `app.period_trends`, `intraday.frame`), a dragged view keeps the last period's; first and last at least 10 candles apart; no finished close beyond the line (a wick may be). Two swings with 2 finished candles after them make the
    line; a newer one, the newest candle too while its low / high is beyond the two before it, counts as a point when it fits such a line, but never makes one (owner, 3:42 PM): no 2-point line to today's price. One a candle closed
    through blinks and stays for 5 more candles (`TREND_KEEP`), on the weekly chart one more week, beside the next one that stands. Auto refresh finds the lines again on all three charts, so one the newest price crosses begins to blink (owner, 7:18 PM; `charts.trend_traces`, `newTrends` in `_JS`).
    The **Trends** box in the top row (on at first) switches them off on every chart.
  - **Volume bars** and `Rel Vol` in the hover (owner, 2027-01-01): the daily chart's rules below, over the average of the chart's own 20 candles (regular hours
    only); none for an index or a coin. The axis ends at 5x at most, the hover has
    the full number. The pane (90 px) is added under the chart's height.
  - 15 and 30 minutes are joined from the same 5-minute candles (`bars`). Those are Tradier's (finished days kept for the day, Show charts asks again; today's in real
    time), Yahoo's for a day Tradier lacks and for futures, coins and `^NDX`; every trading day is checked, also for holes. 4 hour adds
    Yahoo's hourly candles before those (`longer`), as Tradier has none that old; days its long answer lacks are asked for once more, and a day still without most of them is one candle from its daily bar (said on the page).
  - Finished days are put on the dividend- and split-adjusted scale of the daily bars, and no candle goes past its day's high or low
    (`as_daily`), so that they fit the zones; Yahoo's older hourly candles have false spikes now and then.
  - SMA 200 needs 200 candles before the first one shown: Yahoo's 5-minute ones before Tradier's 25 days (`WARM_DAYS` 38 in all), and for
    4 hour 11 months of days (`LONG_DAYS`). A new listing's line begins where it has 200.
  - Auto refresh replaces today's candles and adds new ones, the zoom stays.
  - **All of it is `intraday.py`**, which needs only `pricefeed.py` and plotly, no Streamlit: another app copies the file and calls `history`,
    `today`, `frame`, `chart_div` (its first lines say how). `app.py` keeps the cached answers and turns zones into its plain bands (`as_bands`).
* **Auto refresh** (checkbox, off at first; owner, 2026-12-31): every 30 seconds, 4 AM to 8 PM New York on trading days, a new quote. Only
  the newest candle, its hover and volume bar, the last value of the averages and the AH / Pre line are redrawn, in the page (`app.live`, a
  Streamlit fragment, sends `charts.live_update` to `__lvLive` in `charts._JS`); zoom, height and zones stay. A new day's candle, or the
  AH / Pre line coming or going, redraws the page. A failed check keeps the chart and says so. **Last fetch** is when the newest price was
  fetched (Central); for what only Yahoo has (`^NDX`, futures, coins) that is its kept history, up to 15 minutes old. **Show charts** always gets a new
  quote and draws the whole chart (those Yahoo tickers: the history again too).
* **Volume pane:** 8 px under the price pane. A candle's hover shows its relative volume, `Rel vol 1.8x (12.3M vs
20-day avg 6.8M)`: volume over the 20-bar average up to and including it (TradingView's Volume MA 20; 20 weeks on weekly). Under the price, a bar for each candle at 1.0x that average or more (`charts.volume_bars`),
as tall as the multiple: green on up days, red on down days, a reversal wick flips it (AutoTasks' shared rule: a red candle with a
lower wick of half its range is green, a small-body green one with such an upper wick red); Dojis get no bar. `charts.py` builds the Plotly charts. Tests: `pytest tests`.

`zone_tools.py` (supply / demand zones, the broken-zone rule, chart height) is shared with the AutoTasks repo (`markethealth/zone_tools.py`, used for the report email, Telegram post and stdist Candle tab): the two files are byte-identical, so change both together. Zones price went straight through twice are dropped, as in the reports (owner, 2026-12-15); charts of tickers with a big price range are taller. `requirements.txt` must list matplotlib (`spy_qqq_levels.py` imports it); every package has an upper bound below its next major version (a Streamlit Cloud reboot cannot pull a breaking release) and no lower bound; `tests/test_requirements.py` checks both.
