"""The 5, 15 and 30-minute and 4-hour chart (owner, 2026-12-31): its candles, its lines and its drawing, all in this one file.

It knows nothing of the page it is on (no Streamlit, no other file of the levels app), so another app can use it: copy this file next
to pricefeed.py. Three steps:

    past, notes = history(ticker, symbol, token)              # finished days: keep them (they do not change)
    df = frame(ticker, past, today(ticker, symbol, token), minutes=15)      # 5, 15, 30 or 240; with EMA 9, EMA 21, SMA 50, SMA 200, VWAP and Supertrend(10, 4)
    html = chart_div(df, "NVDA", zones)                       # a piece of the page; live_update(df, "NVDA") for a refresh in place

The 4-hour chart goes further back: past = longer(ticker, past)[0] first (Yahoo's hourly candles; Tradier has none that old).

symbol: Tradier's spelling, None for what only Yahoo has. zones: any price bands, as dicts low, high, color and optionally label, full (its
hover), fill (a filled band, label inside at the left), dash, width, since (a date), blink; who found them does not matter here.
Candles come from Tradier, today's in real time; Yahoo's for a day Tradier lacks, when it does not answer, and for what it does not have. US stocks and indexes: regular
hours only. The candles are drawn one after the other, so nights, weekends and holidays leave no gap. Times shown are Central."""
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import pricefeed

NY, CENTRAL = pricefeed.NY, ZoneInfo("America/Chicago")
KINDS = {5: dict(head="5 min", title="5 minutes", days=(2, 5, 10), names=("2 days", "5 days", "10 days")),       # minutes of a candle: days, names: what a
         15: dict(head="15 min", title="15 minutes", days=(5, 10, 20), names=("5 days", "10 days", "20 days")),       # double click shows, the last is the whole chart
         30: dict(head="30 min", title="30 minutes", days=(10, 20), names=("10 days", "20 days")),
         240: dict(head="4 hour", title="4 hours", days=(21, 63, 126), names=("1 month", "3 months", "6 months"))}
FINE_DAYS = 25                                 # 5-minute candles kept: the 20 days shown and five more (Tradier has about 40 calendar days)
WARM_DAYS = 38                                 # with Yahoo's before them, for the SMA 200 of 15 and 30-minute candles (Yahoo has 5-minute ones for 60 calendar days)
LONG_DAYS = 126 + 104                          # for the 4-hour chart: 6 months and what its SMA 200 needs
ROUND_CLOCK = {240: (30, 91, 182)}             # the same months for what also trades at weekends (coins), counted in its days
FIELDS = list(pricefeed.FIELDS)
EMPTY = pd.DataFrame(columns=FIELDS, index=pd.DatetimeIndex([], tz=NY), dtype=float)
LINES = {"EMA(9)": "#81C784", "EMA(21)": "#9C4DCC", "SMA(50)": "#000000", "SMA(200)": "#64B5F6", "VWAP": "#FB8C00",
         "Supertrend bull": "#43A047", "Supertrend bear": "#B71C1C"}
UP, DOWN, GREEN, RED = "#26A69A", "#EF5350", "#2E9E4F", "#E04646"
VOL_BARS, VOL_MIN = 20, 1.0                    # volume bars under the candles, the daily chart's rules (charts.py): at this many times the average of 20 candles, the
VOLUME_WICK, SMALL_BODY, DOJI_BODY = 0.5, 0.3, 0.1      # candle itself the last of them; a reversal wick flips the color, a Doji has no bar (owner, 2027-01-01)
VOL_PX, VOL_GAP = 90, 8                        # the height of their pane and the gap over it, added to the chart's height
ORB_COLOR, PREV_COLOR = "#00838F", "#8D5524"   # the opening range (dark cyan), the previous day's high, low and close (brown) (owner, 2027-01-01)
TREND_SIDE, TREND_SPAN, TREND_CONNECT = 2, 10, 0.03      # trend_lines: a swing's candles on both sides, the least length, how near a tip or base is to the line, in ATR (its own, not supply / demand's)
TREND_RECENT = 2                               # lines that reach one of the so many newest swings go first, a three before an older four, but never a two before a three (owner, 2027-01-01)
TREND_POINTS = 4                               # a line through so many points or more goes before one through three, both recent or both older (owner, 2027-01-01)
TREND_KEEP = 5                                 # a line closed through stays, blinking, for so many candles after it (owner, 2027-01-01)
TREND_COLORS = {"up": "#1565C0", "down": "#D81B60"}      # rising: blue, falling: pink
HEAD = "Intraday"                              # the name live_update's answer goes by on the page (window.__lvLive)


# ------------------------------------------------------------------ candles
def us_hours(ticker: str, symbol: str | None) -> bool:
    """Whether the ticker trades (or is worked out) in New York's regular session: not futures, coins, foreign indexes."""
    return bool(symbol) or ticker in pricefeed.US_INDEXES


def sessions(now: datetime | None = None, count: int = 10) -> list[date]:
    """The last trading days that have a regular session so far: today from its 9:30 open on."""
    now = now or datetime.now(NY)
    days = pricefeed.sessions(now.date() - timedelta(days=count * 2 + 10), now.date())[0]
    if days and days[-1] == now.date() and (now.hour, now.minute) < (9, 30):
        days = days[:-1]
    return days[-count:]


def moving(now: datetime | None = None) -> bool:
    """Whether a new candle can come: from the open until two minutes after the close."""
    now = now or datetime.now(NY)
    return sessions(now, 1) == [now.date()] and now <= pricefeed.session_close(now.date()) + timedelta(minutes=2)


def _regular(df: pd.DataFrame) -> pd.DataFrame:
    """Only the candles of the regular session (a short day ends early)."""
    keep = [(t.hour, t.minute) >= (9, 30) and t < pricefeed.session_close(t.date()) for t in df.index]
    return df[keep]


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df[[c for c in df.columns if c in FIELDS + ["Vwap"]]].astype(float).dropna(subset=FIELDS[:4])
    return df[(df[FIELDS[:4]] > 0).all(axis=1)].fillna({"Volume": 0.0}).loc[lambda d: ~d.index.duplicated(keep="last")].sort_index()


def yahoo(ticker: str, period: str | None, interval: str = "5m", first: date | None = None, last: date | None = None) -> pd.DataFrame:
    import yfinance as yf
    df = yf.Ticker(ticker).history(**(dict(period=period) if period else dict(start=first, end=last + timedelta(days=1))), interval=interval, auto_adjust=False, actions=False)
    return _clean(df.tz_convert(NY)) if len(df) else EMPTY


def tradier(symbol: str, first: date, last: date, token: str) -> pd.DataFrame:
    """The regular-session candles of those days, in one request (Tradier keeps about 40 days); the forming one too, in real time.
    Vwap: each candle's own volume-weighted price (none for an index)."""
    text = pricefeed._get(pricefeed.TRADIER_HOST + "/v1/markets/timesales",
                          {"symbol": symbol, "interval": "5min", "start": f"{first} 09:30", "end": f"{last} 16:00", "session_filter": "open"},
                          {"Authorization": f"Bearer {token}", "Accept": "application/json"}, timeout=10)[0]
    rows = (json.loads(text).get("series") or {}).get("data") or []
    rows = rows if isinstance(rows, list) else [rows]
    df = pd.DataFrame([{k: r.get(k.lower()) for k in FIELDS + ["Vwap"]} for r in rows], columns=FIELDS + ["Vwap"],
                      index=pd.DatetimeIndex([r["time"] for r in rows]).tz_localize(NY))
    return _regular(_clean(df))                                   # (an index has a few still candles after the close)


