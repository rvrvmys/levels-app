import numpy as np
import pandas as pd

import charts
import zone_tools as wb


def test_broken_zones_blink_boxes_and_thick_lines():
    """Owner, 2026-12-19: a zone price broke out of / down from today (this week on the weekly chart) blinks, box or
    thick line; the others don't."""
    idx = pd.bdate_range("2025-01-01", periods=60)
    p = 100 + np.cumsum(np.random.default_rng(1).normal(0, 1, 60))
    df = pd.DataFrame({"Open": p, "High": p + 1, "Low": p - 1, "Close": p + 0.2, "Volume": 1e6}, index=idx)
    sd = [dict(low=p[-1] - 2.01, high=p[-1] - 2, x0=idx[10], color=wb.SUPPLY_COLOR, label="a", broken=True, breakout="up"),
          dict(low=p[-1] - 1.99, high=p[-1] - 1.98, x0=idx[10], color=wb.DEMAND_COLOR, label="b", broken=True, breakout="down"),
          dict(low=p[-1] + 5, high=p[-1] + 6, x0=idx[10], color=wb.SUPPLY_COLOR, label="c", broken=False, breakout="")]
    txt = [dict(low=p[-1] + 8, high=p[-1] + 9, x0=idx[5], color=wb.TXT_SUPPLY_COLOR, label="t", breakout="up")]
    fig = charts.build_figure(df, "T", [], sd, {}, False, 600, txt)
    blink = [s for s in fig.layout.shapes if str(s.line.color).endswith(f",{charts.BLINK_ALPHA})")]
    assert len(blink) == 3 and {s.type for s in blink} == {"rect", "line"}
    assert charts.BLINK_CSS in charts.chart_html(df, "T", [], sd, {}, False, 600, txt_zones=txt)


def test_a_tall_zone_close_to_the_next_stays_a_box():
    """Owner, 2026-12-26 (NVDA weekly): zones that nearly touch are boxes when there is height for one; only a thin one is
    a thick line. Each label stays at its zone's middle, so two labels never overlap; the top zone's is above its box."""
    idx = pd.bdate_range("2025-01-01", periods=60)
    p = np.linspace(100, 200, 60)
    df = pd.DataFrame({"Open": p, "High": p + 1, "Low": p - 1, "Close": p + 0.2, "Volume": 1e6}, index=idx)
    z = lambda lo, hi: dict(low=lo, high=hi, x0=idx[10], color=wb.DEMAND_COLOR, label="z", broken=False, breakout="")
    for weekly in (False, True):
        fig = charts.build_figure(df, "T", [], [z(110, 119.8), z(120, 130), z(130.2, 130.6), z(131, 140)], {}, weekly, 800)
        assert [s.type for s in fig.layout.shapes] == ["rect", "rect", "line", "rect"]
        assert [(s.y0, s.y1) for s in fig.layout.shapes][:2] == [(110, 119.8), (120, 130)]
        assert [round(a.y, 2) for a in fig.layout.annotations] == [114.9, 125, 130.4, 140]


def test_txt_label_moves_over_its_box_when_under_is_taken():
    """Owner, 2026-12-19: a textbook label that would run into a supply / demand label goes over its box instead."""
    tz = [dict(low=100.0, high=101.0), dict(low=110.0, high=111.0)]
    assert charts.txt_label_spots([(99.5, 100.2)], tz, 1.0) == [(101.0, "bottom"), (110.0, "top")]
    assert charts.txt_label_spots([(99.5, 100.2), (101.0, 102.0)], tz[:1], 1.0) == [(100.0, "top")]   # both taken: under


