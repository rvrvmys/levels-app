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
        r = get("https://api.tradier.com/v1/markets/quotes", params={"symbols": ticker.upper().replace("-", "/")},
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


def tradier_days(ticker: str, start, end, get=None) -> pd.DataFrame:
    """Tradier's daily bars from start to end (dates); empty without a token or on any failure."""
    token = _secret("TRADIER_TOKEN")
    if not token:
        return pd.DataFrame()
    import requests
    try:
        r = (get or requests.get)("https://api.tradier.com/v1/markets/history",
                                  params={"symbol": ticker.upper().replace("-", "/"), "interval": "daily", "start": start.isoformat(), "end": end.isoformat()},
                                  headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, timeout=TIMEOUT)
        days = (r.json().get("history") or {}).get("day") or []
        days = days if isinstance(days, list) else [days]
        return pd.DataFrame([[float(d[k]) for k in ("open", "high", "low", "close", "volume")] for d in days],
                            columns=["Open", "High", "Low", "Close", "Volume"], index=pd.to_datetime([d["date"] for d in days]))
    except Exception:
        return pd.DataFrame()


def hourly_days(ticker: str, start, end) -> pd.DataFrame:
    """The same days made from Yahoo's hourly bars (their volume misses the closing auction)."""
    try:
        import yfinance as yf
        h = yf.Ticker(ticker).history(start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(), interval="1h", auto_adjust=False)
        h = h.dropna(subset=["Open", "High", "Low", "Close"])
        out = h.groupby(h.index.tz_localize(None).normalize()).agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
        return out.astype(float)
    except Exception:
        return pd.DataFrame()


def fill_skipped_days(ticker: str, daily: pd.DataFrame, now: datetime | None = None, get=None) -> pd.DataFrame:
    """daily with the days of the last week and a half that Yahoo skipped (owner, 2026-12-23: no candle for 12/22 the next
    morning, so the change was measured from 12/21): Tradier's daily bar, else Yahoo's hourly bars. A holiday has neither."""
    now = now or datetime.now(NY)
    if daily.empty:
        return daily
    have = set(daily.index[daily["Close"].notna()].date)
    days = [now.date() - timedelta(days=k) for k in range(1, 11)]
    gaps = sorted(d for d in days if d.weekday() < 5 and d not in have and d > daily.index[0].date())
    if not gaps:
        return daily
    got = tradier_days(ticker, gaps[0], gaps[-1], get)
    left = [d for d in gaps if got.empty or d not in set(got.index.date)]
    last = daily.index[-1].date()
    if last in left and _still_last(last, now):         # only its close is blank: today_candle fills in the official one
        left.remove(last)
    if left:
        more = hourly_days(ticker, left[0], left[-1])
        got = pd.concat([x for x in (got, more[[d in left for d in more.index.date]] if len(more) else more) if len(x)] or [got])
    got = got[[d in gaps for d in got.index.date]] if len(got) else got
    if got.empty:
        return daily
    return pd.concat([daily[~daily.index.isin(got.index)], got]).sort_index()


def week_from_days(weekly: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    """weekly with its newest bar rebuilt from the daily bars of that week (Monday-based, as Yahoo's weeks), so it
    carries today's candle too, also on a new week's first day, before Yahoo has a bar for that week."""
    if weekly.empty or daily.empty:
        return weekly
    out, last = weekly.copy(), daily.index[-1].normalize()
    for back in (1, 0):                                 # the week before too: on a Monday the skipped day may be its Friday
        monday = last - pd.Timedelta(days=last.weekday() + 7 * back)
        in_week = lambda i: (i >= monday) & (i < monday + pd.Timedelta(days=7))    # noqa: E731, B023
        d = daily[in_week(daily.index)]
        if d.empty or daily.index[0] > monday + pd.Timedelta(days=6 if not back else 0):
            continue                                    # the daily bars do not reach its start
        yahoo = out[in_week(out.index)]
        if back and len(yahoo) and d["Volume"].sum() <= yahoo["Volume"].sum() * 1.02:
            continue                                    # Yahoo's own bar has all its days
        out = out[~in_week(out.index)]
        out.loc[monday, ["Open", "High", "Low", "Close", "Volume"]] = [
            float(d["Open"].iloc[0]), float(d["High"].max()), float(d["Low"].min()), float(d["Close"].iloc[-1]), float(d["Volume"].sum())]
    return out.dropna(subset=["Open", "High", "Low", "Close"]).sort_index()