def history(ticker: str, symbol: str | None, token: str | None, now: datetime | None = None) -> tuple[pd.DataFrame, list[str]]:
    """(the finished days' candles: FINE_DAYS, and Yahoo's up to WARM_DAYS before them for the averages; what the page should say). Tradier's, as Yahoo's
    5-minute volumes are now and then far off (NVDA 12/30/2026: 81 million in one candle), which bends the VWAP. Every trading day is
    checked: one Tradier lacks comes from Yahoo. Raises when there is nothing at all."""
    now = now or datetime.now(NY)
    regular, notes = us_hours(ticker, symbol), []
    days = [d for d in sessions(now, FINE_DAYS) if d < now.date()] if regular else []
    df = EMPTY
    if symbol and token and days:
        try:
            df = tradier(symbol, days[0], days[-1], token)
        except Exception:  # noqa: BLE001                         # Yahoo then
            pass
    size = lambda d: (pricefeed.session_close(d) - datetime(d.year, d.month, d.day, 9, 30, tzinfo=NY)) // timedelta(minutes=5)
    count = lambda x: x.groupby(x.index.date).size().to_dict() if len(x) else {}
    have, more = count(df), None
    short = [d for d in days if have.get(d, 0) < 0.9 * size(d)]      # missing, or with holes (a stock that seldom trades has them too)
    if not regular or short:
        try:
            more = yahoo(ticker, "59d")
        except Exception:  # noqa: BLE001
            if df.empty:
                raise
            more = EMPTY                                           # what Tradier has is drawn
        if regular:
            more = _regular(more)
            there = count(more)
            take = {d for d in short if there.get(d, 0) > 1.1 * have.get(d, 0)}
            first = min([*have, *there], default=now.date())          # (nothing is missing before a new listing's first day)
            notes += [f"Intraday: nobody has {d:%m/%d}, it is left out" for d in short if d > first and not have.get(d) and d not in take]
            if df.empty and symbol and token:
                notes.append("Intraday: Tradier did not answer, the finished days are Yahoo's (Show charts asks again)")
            else:
                notes += [f"Intraday: {d:%m/%d} is not {'whole ' if have.get(d) else ''}at Tradier, from Yahoo" for d in short if d in take and symbol and token]
            df, fill = df[~pd.Index(df.index.date).isin(take)], more[pd.Index(more.index.date).isin(take)]
        else:
            fill = more[more.index.date < now.date()]
        df = pd.concat([d for d in (df, fill) if len(d)] or [EMPTY]).sort_index()
    if regular and len(df):                                      # days before those, only for the averages (and the 4-hour chart)
        try:
            more = _regular(yahoo(ticker, "59d")) if more is None else more
            first, there = min(df.index.date), count(more)
            older = [d for d in sessions(now, WARM_DAYS) if d < first and there.get(d, 0) >= 0.6 * size(d)]
            df = pd.concat([d for d in (more[pd.Index(more.index.date).isin(older)], df) if len(d)])
        except Exception:  # noqa: BLE001                         # the long averages begin later then
            pass
    if df.empty:
        raise ValueError(f"no intraday candles for {ticker}")
    return df, notes