def test_candle_hover_three_lines():
    """Owner, 2026-12-21: OHL, then C with a green / red arrow and % from the previous close, then Rel Volume (volume
    over the 20-bar average incl. the bar, TradingView MA 20)."""
    idx = pd.bdate_range("2025-01-01", periods=30)
    vol = np.full(30, 1e6)
    vol[-1] = 2.5e6
    close = np.full(30, 10.0)
    close[-1], close[-2] = 10.5, 10.0
    df = pd.DataFrame({"Open": 10.0, "High": 11.0, "Low": 9.0, "Close": close, "Volume": vol}, index=idx)
    txt = charts.candle_hover(df)
    assert txt[-1] == ("OHL: 10.00, 11.00, 9.00<br>C: 10.50 <span style='color:%s'>▲ +5.00%%</span><br>Rel Vol: 2.33x; 11/02/25"
                       % charts.GREEN)
    assert txt[0] == "OHL: 10.00, 11.00, 9.00<br>C: 10.00<br>01/01/25"                    # no previous close, no 20-bar average
    down = charts.candle_hover(df.assign(Close=close[::-1].copy()))[1]
    assert charts.RED in down and "▼ -4.76%" in down
    assert charts.candle_hover(df.assign(Volume=0.0))[-1].endswith("</span><br>11/02/25")    # an index: no volume line
    fig = charts.build_figure(df, "T", [], [], {}, False, 600)
    assert fig.data[0].text[-1] == txt[-1] and fig.data[0].hoverinfo == "text"

def test_volume_bars_only_at_1x_coloured_by_the_shared_rule():
    """Owner, 2026-12-20: bars under the price only for candles at 1.0x their 20-bar average volume or more, as tall as
    the multiple; red on down days, green on up days, a reversal wick flips it (LW Red green, UW Green red), Doji none."""
    assert charts.volume_side(10, 10.2, 8.5, 9.7) == "green"          # red, long lower wick: LW Red counts green
    assert charts.volume_side(10, 10.1, 8, 8.2) == "red"            # plain red
    assert charts.volume_side(10, 12, 9.9, 10.4) == "red"           # small green body, long upper wick: UW Green counts red
    assert charts.volume_side(10, 11, 9.9, 10.9) == "green"
    assert charts.volume_side(10, 11, 9, 10.05) == ""               # Doji
    idx = pd.bdate_range("2025-01-01", periods=25)
    vol = np.full(25, 1e6)
    vol[-1], vol[-2] = 3e6, 0.5e6
    df = pd.DataFrame({"Open": 10.0, "High": 10.2, "Low": 8.5, "Close": 9.7, "Volume": vol}, index=idx)   # LW Red candles
    xs, ys, cols, hov = charts.volume_bars(df)
    assert idx[-2] not in xs and xs[-1] == idx[-1] and ys[-1] == 2.79 and cols[-1] == charts.UP and "reversal" in hov[-1]
    assert all(y >= 1.0 for y in ys)
    fig = charts.build_figure(df, "T", [], [], {}, False, 980)
    assert fig.data[0].type == "candlestick" and fig.data[1].type == "bar" and fig.data[1].yaxis == "y2"
    assert fig.layout.yaxis2.domain[1] < fig.layout.yaxis.domain[0]


def test_volume_pane_fixed_height_and_none_without_volume():
    """The volume pane stays about 130 px on a tall chart (a big mover) and is left out for an index with no volume."""
    v1, p1 = charts.vol_pane(980)
    v2, p2 = charts.vol_pane(2450)
    assert abs(v1 * 860 - 130) < 1 and abs(v2 * 2330 - 130) < 1 and p1 > v1 and p2 > v2
    idx = pd.bdate_range("2025-01-01", periods=30)
    df = pd.DataFrame({"Open": 10.0, "High": 11.0, "Low": 9.0, "Close": 10.5, "Volume": 0.0}, index=idx)
    fig = charts.build_figure(df, "T", [], [], {}, False, 980)
    assert fig.layout.yaxis.domain[0] == 0 and fig.layout.yaxis2.visible is False and fig.layout.xaxis.anchor == "y"


