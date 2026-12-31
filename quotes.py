"""The app's keys, the check that no day is missing (whole) and today's candle, the way the AutoTasks stdist app gets it (owner, 2026-12-21: stdist showed LYNX's candle after hours,
the levels app stopped at yesterday).

Yahoo's daily history is the base. Just after the close Yahoo's row for the day has Open / High / Low / Volume but no
Close yet, and the history used to drop that row, so the chart ended at yesterday. Now, in stdist's order:

1. Tradier's real-time quote (TRADIER_TOKEN in Streamlit secrets or the environment), when it is dated today: the
   day's open / high / low / last / volume.
2. Else, after the close, Tradier's daily bar (in the evening its quote has only the last price left; owner, 2026-12-23).
3. Else, after the close, Finviz's numbers (FINVIZ_AUTH), as in every other job (owner, 2026-12-23: Tradier, Finviz, Yahoo).
4. Else Yahoo's bar for the day; if its Close is blank, the close comes from Finnhub's quote (FINNHUB_API_KEY), else
   Yahoo's own last price (stdist uses Tradier's last price here; Yahoo's is the same official close).

after_hours() is only for the AH / Pre line: no candle, zone or average uses it.

The weekly chart's newest bar is rebuilt from the daily bars of its week, so both charts end on the same candle.
Without either key everything is Yahoo, as before, but the blank-close row is no longer lost.

pricefeed.py asks and reads every source: the same file as in AutoTasks, IndexStrats and portMonitor.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

import pricefeed

NY = ZoneInfo("America/New_York")


def _secret(name: str) -> str | None:
    if os.environ.get(name):
        return os.environ[name]
    try:
        import streamlit as st
        return st.secrets.get(name) or None
    except Exception:
        return None


def _ok(*xs) -> bool:
    return all(isinstance(x, (int, float)) and x == x and x > 0 for x in xs)


def tradier_quote(ticker: str, session) -> dict | None:
    """{open, high, low, price, volume} from Tradier's quote when it is a candle of `session` (not yesterday's before the
    open); None otherwise."""
    q = pricefeed.tradier_quotes([ticker], _secret("TRADIER_TOKEN")).get(ticker)
    return q if q and q["day"] == session and q["opened"] and q["open"] and q["price"] else None


def finviz_day(ticker: str, session, now: datetime, daily: pd.DataFrame) -> dict | None:
    """tradier_quote's candle from Finviz after the close (pricefeed.finviz_day, the same code as every app's); None without one."""
    if not pricefeed.sessions(session, session)[0]:
        return None
    q = pricefeed.finviz_day([ticker], session, _secret("FINVIZ_AUTH"), now,
                             before={ticker.upper(): daily[daily.index < pd.Timestamp(session)]}).get(ticker.upper())
    if not q:
        return None
    return {"open": q["open"], "high": max(q["high"], q["close"]), "low": min(q["low"], q["close"]), "price": q["close"], "volume": q["volume"]}


session_close = pricefeed.session_close


def after_hours(ticker: str, now: datetime | None = None) -> dict | None:
    """{price, at (New York time), kind} of the last trade outside the session, from Tradier's one-minute bars (its quote stays on the
    official close). kind "AH": after the last session's close, until 4 AM of the next one; "Pre": premarket, from then until the 9:30
    open (owner, 2026-12-31). None during the session, without such a trade, and for what Tradier does not have (indexes, coins)."""
    now, token, symbol = now or datetime.now(NY), _secret("TRADIER_TOKEN"), pricefeed.tradier_symbol(ticker)
    days = pricefeed.sessions(now.date() - timedelta(days=10), now.date())[0]
    if days and days[-1] == now.date() and now.hour < 4:
        days = days[:-1]                                # the night after the session before
    if not token or not symbol or not days:
        return None
    opens = datetime(days[-1].year, days[-1].month, days[-1].day, 9, 30, tzinfo=NY)
    if now < opens:                                     # 4 AM to the open of a session day
        kind, start, end = "Pre", opens.replace(hour=4, minute=0), opens - timedelta(minutes=1)
        fits = lambda t: start <= t < opens
    elif now > (start := session_close(days[-1])):
        kind, end = "AH", start + timedelta(hours=4)
        fits = lambda t: t > start                      # (the minute of the close itself is the closing auction)
    else:
        return None
    at = lambda t: t.strftime("%Y-%m-%d %H:%M")
    try:
        text = pricefeed._get(pricefeed.TRADIER_HOST + "/v1/markets/timesales",
                              {"symbol": symbol, "interval": "1min", "start": at(start), "end": at(end), "session_filter": "all"},
                              {"Authorization": f"Bearer {token}", "Accept": "application/json"}, timeout=10)[0]
        rows = (json.loads(text).get("series") or {}).get("data") or []
        got = [(datetime.fromisoformat(r["time"]).replace(tzinfo=NY), r.get("close")) for r in (rows if isinstance(rows, list) else [rows])]
    except Exception:                                   # only the line is missing then
        return None
    got = [(t, p) for t, p in got if fits(t) and _ok(p)]
    if got:                                             # a lone print far off the ones around it (a bad one) would squash the chart
        usual = sorted(p for _, p in got[-9:])[len(got[-9:]) // 2]
        got = [(t, p) for t, p in got if abs(p / usual - 1) <= 0.2]
    return {"price": float(got[-1][1]), "at": got[-1][0], "kind": kind} if got else None


def tradier_day(ticker: str, session) -> dict | None:
    """The session's bar from Tradier's daily history, {Open..Volume}."""
    if not pricefeed.tradier_symbol(ticker):
        return None
    row = pricefeed.tradier_bars({ticker: [session]}, _secret("TRADIER_TOKEN")).get(ticker, {}).get(session)
    return row if row and pricefeed.valid(row, None) is None else None


def finnhub_price(ticker: str, session) -> float | None:
    """Finnhub's last price when the quote is dated `session` (its quote has no volume, so only the close is used)."""
    key = _secret("FINNHUB_API_KEY")
    try:
        q = pricefeed.finnhub_quote(ticker, key) if key else None
    except Exception:
        return None
    return q["price"] if q and q["day"] == session else None