def longer(ticker: str, past: pd.DataFrame, regular: bool = True, now: datetime | None = None) -> tuple[pd.DataFrame, list[str]]:
    """(LONG_DAYS finished days for the 4-hour chart, notes): history's, and before them Yahoo's hourly candles. Every trading day is checked."""
    now = now or datetime.now(NY)
    first = min(past.index.date)
    try:
        more = yahoo(ticker, "1y", "60m")
    except Exception as exc:  # noqa: BLE001
        return past, [f"4 hour: only from {first:%m/%d} on, Yahoo's hourly candles failed ({type(exc).__name__}); Show charts asks again"]
    more = _regular(more) if regular else more
    more = more[more.index.date < first]
    if regular:
        days = [d for d in sessions(now, LONG_DAYS) if d < first]
        size = lambda d: -(-(pricefeed.session_close(d) - datetime(d.year, d.month, d.day, 9, 30, tzinfo=NY)) // timedelta(hours=1))
        count = more.groupby(more.index.date).size().to_dict() if len(more) else {}
        short = [d for d in days if count.get(d, 0) < size(d)]
        if short:                                                 # its long answers now and then lack days it has: asked for these alone
            try:
                again = _regular(yahoo(ticker, None, "60m", short[0], short[-1]))
                better = {d for d, n in (again.groupby(again.index.date).size().items() if len(again) else ()) if d in short and n > count.get(d, 0)}
                more = pd.concat([d for d in (more[~pd.Index(more.index.date).isin(better)], again[pd.Index(again.index.date).isin(better)]) if len(d)] or [EMPTY]).sort_index()
            except Exception:  # noqa: BLE001                     # the first answer then, its gaps are told
                pass
            count = more.groupby(more.index.date).size().to_dict() if len(more) else {}
        there = {d for d in days if count.get(d, 0) >= 0.6 * size(d)}      # (a few of a day's hours are no day: its daily bar is right)
        have = there | set(past.index.date)
        gone = [d for d in sessions(now, LONG_DAYS) if min(have) < d < max(have) and d not in have]
        more = more[pd.Index(more.index.date).isin(there)]
        notes = [f"4 hour: no whole hourly candles for {', '.join(f'{d:%m/%d}' for d in gone[:5])}{' and more' if len(gone) > 5 else ''}, one candle for the whole day there"] if gone else []
    else:
        more, notes = more[more.index.date >= now.date() - timedelta(days=ROUND_CLOCK[240][-1] + 90)], []
    return pd.concat([d for d in (more, past) if len(d)]).sort_index(), notes


def bars(df: pd.DataFrame, minutes: int, regular: bool = True) -> pd.DataFrame:
    """Shorter candles joined into ones of so many minutes, counted from the 9:30 open (from midnight for what trades round the clock),
    never across two days: 4 hours give 9:30 to 1:30 and 1:30 to the close."""
    if df.empty or minutes == 5:
        return df
    start = df.index.normalize() + (pd.Timedelta(hours=9, minutes=30) if regular else pd.Timedelta(0))
    at = start + ((df.index - start) // pd.Timedelta(minutes=minutes)) * pd.Timedelta(minutes=minutes)
    g = df.groupby(at)
    out = g.agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
    if "Vwap" in df:
        own = df["Vwap"].where(df["Vwap"] > 0).fillna((df["High"] + df["Low"] + df["Close"]) / 3)
        out["Vwap"] = (own * df["Volume"]).groupby(at).sum() / out["Volume"].where(out["Volume"] > 0)
    return out


def today(ticker: str, symbol: str | None, token: str | None, now: datetime | None = None) -> pd.DataFrame:
    """Today's candles so far: Tradier's, else Yahoo's; none before the open or on a day without a session."""
    now = now or datetime.now(NY)
    regular = us_hours(ticker, symbol)
    if regular and sessions(now, 1) != [now.date()]:
        return EMPTY
    if symbol and token:
        try:
            df = tradier(symbol, now.date(), now.date(), token)
            if len(df):
                return df
        except Exception:  # noqa: BLE001                     # Yahoo then
            pass
    df = yahoo(ticker, "5d")                                   # (one day alone is sometimes refused)
    df = df[[t.date() == now.date() for t in df.index]]
    return _regular(df) if regular else df


def vwap(df: pd.DataFrame) -> pd.Series:
    """The volume-weighted average price, from each day's first candle on: of each candle's own Vwap, or without one its (high + low + close) / 3."""
    day, typical = df.index.date, (df["High"] + df["Low"] + df["Close"]) / 3
    if "Vwap" in df:
        typical = df["Vwap"].where(df["Vwap"] > 0).fillna(typical)
    volume = df["Volume"].groupby(day).cumsum()
    return (typical * df["Volume"]).groupby(day).cumsum() / volume.where(volume > 0)


def as_daily(df: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    """Finished days on the daily bars' scale. Those are net of later dividends and splits, 5-minute candles are not (SPY before its
    12/18/2026 dividend: 0.33% too high for the daily zones). Each day's factor is what most of its open, high, low and close say; a day
    where they disagree takes the next day's. No candle goes past its day's high or low (Yahoo's older ones have false spikes: NVDA 11/10/2026, 2.3%)."""
    if df.empty:
        return df
    g = df.groupby(df.index.date).agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"})
    bars = daily[FIELDS[:4]].set_axis([pd.Timestamp(t).date() for t in daily.index])
    bars, factor, by = bars[~bars.index.duplicated(keep="last")], 1.0, {}
    for d in reversed(g.index):
        if d in bars.index:
            low, high = sorted(v for v in (bars.loc[d] / g.loc[d]))[1:3]
            if high - low <= 0.0005 * high:                       # (False for a blank too)
                factor = (low + high) / 2 if abs((low + high) / 2 - 1) > 0.0005 else 1.0
        by[d] = factor
    f = pd.Series([by[d] for d in df.index.date], index=df.index)
    prices = [c for c in FIELDS[:4] + ["Vwap"] if c in df]
    top, floor = (pd.Series(df.index.date, index=df.index).map(bars[c]) for c in ("High", "Low"))
    return df.assign(**{c: (df[c] * f).clip(floor, top) if c != "Vwap" else df[c] * f for c in prices}, Volume=df["Volume"].where((f - 1).abs() < 0.1, df["Volume"] / f))      # (a split changes the volumes)


def supertrend(df: pd.DataFrame, period: int = 10, multiplier: float = 4.0) -> pd.DataFrame:
    """TradingView's Supertrend (ATR = RMA of the true range), the same as the daily chart's (charts.py, stdist's core.supertrend): columns supertrend and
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


def volume_side(o: float, h: float, l: float, c: float) -> str:
    """'green', 'red' or '' (a Doji) for a candle's volume bar, the same rule as the daily chart's (charts.volume_side): a red candle with a lower wick of half
    its range counts green, a small-body green one with such an upper wick red."""
    rng = h - l
    if not rng > 0 or abs(c - o) / rng <= DOJI_BODY:
        return ""
    if c < o:
        return "green" if (c - l) / rng >= VOLUME_WICK else "red"
    return "red" if (h - c) / rng >= VOLUME_WICK and (c - o) / rng <= SMALL_BODY else "green"


def previous_day(daily: pd.DataFrame, before: date | None = None) -> dict | None:
    """The newest daily candle dated before that day: dict day, high, low, close. Without one: before today (New York), so on a day without a session, or ahead of the
    open, the last one there was."""
    today_ = before or datetime.now(NY).date()
    done = daily[np.array([pd.Timestamp(t).date() < today_ for t in daily.index], dtype=bool)].dropna(subset=["High", "Low", "Close"])
    if done.empty:
        return None
    row = done.iloc[-1]
    return dict(day=pd.Timestamp(done.index[-1]).date(), **{k.lower(): float(row[k]) for k in ("High", "Low", "Close")})


def trend_lines(df: pd.DataFrame, keep: int = TREND_KEEP, connect: float = TREND_CONNECT, first: int = 0) -> list[dict]:
    """The chart's trend lines (owner, 2027-01-01): the best rising one under the price and the best falling one over it, as they stand now (_best_lines), and every
    one a candle closed through up to keep candles ago. connect: how near to the line a candle's tip or base must be to count, in ATR (14) of the finished candles; its
    own setting, not the supply / demand Connect box (owner, 2027-01-01). first: the first candle on screen, lines come from it on (owner, 2027-01-01: found again for each period a double click shows). Dicts: side, x0 (candle number), y0, slope (per candle), touches, crossed: how many candles ago
    the close went through it (0: the newest candle, None: it stands)."""
    done, out = df.iloc[:-1], []
    before = done["Close"].shift()
    near = connect * float(pd.concat([done["High"] - done["Low"], (done["High"] - before).abs(), (done["Low"] - before).abs()], axis=1).max(axis=1).tail(14).mean()) if len(done) else 0.0
    if not near > 0:
        return out
    for ago in range(min(keep, len(df) - 1) + 1):                  # what the chart showed then, when that candle was the newest
        for line in _best_lines(df.iloc[:len(df) - ago], near, first):
            last = len(df) - 1 - ago
            at, close = line["y0"] + line["slope"] * (last - line["x0"]), float(df["Close"].iloc[last])
            through = close < at - near if line["side"] == "up" else close > at + near
            if through or not ago:
                out.append(dict(line, crossed=ago if through else None))
    earlier = {}                                                    # crossed ones of one side from the same swing, by its tip and by its base: the first to be crossed stands for them
    for line in out:
        if line["crossed"] is not None:
            earlier[line["side"], line["x0"]] = line
    return [line for line in out if line["crossed"] is None or earlier[line["side"], line["x0"]] is line]


def _best_lines(df: pd.DataFrame, near: float, skip: int = 0) -> list[dict]:
    """At most one rising line under the price through swing lows, and one falling line over it through swing highs. A swing is the lowest low / highest high of
    TREND_SIDE candles on both sides, from candle number skip on; near the right end as many as there are, so that the newest highs and lows are in.
    A line is made by two swings with TREND_SIDE finished candles after them; a newer one, the newest candle too, counts as a point when it fits such a line, but never makes one. The line joins the tips and bases (body ends)
    of swing candles, in any mix, from any swing on, not only the highest or lowest. Owner, 2027-01-01: any line through three or more
    (within near of it) before any through two; of these first those that reach one of the TREND_RECENT newest swings (a recent three before an older four), then TREND_POINTS (four) or more before three. First and last
    TREND_SPAN candles apart at least; from the first on no finished candle closed beyond it. Of several, one that no wick went through either, then the nearest to the price."""
    df, out = df.iloc[skip:], []
    n = len(df) - 1                                                 # the finished candles; n is the newest one's number
    if n < 2 * TREND_SIDE + TREND_SPAN:
        return out
    for side, column, sign in (("up", "Low", 1), ("down", "High", -1)):           # sign: the falling line is the rising one upside down
        tips, ends = sign * df[column].to_numpy(float), sign * df["Close"].to_numpy(float)
        bases, closes = np.minimum(ends, sign * df["Open"].to_numpy(float)), ends[:n]
        swings = np.array([i for i in range(TREND_SIDE, n + 1) if tips[i] <= tips[i - TREND_SIDE:i + TREND_SIDE + 1].min() and tips[i] < tips[i - 1]], dtype=int)
        made = swings[swings < n - TREND_SIDE]
        recent, best = made[-TREND_RECENT:].min(initial=n + 1), None
        for i in made:
            later = np.arange(1, n - i)
            for start in {tips[i], bases[i]}:
                steepest = np.nanmin((closes[i + 1:] + near - start) / later)          # steeper, and a finished candle closed beyond the line
                unbroken = np.nanmin((tips[i + 1:n] + near - start) / later)           # steeper, and a wick went through it
                on = swings[swings >= i]
                for j in made[made >= i + TREND_SPAN]:
                    for end in {tips[j], bases[j]}:
                        slope = (end - start) / (j - i)
                        if not 0 < slope <= steepest:
                            continue
                        at = start + slope * (on - i)
                        hit = on[(np.abs(tips[on] - at) <= near) | (np.abs(bases[on] - at) <= near)]
                        # the highest under the price is the nearest
                        rank = (len(hit) > 2, bool(hit[-1] >= recent), min(len(hit), TREND_POINTS), bool(slope <= unbroken and tips[i] >= start - near), start + slope * (n - 1 - i), len(hit))
                        if best is None or rank > best[0]:
                            best = (rank, dict(side=side, x0=int(i) + skip, y0=round(float(sign * start), 4), slope=float(sign * slope), touches=len(hit)))
        if best:
            out.append(best[1])
    return out


def day_levels(df: pd.DataFrame, prev: dict | None, regular: bool = True) -> list[dict]:
    """Lines over the chart's newest day (owner, 2027-01-01), as marks with the candle they begin at (start): the opening range, high and low of the day's first
    candle of this chart, once that candle is done (regular hours only); and prev (previous_day): the high, low and close of the last session before
    today, as on the daily chart (owner, 2027-01-01). Ahead of the open and without a session that is the chart's newest day itself: then from its last candle on, not over its own candles."""
    days = df.index.date
    first = int((days == days[-1]).argmax())
    out = []
    if regular and len(df) > first + 1 and (df.index[first].hour, df.index[first].minute) == (9, 30):
        out += [dict(name=f"ORB {k[0]}", price=round(float(df[k].iloc[first]), 4), color=ORB_COLOR, start=first, dash="solid",
                     full=f"Opening range {k.lower()}, the first candle of {days[-1]:%m/%d}") for k in ("High", "Low")]
    if prev:
        start = first if prev["day"] < days[-1] else len(df) - 1
        out += [dict(name=f"PD{k[0].upper()}", price=round(prev[k], 4), color=PREV_COLOR, start=start, dash="dash", full=f"Previous day's {k} ({prev['day']:%m/%d})") for k in ("high", "low", "close")]
    return out


def frame(ticker: str, past: pd.DataFrame, now_day: pd.DataFrame, daily: pd.DataFrame | None = None, minutes: int = 5, regular: bool = True, today_: date | None = None) -> pd.DataFrame:
    """The chart's candles of so many minutes (one of KINDS), the days that chart has, with a column for each of LINES (worked out over all candles given) and Before, the
    close of the day before. daily: the daily bars (Open, High, Low, Close by date), for the official closes and their scale (as_daily);
    without them that day's last candle and the prices as they were. attrs["base"]: how many candles
    come before now_day's; "minutes"; "days": what a double click shows; "marks": day_levels; "trends": trend_lines of each view a double click shows. today_: New York's date, for previous_day (None: now). VolAvg: the average volume of 20 candles, none
    for an index or a coin (as VWAP)."""
    if daily is not None and regular:                             # (round the clock, a daily bar is another 24 hours)
        past = as_daily(past, daily)
        if minutes >= 240 and len(past):                          # a day no hourly source has: its daily bar as one candle, not a hole
            have, at = set(past.index.date), [pd.Timestamp(t).date() for t in daily.index]
            gone = [min(have) < d < max(have) and d not in have for d in at]
            if any(gone):
                lone = daily.loc[gone, FIELDS].set_axis(pd.DatetimeIndex([f"{d} 09:30" for d, g in zip(at, gone) if g]).tz_localize(NY))
                past = pd.concat([past, lone]).sort_index()
    closes = None if daily is None else daily["Close"]
    past, now_day, show = bars(past, minutes, regular), bars(now_day, minutes, regular), KINDS[minutes]["days"] if regular else ROUND_CLOCK.get(minutes, KINDS[minutes]["days"])
    df = pd.concat([d for d in (past, now_day) if len(d)])
    c, days = df["Close"], pd.Series(df.index.date, index=df.index)
    own_volume = not (ticker.startswith("^") or ticker.endswith("-USD"))      # (an index has none, Yahoo's for coins jumps about)
    df = df.assign(**{"EMA(9)": c.ewm(span=9, adjust=False).mean(), "EMA(21)": c.ewm(span=21, adjust=False).mean(), "SMA(50)": c.rolling(50).mean(), "SMA(200)": c.rolling(200).mean(),
                      "VWAP": vwap(df) if own_volume and minutes < 240 else float("nan"),      # (with two candles a day it says nothing)
                      "VolAvg": df["Volume"].rolling(VOL_BARS).mean() if own_volume else float("nan")})
    trend = supertrend(df)
    df = df.assign(**{f"Supertrend {side}": trend["supertrend"].where(trend["trend"] == n) for side, n in (("bull", 1), ("bear", -1))})
    last = c.groupby(df.index.date).last()
    official = {} if closes is None else {pd.Timestamp(d).date(): float(v) for d, v in closes.items() if v == v}
    order = list(last.index)
    before = {d: official.get(p, float(last[p])) for p, d in zip(order, order[1:])}
    df["Before"] = days.map(before).astype(float)
    df = df[days.isin(order[-show[-1]:])]
    begins = [i for i, d in enumerate(df.index.date) if i == 0 or d != df.index[i - 1].date()]
    views = [begins[-k] for k in show if k < len(begins)] + [0]          # the first candle of each, as steps() in _JS
    df.attrs = {"base": len(df) - len(now_day), "minutes": minutes, "days": show, "trends": [trend_lines(df, first=i) for i in views], "marks": day_levels(df, None if daily is None else previous_day(daily, today_), regular)}
    return df


# ------------------------------------------------------------------ drawing
def _hover(row, t) -> str:
    """OHL, then the close with its change from the day before's close, then relative volume (as on the
    daily chart), volume and Central time."""
    lines = [f"OHL: {row.Open:,.2f}, {row.High:,.2f}, {row.Low:,.2f}", f"C: {row.Close:,.2f}"]
    if row.Before == row.Before and row.Before:
        pct = (row.Close / row.Before - 1) * 100
        color, arrow = (GREEN, "▲") if pct > 0 else (RED, "▼") if pct < 0 else ("#222", "")
        lines[1] += f" <span style='color:{color}'>{arrow} {pct:+.2f}%</span> on the day"
    share = f"Rel Vol: {row.Volume / row.VolAvg:.2f}x; " if row.Volume > 0 and row.VolAvg > 0 else ""
    volume = f"Vol: {row.Volume / 1e6:,.2f}M; " if row.Volume >= 1e6 else f"Vol: {row.Volume:,.0f}; " if row.Volume > 0 else ""
    return "<br>".join(lines + [f"{share}{volume}{t:%d/%m/%y} {f'{t:%I:%M %p}'.lstrip('0')}"])


def _volume(row) -> tuple:
    """(height, color, hover) of a candle's volume bar, blanks when it has none."""
    share = row.Volume / row.VolAvg if row.Volume > 0 and row.VolAvg > 0 else 0.0
    side = volume_side(row.Open, row.High, row.Low, row.Close) if share >= VOL_MIN else ""
    if not side:
        return None, UP, ""
    flipped = f" (reversal wick: counted {side})" if (side == "green") != (row.Close >= row.Open) else ""
    return round(share, 2), UP if side == "green" else DOWN, f"{share:.2f}x volume{flipped}"


def _series(df: pd.DataFrame) -> dict:
    """The candles as the page's script holds them."""
    at = df.index.tz_convert(CENTRAL)
    num = lambda s: [None if v != v else round(float(v), 4) for v in s]
    bars_ = [_volume(r) for r in df.itertuples()]
    return {**{k[0].lower(): num(df[k]) for k in FIELDS[:4]}, "text": [_hover(r, t) for r, t in zip(df.itertuples(), at)],
            "day": [f"{t:%b} {t.day}" for t in df.index], "min": [t.hour * 60 + t.minute for t in at], "lines": {k: num(df[k]) for k in LINES},
            "vy": [b[0] for b in bars_], "vc": [b[1] for b in bars_], "vt": [b[2] for b in bars_]}


def _json(x) -> str:
    return json.dumps(x).replace("<", "\\u003c")            # st.html drops a script that holds a tag


def _key(df: pd.DataFrame, name: str) -> str:
    return f"{name} {KINDS[df.attrs['minutes']]['head']}"


def live_update(df: pd.DataFrame, name: str, marks: list[dict] | None = None) -> dict:
    """What a refresh sends to the chart on the page: today's candles, and the marks where they are now. name: as given to chart_div. The page: window.__lvLive[HEAD](answer);
    False when the chart is another ticker's or kind, or began on another day."""
    base = df.attrs["base"]
    return {"key": _key(df, name), "base": base, "first": df.index[0].isoformat(), "marks": (marks or []) + df.attrs["marks"], "trends": df.attrs["trends"], **_series(df.iloc[base:])}


def chart_div(df: pd.DataFrame, name: str, zones: list[dict], height: int = 560, heading: str | None = None, lib_url: str | None = None,
              dom_id: str = "chart-intraday", marks: list[dict] | None = None) -> str:
    """The chart as a piece of the page (st.html with JavaScript, or any page). name: the ticker. heading: the CSS selector of an element whose text says the
    period shown. plotly.js loads once, shared with the other charts of the page (lib_url: another copy, for tests).
    zones: the levels to show, dicts low, high, color, label, full (its hover), fill, dash, blink, width. marks: price levels, dicts name, price,
    color (without one: green while the newest price is over it, red under it). Both stand in a strip right of the candles, a mark as a
    filled tag (start: the candle it begins at, then a line from there; else light dots over the newest candles); df's own day_levels are added to them. height: of the price part,
    the volume bars come under it. One outside the prices on screen has its tag at that edge, with an arrow (a zone out there does not show)."""
    from plotly.offline import get_plotlyjs_version
    kind = KINDS[df.attrs["minutes"]]
    marks = (marks or []) + df.attrs["marks"]
    room = VOL_PX + VOL_GAP if bool((df["VolAvg"] > 0).any()) else 0
    bands = [{**{k: z.get(k) for k in ("low", "high", "color", "label", "full", "fill", "dash", "blink", "width")}} for z in zones]
    names = [round(len(z["label"] or "") * 5.7) + 12 for z in bands] + [round(len(f"{m['name']} {m['price']:.2f} ^") * 6.9) + 28 for m in marks + [dict(name="ORB H", price=float(df["High"].max()))]]      # (a refresh may bring a longer name)
    right = STRIP + 12 + max([46] + names)
    run = _JS % dict(id=json.dumps(dom_id), key=_json(_key(df, name)), base=df.attrs["base"], first=json.dumps(df.index[0].isoformat()), series=_json(_series(df)),
                     zones=_json(bands), marks=_json(marks), trends=_json(df.attrs["trends"]), trendcolors=_json(TREND_COLORS), days=json.dumps(df.attrs["days"]), names=json.dumps(kind["names"]), title=json.dumps(kind["title"]), minutes=df.attrs["minutes"], colors=json.dumps(LINES), up=json.dumps(UP), down=json.dumps(DOWN),
                     height=int(height), total=int(height) + room, room=room, gap=VOL_GAP, right=right, strip=STRIP, head=json.dumps(HEAD), heading=json.dumps(heading))
    cdn = lib_url or f"https://cdn.plot.ly/plotly-{get_plotlyjs_version()}.min.js"
    loader = ("(function(){ function run(){ " + run + " }\n"
              "  if (window.Plotly) { run(); return; }\n"
              "  var q = window.__lvPlotlyWait = window.__lvPlotlyWait || []; q.push(run);\n"
              "  if (document.getElementById('lv-plotly-js')) return;\n"
              "  var s = document.createElement('script'); s.id = 'lv-plotly-js'; s.src = " + json.dumps(cdn) + ";\n"
              "  s.onload = function(){ (window.__lvPlotlyWait || []).splice(0).forEach(function(f){ f(); }); };\n"
              "  document.head.appendChild(s); })();")
    return f"<div style='position:relative'><div id='{dom_id}' style='height:{int(height) + room}px;width:100%'></div></div><script>{loader}</script>"


STRIP = 60                                      # pixels right of the candles for the short lines of the daily levels (owner, 2026-12-31)
_JS = r"""
  var gd = document.getElementById(%(id)s), S = %(series)s, BASE = %(base)s, FIRST = %(first)s, KEY = %(key)s, ZONES = %(zones)s, MARKS = %(marks)s, TRENDS = %(trends)s, TCOLORS = %(trendcolors)s;
  var DAYS = %(days)s, NAMES = %(names)s, MIN = %(minutes)s, COLORS = %(colors)s, PAD = 3, VIEW = 0, busy = false, ROOM = %(room)s, PLOT = %(total)s - 120;      // ROOM: the volume pane with its gap, in pixels
  if (!gd) return;
  var STRIP = gd.clientWidth && gd.clientWidth < 700 ? 16 : %(strip)s, LEAD = 12, RIGHT = %(right)s - %(strip)s + STRIP, REACH = STRIP < 60 ? 40 : 120;      // a phone: more room for the candles
  function N(){ return S.c.length; }
  function starts(){ var out = []; S.day.forEach(function(d, i){ if (d !== S.day[i - 1]) out.push(i); }); return out; }
  function end(){ return N() - 1 + PAD; }
  // the views a double click goes through: [left edge, name]; the right edge is always end()
  function steps(){
    var st = starts(), out = [];
    DAYS.forEach(function(k, n){ if (k < st.length) out.push([st[st.length - k] - 0.7, NAMES[n]]); });
    out.push([-0.7, st.length === DAYS[DAYS.length - 1] ? NAMES[NAMES.length - 1] : st.length + (st.length === 1 ? " day" : " days")]); return out;
  }
  function fitY(a, b){
    var lo = Infinity, hi = -Infinity;
    for (var i = Math.max(0, Math.ceil(a)); i <= Math.min(N() - 1, b); i++) { lo = Math.min(lo, S.l[i]); hi = Math.max(hi, S.h[i]); }
    if (!isFinite(lo)) return fitY(-1, N());
    var pad = (hi - lo || hi * 0.002) * 0.05; return [lo - pad, hi + pad];
  }
  function volY(a, b){                                            // the volume bars in view, from 2x to 5x: a bad print or the open would flatten the others (the hover has its number)
    var top = 2; for (var i = Math.max(0, Math.ceil(a)); i <= Math.min(N() - 1, b); i++) top = Math.max(top, S.vy[i] || 0);
    return [0, Math.min(top, 5) * 1.08];
  }
  function clock(m){ return ((m / 60 | 0) + 11) %% 12 + 1 + ":" + ("0" + m %% 60).slice(-2); }
  function wide(){ return Math.max(100, (gd.clientWidth || 1200) - 60 - RIGHT); }
  // the axis: days, or with few days in view Central times, the day under its first candle
  function ticks(a, b){
    var from = Math.max(0, Math.ceil(a)), to = Math.min(N() - 1, Math.floor(b)), st = starts().filter(function(i){ return i >= from && i <= to; }), vals = [], text = [];
    if (MIN >= 240 || st.length > 3 || (to - from) * MIN > 1500 || (st.length > 2 && (to - from) * MIN > 1000)) {
      var left = Infinity; st = st.reverse().filter(function(i){ if ((left - i) * wide() / (b - a) < 48) return false; left = i; return true; }).reverse();      // (a day too close to the next one, after a short day or in a narrow window, has no name)
      return {"xaxis.tickvals": st, "xaxis.ticktext": st.map(function(i){ return S.day[i]; })};
    }
    var every = [5, 10, 15, 30, 60, 120].find(function(m){ return m >= MIN && (to - from) * MIN / m <= Math.min(16, wide() / 55); }) || 240;
    for (var i = from; i <= to; i++) {
      var first = st.indexOf(i) >= 0;
      if (first || (S.min[i] %% every === 0 && !st.some(function(s){ return i > s && (i - s) * MIN < every * 0.6; }))) { vals.push(i); text.push(clock(S.min[i]) + (first || !vals[1] ? "\u003cbr>" + S.day[i] : "")); }
    }
    return {"xaxis.tickvals": vals, "xaxis.ticktext": text};
  }
  // the daily chart's levels stand in a strip right of the candles, only light dots reach back over the newest ones: a short line or box at the level, then its
  // name; names that would meet go apart, a thin line leads from each to its level
  function short(kind, y, more){ return Object.assign({xref: "paper", xsizemode: "pixel", xanchor: 1, yref: "y"}, kind, y, more); }
  function tone(m){ return m.color ? m.color : S.c[N() - 1] >= m.price ? COLORS["Supertrend bull"] : COLORS["Supertrend bear"]; }
  function ink(c){ return 0.3 * parseInt(c.slice(1, 3), 16) + 0.59 * parseInt(c.slice(3, 5), 16) + 0.11 * parseInt(c.slice(5, 7), 16) > 140 ? "#111" : "#fff"; }   // readable on a tag of that color
  function labels(y){
    ZONES.forEach(function(z){ z.at = null; });
    var seen = ZONES.filter(function(z){ return z.label && z.low < y[1] && z.high > y[0]; });
    seen.forEach(function(z){ z.at = z.mid = (Math.max(z.low, y[0]) + Math.min(z.high, y[1])) / 2; });
    MARKS.forEach(function(m){ m.at = m.edge = Math.min(Math.max(m.price, y[0]), y[1]); });                 // a mark beyond the prices on screen: its tag at that edge
    var px = (y[1] - y[0]) / Math.max(100, %(height)s - 120);
    var side = seen.concat(MARKS).sort(function(u, v){ return v.at - u.at || (v.price || v.low) - (u.price || u.low); });
    function apart(u, v){ return (u.price && v.price ? 20 : u.price || v.price ? 17 : 14) * px; }
    side.forEach(function(z, i){ z.at = i ? Math.min(z.at, side[i - 1].at - apart(z, side[i - 1])) : Math.min(z.at, y[1] - (z.price ? 9 : 7) * px); });   // close together: they go apart
    for (var i = side.length - 1, low = y[0] + 8 * px; i >= 0 && side[i].at < low; i--){ side[i].at = low; if (i) low += apart(side[i], side[i - 1]); }
    return seen.map(function(z){
      var mid = z.at;
      return {x: 1, xref: "paper", xanchor: "left", xshift: STRIP + LEAD, y: mid, yref: "y", yanchor: "middle", showarrow: false, text: z.label,
              font: {size: 10, color: z.color}, hovertext: z.full || z.label,
              hoverlabel: {bgcolor: "#FFF9C4", bordercolor: "#B8A200", font: {color: "#222", size: 12}}, captureevents: false};
    }).concat(MARKS.map(function(m){
      var c = tone(m), now = S.c[N() - 1], off = (m.price / now - 1) * 100;
      return {x: 1, xref: "paper", xanchor: "left", xshift: STRIP + LEAD, y: m.at, yref: "y", yanchor: "middle", showarrow: false, borderpad: 2, bgcolor: c,
              font: {size: 11, color: ink(c), weight: 700},
              text: m.name + " " + m.price.toFixed(2) + (m.price > y[1] ? " \u2191" : m.price < y[0] ? " \u2193" : ""),
              hovertext: (m.full || m.name) + " " + m.price.toFixed(2) + ", " + Math.abs(off).toFixed(1) + "%% " + (off > 0 ? "above" : "below") + " the price",
              hoverlabel: {bgcolor: "#FFF9C4", bordercolor: "#B8A200", font: {color: "#222", size: 12}}, captureevents: false};
    }));
  }
  function dots(y, c, reach){                                             // light dots from the level back over the newest candles, under them (owner, 2026-12-31)
    return short({type: "line", x0: -reach, x1: 0}, {y0: y, y1: y}, {layer: "below", opacity: ink(c) === "#111" ? 1 : 0.6, line: {color: c, width: 2, dash: "2px,4px"}});
  }
  function shapes(a, b){                                                 // after labels(), which says where the names stand
    function lead(level, at, c){ return short({type: "line", x0: STRIP, x1: STRIP + LEAD}, {y0: level, y1: at}, {line: {color: c, width: 1}}); }
    var out = [], reach = Math.min(wide(), Math.max(REACH, (PAD + 7.6) * wide() / (b - a)));      // an inch, and 8 candles at least
    ZONES.forEach(function(z){
      if (z.at === null) return;
      var c = z.color, n = parseInt(c.slice(1), 16);
      if (z.blink) c = "rgba(" + (n >> 16) + "," + (n >> 8 & 255) + "," + (n & 255) + ",0.996)";      // the page blinks lines of this opacity (charts.BLINK_CSS)
      out.push(short({type: "rect", x0: 2, x1: STRIP}, {y0: z.low, y1: z.high}, {opacity: z.fill ? 0.3 : 1, fillcolor: z.fill ? z.color : "rgba(0,0,0,0)",
                                                                              line: {color: c, width: z.fill ? 0.5 : z.width || 1.4, dash: z.dash || "solid"}}));
      out.push(lead(z.mid, z.at, z.color)); out.push(dots(z.low, z.color, reach), dots(z.high, z.color, reach));
    });
    MARKS.forEach(function(m){
      if (m.price === m.edge) out.push(short({type: "line", x0: 2, x1: STRIP}, {y0: m.price, y1: m.price}, {line: {color: tone(m), width: 2.5}}),
        m.start === undefined ? dots(m.price, tone(m), reach) : {type: "line", xref: "x", yref: "y", x0: m.start - 0.5, x1: end(), y0: m.price, y1: m.price, layer: "below", line: {color: tone(m), width: 1.5, dash: m.dash}});
      out.push(lead(m.edge, m.at, tone(m)));
    });
    return out.concat(starts().slice(1).filter(function(i){ return MIN < 240 || S.day[i].slice(0, 3) !== S.day[i - 1].slice(0, 3); }).map(function(i){                    // a thin line where a day begins (4 hours: a month)
      return {type: "line", xref: "x", yref: "paper", x0: i - 0.5, x1: i - 0.5, y0: 0, y1: 1, layer: "below", line: {color: "rgba(0,0,0,0.25)", width: 1, dash: "dot"}};
    }));
  }
  function traces(){
    var x = S.c.map(function(_, i){ return i; }), old = gd.data || [];
    var out = [{type: "candlestick", name: "Price", x: x, open: S.o, high: S.h, low: S.l, close: S.c, text: S.text, hoverinfo: "text",
                increasing: {line: {color: %(up)s, width: 1.2}, fillcolor: %(up)s}, decreasing: {line: {color: %(down)s, width: 1.2}, fillcolor: %(down)s}, whiskerwidth: 0.5}];
    Object.keys(COLORS).forEach(function(k){
      var lx = x, ly = S.lines[k];
      if (k === "VWAP") {                                           // starts again each day: no line from one day to the next
        lx = []; ly = []; x.forEach(function(i){ if (i && S.day[i] !== S.day[i - 1]) { lx.push(i - 0.5); ly.push(null); } lx.push(i); ly.push(S.lines[k][i]); });
      }
      if (ly.some(function(v){ return v !== null; })) out.push({type: "scatter", mode: "lines", name: k, x: lx, y: ly, connectgaps: false, line: {color: COLORS[k], width: 1.6}, hoverinfo: "skip"});
    });
    (TRENDS[Math.min(VIEW, TRENDS.length - 1)] || []).forEach(function(t){ var n = parseInt(TCOLORS[t.side].slice(1), 16), tc = t.crossed !== null ? "rgba(" + (n >> 16) + "," + (n >> 8 & 255) + "," + (n & 255) + ",0.996)" : TCOLORS[t.side];      // (the page blinks that opacity)
      // on to the right edge; thicker with three touches
      out.push({type: "scatter", mode: "lines", name: "Trend " + t.side + (t.crossed !== null ? " crossed" : ""), showlegend: t.crossed === null, x: [t.x0, end()], y: [t.y0, t.y0 + t.slope * (end() - t.x0)], line: {color: tc, width: t.touches > 2 ? 2.6 : 1.6, dash: "8px,3px"}, hoverinfo: "skip"});
    });
    if (ROOM) out.push({type: "bar", name: "Rel volume", x: x, y: S.vy, yaxis: "y2", marker: {color: S.vc, opacity: 0.45}, hovertext: S.vt, hoverinfo: "text", showlegend: false});
    out.forEach(function(t){ old.forEach(function(o){ if (o.name === t.name && o.visible !== undefined) t.visible = o.visible; }); });   // a line switched off stays off
    return out;
  }
  function near(u, v){ return Math.abs(u - v) < 0.5; }
  function heading(a, b){
    var el = %(heading)s && document.querySelector(%(heading)s); if (!el) return;
    var at = steps().find(function(s){ return near(a, s[0]) && near(b, end()); }), i = Math.max(0, Math.ceil(a)), j = Math.min(N() - 1, Math.floor(b));
    var name = at ? at[1] : S.day[i] + " " + clock(S.min[i]) + " to " + S.day[j] + " " + clock(S.min[j]);
    var text = %(title)s + " (" + name + ")", node = document.createTreeWalker(el, NodeFilter.SHOW_TEXT).nextNode();
    if (node) { if (node.nodeValue !== text) node.nodeValue = text; } else el.textContent = text;
  }
  function view(a, b, y){ heading(a, b); return Object.assign({"xaxis.range": [a, b], "yaxis.range": y, "annotations": labels(y), "shapes": shapes(a, b)}, ROOM ? {"yaxis2.range": volY(a, b)} : {}, ticks(a, b)); }
  // everything again, with the trend lines of the view
  function redraw(a, b, y){
    var v = view(a, b, y), lay = Object.assign({}, gd.layout, {annotations: v.annotations, shapes: v.shapes, xaxis: Object.assign({}, gd.layout.xaxis, {range: [a, b], autorange: false, tickvals: v["xaxis.tickvals"], ticktext: v["xaxis.ticktext"]}),
      yaxis: Object.assign({}, gd.layout.yaxis, {range: y, autorange: false}), yaxis2: Object.assign({}, gd.layout.yaxis2, {range: volY(a, b)})});
    busy = true; var done = function(){ busy = false; }; return Plotly.react(gd, traces(), lay).then(done, done);
  }
  function show(a, b, y){
    var k = steps().findIndex(function(s){ return near(a, s[0]) && near(b, end()); });
    if (k >= 0 && k !== VIEW) { VIEW = k; return redraw(a, b, y); }          // another period: its own trend lines (owner, 2027-01-01); a dragged view keeps the last period's
    busy = true; var done = function(){ busy = false; }; return Plotly.relayout(gd, view(a, b, y)).then(done, done); }

  var a0 = steps()[0][0], y0 = fitY(a0, end()), t0 = ticks(a0, end());
  var layout = {title: {text: KEY + (ZONES.length ? " \u2013 daily zones, Central time" : " \u2013 Central time"), x: 0.01, y: 0.98, yanchor: "top", font: {size: 15}}, height: %(total)s, margin: {l: 60, r: RIGHT, t: 80, b: 40},
    xaxis: {range: [a0, end()], tickangle: 0, rangeslider: {visible: false}, tickmode: "array", tickvals: t0["xaxis.tickvals"], ticktext: t0["xaxis.ticktext"], showgrid: true, gridcolor: "rgba(0,0,0,0.06)", zeroline: false, anchor: ROOM ? "y2" : "y"},
    yaxis2: {visible: ROOM > 0, domain: [0, ROOM ? (ROOM - %(gap)s) / PLOT : 0.001], range: volY(a0, end()), side: "left", fixedrange: true, ticksuffix: "x", nticks: 4, showgrid: true, gridcolor: "rgba(0,0,0,0.08)", zeroline: false},
    yaxis: {domain: [ROOM / PLOT, 1], range: y0, nticks: 16, tickformat: ",.2f", showgrid: true, gridcolor: "rgba(0,0,0,0.10)", zeroline: false},
    annotations: labels(y0), shapes: shapes(a0, end()), showlegend: true, legend: {orientation: "h", x: 0, xanchor: "left", y: 1, yanchor: "bottom"}, plot_bgcolor: "white", bargap: 0.25, hovermode: "x", dragmode: "pan",
    hoverlabel: {font: {size: 12, color: "#222"}, bgcolor: "#FFF9C4", bordercolor: "#B8A200"}};
  Plotly.newPlot(gd, traces(), layout, {scrollZoom: true, displaylogo: false, doubleClick: false, responsive: true, modeBarButtonsToRemove: ["lasso2d", "select2d"]});
  heading(a0, end());

  gd.on("plotly_doubleclick", function(){                           // the next period; a view moved by hand goes back to the first
    var x = gd._fullLayout.xaxis.range, y = gd._fullLayout.yaxis.range, st = steps();
    var at = st.findIndex(function(s){ var f = fitY(s[0], end()), tol = (f[1] - f[0]) * 0.03; return near(x[0], s[0]) && near(x[1], end()) && Math.abs(y[0] - f[0]) < tol && Math.abs(y[1] - f[1]) < tol; });
    var s = st[(at + 1) %% st.length]; show(s[0], end(), fitY(s[0], end()));
  });
  gd.on("plotly_relayout", function(ev){                            // never past the candles; prices fitted unless only they were moved
    var keys = Object.keys(ev), has = function(p){ return keys.some(function(k){ return k.indexOf(p) === 0; }); };
    if (busy || !(has("xaxis") || has("yaxis"))) return;
    var x = gd._fullLayout.xaxis.range.slice(), y = gd._fullLayout.yaxis.range.slice(), width = Math.max(x[1] - x[0], 5);
    if (ev["xaxis.autorange"] || width >= end() + 0.7) x = [-0.7, end()];
    else if (x[0] < -0.7) x = [-0.7, -0.7 + width];
    else if (x[1] > end()) x = [end() - width, end()];
    var fit = fitY(x[0], x[1]);
    show(x[0], x[1], has("xaxis") || ev["yaxis.autorange"] || y[1] - y[0] > fit[1] - fit[0] ? fit : y);
  });

  // the 30-second check: today's candles are replaced, new ones come at the right end; the zoom stays
  (window.__lvLive = window.__lvLive || {})[%(head)s] = function(u){
    if (!document.body.contains(gd) || !gd._fullLayout || u.key !== KEY || u.base !== BASE || u.first !== FIRST || !u.c.length) return false;
    var x = gd._fullLayout.xaxis.range.slice(), y = gd._fullLayout.yaxis.range.slice(), was = fitY(x[0], x[1]), tol = (was[1] - was[0]) * 0.01, before = N();
    var fitted = Math.abs(y[0] - was[0]) < tol && Math.abs(y[1] - was[1]) < tol, step = steps().findIndex(function(s){ return near(x[0], s[0]) && near(x[1], end()); });
    function join(o, n){ return o.slice(0, BASE).concat(n); }
    var fresh = {lines: {}};
    ["o", "h", "l", "c", "text", "day", "min", "vy", "vc", "vt"].forEach(function(k){ fresh[k] = join(S[k], u[k]); });
    Object.keys(COLORS).forEach(function(k){ fresh.lines[k] = join(S.lines[k], u.lines[k]); });
    if (fresh.c.length < before) return false;                      // an answer with fewer candles than shown: not a better one
    S = fresh; MARKS = u.marks; TRENDS = u.trends;
    if (step >= 0) x = [steps()[step][0], end()];                   // the same period, with the new candle
    else if (x[1] >= before - 1) { x[0] += N() - before; x[1] += N() - before; }      // zoomed in at the right end: moves along
    if (fitted) y = fitY(x[0], x[1]);
    redraw(x[0], x[1], y);                                          // (a mark may have moved or changed its color)
    return true;
  };

  // the mouse: a line at its price (written right of the candles) and one at the nearest candle
  var wrap = gd.parentElement, css = "position:absolute;pointer-events:none;display:none;z-index:50;", line = document.createElement("div"), vline = document.createElement("div"), tag = document.createElement("div");
  line.style.cssText = css + "height:0;border-top:1.5px dashed #111"; vline.style.cssText = css + "width:0;border-left:1.5px dashed #111";
  tag.style.cssText = css + "z-index:51;background:#fff;color:#000;font:600 12px/1.2 sans-serif;padding:1px 2px;white-space:nowrap";
  [line, vline, tag].forEach(function(el){ wrap.appendChild(el); });
  function hide(){ line.style.display = vline.style.display = tag.style.display = "none"; }
  gd.addEventListener("mousemove", function(e){
    var fl = gd._fullLayout; if (!fl || !fl._size) return;
    var r = gd.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, s = fl._size;
    if (x < s.l || x > s.l + s.w || y < s.t || y > s.t + s.h) { hide(); return; }
    var i = Math.max(0, Math.min(N() - 1, Math.round(fl.xaxis.p2d(x - s.l)))), ya = fl.yaxis, low = ROOM && y >= fl.yaxis2._offset, pane = low ? fl.yaxis2 : ya, rg = pane.range;
    if (!low && y > ya._offset + ya._length) { hide(); return; }                 // the gap between the prices and the volume bars
    line.style.display = vline.style.display = tag.style.display = "block";
    line.style.left = s.l + "px"; line.style.width = s.w + "px"; line.style.top = y + "px";
    vline.style.left = s.l + fl.xaxis.d2p(i) + "px"; vline.style.top = s.t + "px"; vline.style.height = s.h + "px";
    tag.textContent = (rg[1] - (y - pane._offset) / pane._length * (rg[1] - rg[0])).toFixed(2) + (low ? "x" : "");
    tag.style.left = Math.min(s.l + s.w + 2, wrap.clientWidth - tag.offsetWidth) + "px"; tag.style.top = (y - tag.offsetHeight / 2) + "px";
  });
  gd.addEventListener("mouseleave", hide);
"""