def test_short_zone_labels_with_full_label_on_hover():
    """Owner, 2026-12-20: short labels on the chart (the long ones wasted the right side), the full one in a light
    yellow hover, a little bigger."""
    assert charts.short_label(dict(type="Resistance", low=241.04, high=244.93)) == "Res 241.04–244.93"
    assert charts.short_label(dict(side="Demand", low=1, high=2, broken=True, breakout="")) == "Demand 1.00–2.00*"
    assert charts.short_label(dict(kind="supply", pattern="DBD", low=1, high=2, breakout="")) == "Txt supply DBD 1.00–2.00"
    idx = pd.bdate_range("2025-01-01", periods=30)
    df = pd.DataFrame({"Open": 10.0, "High": 11.0, "Low": 9.0, "Close": 10.5, "Volume": 1e6}, index=idx)
    z = [dict(type="Support", low=9.0, high=9.5, label="Support 9.00–9.50 (3x)")]
    fig = charts.build_figure(df, "T", z, [], {}, False, 980)
    a = fig.layout.annotations[0]
    assert a.text == "Sup 9.00–9.50" and a.hovertext == "Support 9.00–9.50 (3x)" and a.hoverlabel.bgcolor == charts.HOVER_BG
    assert a.hoverlabel.font.size > a.font.size and fig.layout.hoverlabel.bgcolor == charts.HOVER_BG


def test_double_click_steps():
    """Daily 6, 12, 18 months (owner, 2026-12-27), weekly 1, 2, 3 years (owner, 2026-12-23); the chart opens with the first one."""
    for weekly, months, x in ((False, (6, 12), pd.date_range("2025-06-24", "2026-12-23", freq="B")),
                              (True, (12, 24), pd.date_range("2023-12-25", "2026-12-21", freq="W-MON"))):
        full = [x[0] - pd.Timedelta(days=3), x[-1] + pd.Timedelta(days=12)]
        steps = charts.zoom_steps(x, full, weekly)
        assert len(steps) == len(months) + 1 and steps[-1] == full and all(s[1] == full[1] for s in steps)
        for s, m in zip(steps, months):
            assert 0 <= (s[0] - (x[-1] - pd.DateOffset(months=m))).days <= 7
    x = pd.date_range("2026-04-01", "2026-12-23", freq="B")        # listed 9 months ago: 6 months, then all
    assert len(charts.zoom_steps(x, [x[0], x[-1]], False)) == 2
    x = pd.date_range("2025-12-16", "2026-12-23", freq="B")        # just over a year: "12 months" is the whole chart already
    assert len(charts.zoom_steps(x, [x[0], x[-1]], False)) == 2
    assert charts.zoom_steps(x[-20:], [x[-20], x[-1]], False) == [[x[-20], x[-1]]]


def test_supertrend_flips_with_the_trend():
    idx = pd.date_range("2026-01-01", periods=80, freq="B")
    c = np.r_[np.linspace(100, 150, 40), np.linspace(150, 90, 40)]
    df = pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c}, index=idx)
    st = charts.supertrend(df)
    assert st["trend"].iloc[:10].isna().all()
    assert st["trend"].iloc[35] == 1 and st["supertrend"].iloc[35] < c[35]        # bull: line under price
    assert st["trend"].iloc[-1] == -1 and st["supertrend"].iloc[-1] > c[-1]       # bear: line over price


def test_a_zone_with_price_inside_is_solid_with_its_usual_label():
    """Owner, 2026-12-22: dashed (and '*') only once a close went all the way through; still inside: solid, same label."""
    z = dict(low=100.0, high=104.0, x0=pd.Timestamp("2026-01-02"), ign=False, wicks=3, tips=2, bases=1, sbars=0)
    inside = wb.classify([z], 101.0, 98.0, closes=[97.0, 98.0, 101.0])[0]
    through = wb.classify([z], 105.0, 101.0, closes=[98.0, 101.0, 105.0])[0]
    assert (inside["side"], inside["broken"]) == ("Supply", False) and charts.short_label(inside) == "Supply 100.00–104.00"
    assert (through["side"], through["broken"]) == ("Supply", True) and charts.short_label(through) == "Supply 100.00–104.00*"


def test_supply_demand_labels_have_their_own_space():
    """They covered the newest candles (owner, 2026-12-23)."""
    df = pd.DataFrame({c: 100.0 for c in ("Open", "High", "Low", "Close", "Volume")}, index=pd.date_range("2026-01-01", periods=60, freq="B"))
    zone = dict(side="Supply", low=6789.12, high=6801.22, x0=df.index[5], color="#D32F2F", label="Supply 6789.12-6801.22 (3x)")
    fig = charts.build_figure(df, "T", [], [zone], {}, False, 800)
    a = fig.layout.annotations[0]
    assert (a.xref, a.x, a.xanchor) == ("paper", 1, "left") and fig.layout.margin.r >= 5.5 * len(a.text)
    assert charts.build_figure(df, "T", [], [], {}, False, 800).layout.margin.r == charts.price_px(float(df["High"].max()))


