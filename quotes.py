"""The app's keys, the check that no day is missing (whole) and today's candle, the way the AutoTasks stdist app gets it (owner, 2026-12-21: stdist showed LYNX's candle after hours,
the levels app stopped at yesterday).

Yahoo's daily history is the base. Just after the close Yahoo's row for the day has Open / High / Low / Volume but no
Close yet, and the history used to drop that row, so the chart ended at yesterday. Now, in stdist's order:

1. Tradier's real-time quote (TRADIER_TOKEN in Streamlit secrets or the environment), when it is dated today: the
   day's open / high / low / last / volume.
2. Else Yahoo's bar for the day; if its Close is blank, the close comes from Finnhub's quote (FINNHUB_API_KEY), else
   Yahoo's own last price (stdist uses Tradier's last price here; Yahoo's is the same official close).

The weekly chart's newest bar is rebuilt from the daily bars of its week, so both charts end on the same candle.
Without either key everything is Yahoo, as before, but the blank-close row is no longer lost.

pricefeed.py asks and reads every source: the same file as in AutoTasks, IndexStrats and portMonitor.
"""
from __future__ import annotations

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
    q = tradier_quote(ticker, session) if now.weekday() < 5 else None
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
