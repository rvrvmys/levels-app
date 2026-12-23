"""Today's candle, the way the AutoTasks stdist app gets it (owner, 2026-12-21: stdist showed LYNX's candle after hours,
the levels app stopped at yesterday).

Yahoo's daily history is the base. Just after the close Yahoo's row for the day has Open / High / Low / Volume but no
Close yet, and the history used to drop that row, so the chart ended at yesterday. Now, in stdist's order:

1. Tradier's real-time quote (TRADIER_TOKEN in Streamlit secrets or the environment), when it is dated today: the
   day's open / high / low / last / volume.
2. Else Yahoo's bar for the day; if its Close is blank, the close comes from Finnhub's quote (FINNHUB_API_KEY), else
   Yahoo's own last price (stdist uses Tradier's last price here; Yahoo's is the same official close).

The weekly chart's newest bar is rebuilt from the daily bars of its week, so both charts end on the same candle.
Without either key everything is Yahoo, as before, but the blank-close row is no longer lost.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

NY = ZoneInfo("America/New_York")
TIMEOUT = 6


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


def tradier_quote(ticker: str, session, get=None) -> dict | None:
    """{open, high, low, price, volume} from Tradier's quote when it is a candle of `session`; None otherwise."""
    token = _secret("TRADIER_TOKEN")
    if not token:
        return None
    import requests
    get = get or requests.get
    try:
        r = get("https://api.tradier.com/v1/markets/quotes", params={"symbols": ticker.upper().replace("-", ".")},
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, timeout=TIMEOUT)
        q = (r.json().get("quotes") or {}).get("quote")
    except Exception:
        return None
    q = q[0] if isinstance(q, list) else q
    if not isinstance(q, dict) or not q.get("trade_date"):
        return None
    if datetime.fromtimestamp(q["trade_date"] / 1000, NY).date() != session:   # yesterday's quote before the open: no candle
        return None
    o, h, low, last = (q.get(k) for k in ("open", "high", "low", "last"))
    if _ok(q.get("close"), last) and abs(q["close"] / last - 1) <= 0.01:     # the official close, set once the session is over
        last = q["close"]
    if not _ok(o, h, low, last):
        return None
    return {"open": float(o), "high": float(h), "low": float(low), "price": float(last), "volume": float(q.get("volume") or 0)}


def finnhub_price(ticker: str, session, get=None) -> float | None:
    """Finnhub's last price when the quote is dated `session` (its quote has no volume, so only the close is used)."""
    key = _secret("FINNHUB_API_KEY")
    if not key:
        return None
    import requests
    get = get or requests.get
    try:
        q = get("https://finnhub.io/api/v1/quote", params={"symbol": ticker, "token": key}, timeout=TIMEOUT).json()
    except Exception:
        return None
    if not (isinstance(q, dict) and _ok(q.get("c")) and q.get("t")):
        return None
    return float(q["c"]) if datetime.fromtimestamp(q["t"], NY).date() == session else None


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
    it and the weekend, until 9:30 AM New York of the next weekday."""
    nxt = day + timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += timedelta(days=1)
    return now < datetime(nxt.year, nxt.month, nxt.day, 9, 30, tzinfo=NY)


def today_candle(ticker: str, daily: pd.DataFrame, now: datetime | None = None, get=None) -> pd.DataFrame:
    """daily (Yahoo's bars; the newest may have a blank Close) with today's candle made whole, stdist's order.
    Rows with a blank Close that cannot be filled are dropped, as before."""
    now = now or datetime.now(NY)
    session = now.date()
    df = daily.copy()
    last_day = df.index[-1].date() if len(df) else None
    q = tradier_quote(ticker, session, get) if now.weekday() < 5 else None
    if q:
        row = {"Open": q["open"], "High": q["high"], "Low": q["low"], "Close": q["price"],
               "Volume": q["volume"] or (float(df["Volume"].iloc[-1]) if last_day == session else 0.0)}
        df.loc[pd.Timestamp(session)] = pd.Series(row)
    elif last_day and _still_last(last_day, now) and pd.isna(df["Close"].iloc[-1]):   # Yahoo's bar, no close yet
        price = finnhub_price(ticker, last_day, get) or yahoo_price(ticker)
        if price:
            i = df.index[-1]
            df.loc[i, "Close"] = price
            df.loc[i, "High"] = max(float(df.loc[i, "High"]), price)
            df.loc[i, "Low"] = min(float(df.loc[i, "Low"]), price)
    return df.dropna(subset=["Open", "High", "Low", "Close"]).sort_index()


def week_from_days(weekly: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    """weekly with its newest bar rebuilt from the daily bars of that week (Monday-based, as Yahoo's weeks), so it
    carries today's candle too. A week the daily bars do not reach is left as it is."""
    if weekly.empty or daily.empty:
        return weekly
    wk = weekly.copy()
    start = wk.index[-1].normalize()
    days = daily[(daily.index >= start) & (daily.index < start + pd.Timedelta(days=7))]
    if days.empty:
        return wk.dropna(subset=["Open", "High", "Low", "Close"])
    wk.loc[wk.index[-1], ["Open", "High", "Low", "Close", "Volume"]] = [
        float(days["Open"].iloc[0]), float(days["High"].max()), float(days["Low"].min()),
        float(days["Close"].iloc[-1]), float(days["Volume"].sum())]
    return wk.dropna(subset=["Open", "High", "Low", "Close"])