def test_the_heading_names_match_the_steps():
    """"Daily (18 months)" follows the double click (owner, 2026-12-23)."""
    def names(x, weekly):
        steps = charts.zoom_steps(x, [x[0], x[-1]], weekly)
        got = charts.period_names(x, steps, weekly)
        assert len(got) == len(steps)
        return got
    assert names(pd.date_range("2025-06-24", "2026-12-23", freq="B"), False) == ["6 months", "12 months", "18 months"]
    assert names(pd.date_range("2023-12-25", "2026-12-21", freq="W-MON"), True) == ["1 year", "2 years", "3 years"]
    assert names(pd.date_range("2026-04-01", "2026-12-23", freq="B"), False) == ["6 months", "since Apr 1 '26"]
    assert names(pd.date_range("2026-11-16", "2026-12-21", freq="W-MON"), True) == ["since Nov 16 '26"]


def test_every_chart_opens_with_the_first_step():
    """6 months daily, 1 year weekly, prices fitted to them (owner, 2026-12-23); a young ticker opens with all its candles."""
    for weekly, x in ((False, pd.bdate_range("2025-06-24", "2026-12-23")), (True, pd.date_range("2023-12-25", "2026-12-21", freq="W-MON")),
                      (False, pd.bdate_range("2026-11-19", "2026-12-23"))):
        p = np.linspace(10, 100, len(x))
        df = pd.DataFrame({"Open": p, "High": p + 1, "Low": p - 1, "Close": p, "Volume": 1e6}, index=x)
        fig = charts.build_figure(df, "T", [], [], {}, weekly, 800)
        steps, rng = fig._levels_ranges["steps"], fig.layout.yaxis.range
        assert list(fig.layout.xaxis.range) == list(steps[0])
        seen = df[x >= steps[0][0]]
        assert rng[0] < seen["Low"].min() and rng[1] > seen["High"].max()
        assert rng[0] > seen["Low"].min() - 6 and (len(steps) == 1 or rng[0] > df["Low"].min())


def test_after_hours_line_and_its_label_inside_the_chart():
    """A dotted black line at the last after-hours price, bold "AH" on it, inside the chart (owner, 2026-12-23)."""
    from datetime import datetime, timezone
    x = pd.bdate_range("2025-06-24", "2026-12-23")
    p = np.full(len(x), 100.0)
    df = pd.DataFrame({"Open": p, "High": p + 1, "Low": p - 1, "Close": p, "Volume": 1e6}, index=x)
    ah = dict(price=130.0, at=datetime(2026, 12, 23, 22, 31, tzinfo=timezone.utc))
    plain, fig = (charts.build_figure(df, "T", [], [], {}, False, 800, ah=a) for a in (None, ah))
    line, label = fig.layout.shapes[-1], fig.layout.annotations[-1]
    assert (line.y0, line.y1, line.line.dash, line.line.color, line.xref) == (130.0, 130.0, "dot", "#000", "paper") and not plain.layout.shapes
    assert label.text == "<b>AH 130.00</b>" and 0.15 < label.x <= 0.9 and "+30.00%" in label.hovertext and "04:31 PM Central" in label.hovertext
    assert fig.layout.yaxis.range[1] > 130 > plain.layout.yaxis.range[1]             # a big move stays in view
    assert "AH = 130.0," in charts.chart_html(df, "T", [], [], {}, False, 800, ah=ah) and "AH = null," in charts.chart_html(df, "T", [], [], {}, False, 800)
    pm = charts.build_figure(df, "T", [], [], {}, False, 800, ah=dict(ah, kind="Pre")).layout.annotations[-1]        # premarket (owner, 2026-12-31)
    assert pm.text == "<b>Pre 130.00</b>" and pm.hovertext.startswith("Premarket 130.00 (+30.00% from the close)")
    based = charts.build_figure(df, "T", [], [], {}, False, 800, ah=dict(ah, kind="Pre", close=104.0)).layout.annotations[-1]
    assert "(+25.00% from the close)" in based.hovertext                             # the official close handed over, not the last candle
    last = df.iloc[-126:]
    assert charts.ah_spot(last.assign(High=[101.0] * 100 + [131.0] * 26), 130.0, 0.5) < 0.8   # not over the newest candles