def yahoo_price(ticker: str) -> float | None:
    """Yahoo's last price (the official close once the day is over)."""
    try:
        import yfinance as yf
        p = yf.Ticker(ticker).fast_info.get("lastPrice")
        return float(p) if _ok(p) else None
    except Exception:
        return None


def _still_last(day, now: datetime) -> bool:
    """No session has opened since `day`'s, so the last price is still that day's close: the day itself, the night after
    it, the weekend and holidays, until 9:30 AM New York of the next session."""
    nxt = pricefeed.sessions(day + timedelta(days=1), day + timedelta(days=10))[0][0]
    return now < datetime(nxt.year, nxt.month, nxt.day, 9, 30, tzinfo=NY)


def today_candle(ticker: str, daily: pd.DataFrame, now: datetime | None = None) -> pd.DataFrame:
    """daily (Yahoo's bars; the newest may have a blank Close) with today's candle made whole, stdist's order.
    Rows with a blank Close that cannot be filled are dropped, as before."""
    now = now or datetime.now(NY)
    session = now.date()
    df = daily.copy()
    last_day = df.index[-1].date() if len(df) else None
    begun = now >= now.replace(hour=9, minute=30, second=0, microsecond=0) or not pricefeed.tradier_symbol(ticker)
    # a US stock has no candle of today before the open, whatever a source says; coins, futures and foreign tickers do
    if not begun and last_day == session:
        df = df[df.index < pd.Timestamp(session)]
        last_day = df.index[-1].date() if len(df) else None
    q = tradier_quote(ticker, session) if begun and now.weekday() < 5 else None
    over = not q and bool(pricefeed.sessions(session, session)[0]) and now > session_close(session)
    bar = tradier_day(ticker, session) if over else None      # in the evening Tradier's quote is cleared, its daily bar is not
    if bar:
        df.loc[pd.Timestamp(session)] = pd.Series(bar)
        return df.dropna(subset=["Open", "High", "Low", "Close"]).sort_index()
    if over:                                            # (before Yahoo's whole candle too: its volume is low the same evening)
        q = finviz_day(ticker, session, now, df)
    if q:
        row = {"Open": q["open"], "High": q["high"], "Low": q["low"], "Close": q["price"],
               "Volume": q["volume"] or (float(df["Volume"].iloc[-1]) if last_day == session else 0.0)}
        df.loc[pd.Timestamp(session)] = pd.Series(row)
    elif last_day and _still_last(last_day, now) and pd.isna(df["Close"].iloc[-1]):   # Yahoo's bar, no close yet
        price = finnhub_price(ticker, last_day) or yahoo_price(ticker)
        if price:
            i = df.index[-1]
            df.loc[i, "Close"] = price
            df.loc[i, "High"] = max(float(df.loc[i, "High"]), price)
            df.loc[i, "Low"] = min(float(df.loc[i, "Low"]), price)
    return df.dropna(subset=["Open", "High", "Low", "Close"]).sort_index()


def whole(ticker: str, df: pd.DataFrame, start) -> pd.DataFrame:
    """Yahoo's daily bars as traded, with every session it lacks filled in (owner, 2026-12-23: no candle for 12/22 the next
    morning, so the change was measured from 12/21). pricefeed.repair has the rule. df.attrs: "notes" (what was filled),
    "problems" (what nobody has), for the page."""
    try:
        rows, found = pricefeed.repair({ticker: df}, token=_secret("TRADIER_TOKEN"), finviz=_secret("FINVIZ_AUTH"), start=start,
                                       first_trade=pricefeed.yahoo_first_trade, history=True, file_token=_secret("INDEXSTRATS_TOKEN"))
        out, notes, problems = pricefeed.put(df, rows.get(ticker, {})), found.notes(), found.problems()
    except Exception as exc:                            # Yahoo's own bars are still there, but it must not fail unseen
        out, notes, problems = df.copy(), [], [f"the check for missing days failed ({type(exc).__name__}): a day may be missing"]
    out.attrs.update(notes=notes, problems=problems)
    return out