def test_each_period_draws_its_own_zones():
    """Owner, 2026-12-27: a double click brings the zones of the period it shows; the after-hours line stays in all."""
    import json
    from datetime import datetime, timezone
    x = pd.bdate_range("2025-06-24", "2026-12-23")
    p = np.linspace(50, 100, len(x))
    df = pd.DataFrame({"Open": p, "High": p + 1, "Low": p - 1, "Close": p, "Volume": 1e6}, index=x)
    z = lambda lo: [dict(type="Support", low=lo, high=lo + 1, label="S")]
    wide = [dict(side="Supply", low=6789.12, high=6801.22, x0=x[5], color="#D32F2F", label="s")]
    more = [(z(70), [], []), (z(60), wide, [])]
    fig = charts.build_figure(df, "T", z(90), [], {}, False, 800, more=more, ah=dict(price=101.0, at=datetime(2026, 12, 23, 22, tzinfo=timezone.utc)))
    drawn = fig._levels_ranges["drawn"]
    assert [d["shapes"][0]["y0"] for d in drawn] == [90, 70, 60] and all(d["shapes"][-1]["y0"] == 101.0 for d in drawn)
    assert [pd.Timestamp(d["shapes"][0]["x0"]) >= s[0] for d, s in zip(drawn, fig._levels_ranges["steps"])] == [True] * 3    # a band starts with its period
    assert fig.layout.shapes[0].y0 == 90 and fig.layout.margin.r > charts.price_px(float(df["High"].max()))                # opens with the first; room for every period's labels
    page = charts.chart_html(df, "T", z(90), [], {}, False, 800, more=more)
    data = page.split("ZONES = ", 1)[1].split(", SHOWN = 0,", 1)[0]
    assert [d["shapes"][0]["y0"] for d in json.loads(data)] == [90, 70, 60]


def test_no_tag_inside_the_script():
    """st.html removes a script that has something like a tag in it, so the page had no charts with the AH line's <b> label (2026-12-27)."""
    import re
    from datetime import datetime, timezone
    x = pd.bdate_range("2025-06-24", "2026-12-23")
    df = pd.DataFrame({"Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.0, "Volume": 1e6}, index=x)
    ah = dict(price=101.5, at=datetime(2026, 12, 23, 22, tzinfo=timezone.utc))
    page = charts.chart_div(df, "T", [], [], {}, False, 800, ah=ah, more=[([], [], []), ([], [], [])])
    script = page.split("<script>", 1)[1].rsplit("</script>", 1)[0]
    assert "AH 101.50" in script and not re.search(r"<[/\w!]", script)


def test_right_margin_has_room_for_the_mouse_price():
    """The price at the line's right end never covers a candle, with 5-digit prices too (owner, 2026-12-30)."""
    assert charts.price_px(9.0) == charts.price_px(600.0) == 46          # "12.34x" in the volume pane needs as much as "600.00"
    assert charts.price_px(97000.0) >= 9 * 6.7                           # the axis goes a little over the highest price: "101850.00"
    assert charts.right_margin([], 600.0) == 46


def test_previous_day_and_trend_lines_come_before_the_ah_line():
    import intraday
    idx = pd.bdate_range("2026-06-01", periods=150)
    c = pd.Series([100 + i * 0.1 for i in range(150)], index=idx)
    df = pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c + 0.2, "Volume": 1e6}, index=idx)
    fig = charts.build_figure(df, "X Daily", [], [], {}, False, ah=dict(price=115.0, at=pd.Timestamp("2026-12-25 18:00", tz="America/New_York"), kind="AH"),
                              prev=intraday.previous_day(df), trends=[[dict(side="up", x0=100, y0=109.0, slope=0.1, touches=3, crossed=None), dict(side="up", x0=90, y0=109.0, slope=0.1, touches=2, crossed=2)], [dict(side="down", x0=5, y0=130.0, slope=-0.1, touches=2, crossed=None)]],
                              weekly_averages=[dict(name="W.EMA(9)", price=113.0, color="#7CC47F", near=True), dict(name="W.SMA(50)", price=80.0, color="#000000", near=False)])
    names = [a.text for a in fig.layout.annotations]
    assert [n.split()[0] for n in names[:3]] == ["W.EMA(9)", "W.SMA(50)", "PDH"] and [a.visible for a in fig.layout.annotations[:2]] == [True, False] and "AH" in names[-1] and fig.layout.shapes[-1].y0 == 115.0          # (_JS moves the last one)
    assert "0.996" in next(t for t in fig.data if t.name == "Trend up crossed").line.color and fig.layout.shapes[0].name == "W.EMA(9)"
    assert [(fig.data[i].name, k, fig.data[i].visible) for i, k in fig._levels_ranges["lines"]] == [("Trend up", 0, True), ("Trend up crossed", 0, True), ("Trend down", 1, False)]      # the next period's wait for its double click
    line = next(t for t in fig.data if t.name == "Trend up")
    assert list(line.y) == [109.0, 109.0 + 0.1 * 49] and pd.Timestamp(line.x[1]) == df.index[-1]


def test_weekly_zones_on_the_daily_chart():
    idx = pd.bdate_range("2026-06-01", periods=150)
    c = pd.Series([100 + i * 0.1 for i in range(150)], index=idx)
    df = pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c + 0.2, "Volume": 1e6}, index=idx)
    zone = lambda low, name: dict(low=low, high=low + 2, label=name, full="Weekly: " + name, color="#D32F2F", x0=pd.Timestamp("2025-01-06"))
    daily = dict(low=110.0, high=112.0, x0=idx[9], color="#D32F2F", label="Supply", side="Supply")
    fig = charts.build_figure(df, "X Daily", [], [daily], {}, False, ah=dict(price=115.0, at=pd.Timestamp("2026-12-25 18:00", tz="America/New_York"), kind="AH"),
                              weekly_zones=[zone(110.0, "W.Supply 110.00–112.00"), zone(50.0, "W.Support 50.00–52.00")])
    near, far = (next(a for a in fig.layout.annotations if a.text.startswith(n)) for n in ("W.Supply", "W.Support"))
    own = next(a for a in fig.layout.annotations if a.text.startswith("Supply"))
    assert near.y < 110.0 < own.y and far.text.endswith("\u2193") and far.y > 90                     # under the box, as the daily name is over it; the far one at the edge
    assert pd.Timestamp(fig.layout.shapes[1].x0) >= idx[0] and fig.layout.shapes[-1].y0 == 115.0 and "AH" in fig.layout.annotations[-1].text


def test_auto_refresh_brings_the_trend_lines():
    """Owner, 2027-01-01: a daily or weekly line the price crosses during the day begins to blink without Show charts."""
    import json
    idx = pd.bdate_range("2026-06-01", periods=150)
    c = pd.Series([100 + i * 0.1 for i in range(150)], index=idx)
    df = pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c + 0.2, "Volume": 1e6}, index=idx)
    line = dict(side="up", x0=100, y0=109.0, slope=0.1, touches=3, crossed=None)
    page = charts.chart_html(df, "X Daily", [], [], {}, False, trends=[[line]])
    same, crossed, off = (charts.live_update(df, {}, None, "X Daily", trends=t)["trends"] for t in ([[line]], [[dict(line, crossed=0)]], None))
    assert "TRENDS = JSON.stringify(" + json.dumps(same) + ")" in page                  # unchanged lines are the same text: nothing is redrawn
    assert crossed[0][0]["name"] == "Trend up crossed" and "0.996" in crossed[0][0]["line"]["color"] and off is None
    trimmed = charts.trend_traces(df.index[20:], [[dict(line, x0=80)]])                 # the chart may have been drawn from fewer candles
    assert json.dumps(trimmed) == json.dumps(same)
