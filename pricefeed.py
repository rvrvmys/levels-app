"""The shared price code of every app: today's quote, and the check that no finished day is missing (owner, 2026-12-23: common code,
so a fix reaches stdist, portMonitor, market health, updateHistData and the levels app together; the 10/21 fix had reached only stdist).

THE SAME FILE, byte for byte, is in AutoTasks (common/), levels-app, IndexStrats (AlgoOnETF/) and portMonitor. Change it in AutoTasks,
then run "python -m common.sync_pricefeed" there; each repo's tests fail when a copy differs from the one beside it.

QUOTES  tradier_quotes() / finviz_day() (today's bar after the close, second after Tradier in every app) / finviz_quotes() / finnhub_quote() / yahoo_quote(): one reading of each source's answer. Tradier's official
"close" counts once the session is over; from midnight New York its quote has no high / low and its volume is the next day's; BRK-B is
BRK/B there. NOT_AT_TRADIER: indexes and futures go straight to Yahoo.

MISSING DAYS  repair(). Yahoo can lose a finished day: on 12/23/2026 the 12/22 row of every ticker was blank, yfinance drops blank rows
without a word, and apps measured the day's change from 12/21. So every ticker is checked for every NYSE session from its first bar
to yesterday: the row is there, its open, high, low and close are filled in, and (except indexes) its volume. Only what is missing is
asked of the others, in this order:

  (the owner's rules for all apps: PRICE_DATA_RULES.md in AutoTasks)
  1. Tradier's daily bar      one request a ticker, whatever the number of days; 120 a minute, shared with portMonitor and the bot
  2. Finviz Elite's history   one request a ticker
  3. Yahoo's hourly bars      right prices; the volume misses the closing auction (15-20% low), so "approximate" (never for the
                              history files: hourly=False). The only backup for indexes

SPY and QQQ (owner, 2026-12-23): their finished days come from updateHistData's adjusted .csv files (HISTORY_FILES), which keep the
higher of Yahoo's and Tradier's volume; repair(history=True). Yahoo is only the backup. Not for updateHistData itself or backtests.

A bar from 1 or 2 is used only when it makes sense (valid()), and is put on Yahoo's dividend-adjusted footing. A day without a
trade (volume 0) is right when Tradier has none either. What nobody has is an error: shown by the app, never silent. The foreign
indexes of FOREIGN are checked against their own exchange's days; futures, the dollar index, currencies and coins against NYSE's
(they trade on all of those). Other foreign symbols (0700.HK, ^AXJO; ^STOXX50E, on no exchange's calendar at Yahoo) are not checked.

MISSING DIVIDENDS  missing_dividends(), part of repair(history=True). Yahoo never got EPI's $1.2122 of 12/09/2026: its older prices stayed
too high, and so did every average (a false "crossed below weekly EMA 9"; owner, 12/25/2026). So Tradier's dividend list (one request
for 50 tickers, once a day) is compared with the steps in Yahoo's Adj Close. One without a step counts when it is like the ones the ticker
pays regularly and fits a gap in their dates (_regular()), else when Finviz's history has the step: Finviz lowers older prices for special
dividends only, not for regular ones (measured 12/25/2026). Then the days before it get a lower Adj Close. Not for backtests. updateHistData
calls missing_dividends() itself, with Yahoo's own dividend list too (yahoo=) and for smaller ones (least=), when it writes SPY's and QQQ's files.

It needs pandas and yfinance; exchange_calendars for the sessions (without it weekdays, and then a day nobody has counts as a
holiday). Exceptions are reported by type only: their text can hold a key.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

NY = ZoneInfo("America/New_York")
FIELDS = ("Open", "High", "Low", "Close", "Volume")
PRICES = FIELDS[:4]
US_INDEXES = {"^VIX", "^VIX3M", "^VVIX", "^VXN", "^SPX", "^GSPC", "^NDX", "^IXIC", "^DJI", "^RUT", "^SOX", "^NYA", "^OEX", "^MID", "^XAU", "^TNX"}
FOREIGN = {"^NSEI": "XBOM", "^BSESN": "XBOM", "^FTSE": "XLON", "^GDAXI": "XETR", "^FCHI": "XPAR", "^N225": "XTKS", "^HSI": "XHKG"}
# never asked of Tradier or Finviz, Yahoo has them (owner, 2026-12-23); also every other symbol that starts with ^ or holds an =
NOT_AT_TRADIER = US_INDEXES | {"^NSEI", "^BSESN", "^FTSE", "^GDAXI", "^FCHI", "^STOXX50E", "^N225", "^HSI", "DX-Y.NYB", "GC=F", "SI=F", "HG=F",
                               "CL=F", "NG=F", "ES=F", "NQ=F", "YM=F", "RTY=F", "ZN=F"}
# the two tickers whose finished days are updateHistData's (IndexStrats data/), for the right volume (owner, 2026-12-23)
HISTORY_FILES = {"SPY": "HistoricalData_SPY_adjusted.csv", "QQQ": "HistoricalData_QQQ_adjusted.csv"}
HISTORY_URL = "https://api.github.com/repos/rvrvmys/IndexStrats/contents/data/"
PRICE_OFF = 0.01             # a close in the file this far from Yahoo's is an error
VOLUME_SAME, VOLUME_JUMP = 0.001, 1.25   # a higher volume than the file's is taken when it is between 0.1% and 25% higher
FOOTING_MAX = 0.03           # the file may be this far from Yahoo's adjusted closes (a dividend it does not have yet); more is a split
TRADIER_HOST = "https://api.tradier.com"
TRADIER = TRADIER_HOST + "/v1/markets/history"
DIVIDENDS = TRADIER_HOST + "/beta/markets/fundamentals/dividends"
FINVIZ = "https://elite.finviz.com/quote_export.ashx"
FINVIZ_NOW = "https://elite.finviz.com/export.ashx"
FINVIZ_COLUMNS = "1,65,67,86,87,88"                      # ticker, price, volume, open, high, low
FINNHUB = "https://finnhub.io/api/v1/quote"
BATCH = 100                  # symbols in one Tradier quotes request
CLOSE_MAX_DIFF = 0.01        # its official close may be this far from its last trade
KEEP_FREE = 30               # Tradier requests a minute left for portMonitor and the bot
GIVE_UP = 5                  # failures in a row after which a source is not asked again in this run
FINVIZ_BATCH = 200              # tickers in one request for today's numbers (the address stays short)
FINVIZ_MAX = 600             # tickers asked of Finviz a run
HOURLY_DAYS = 725            # how far back Yahoo keeps hourly bars
SLACK = 0.005                # the open / close may lie this far outside the day's high / low (the auctions)
SUSPECT = 0.1                # a volume under this share of (or over 1/this times) the days around it needs a second source
EX_DIFF = 0.001              # Tradier's close may differ this much from Finviz's on the day before a dividend (it is often low by the dividend)
KEEP_BAR_DAYS, KEEP_NONE_DAYS = 7, 90      # how long the file keeps a filled bar (a split would change it) / a day without a trade
APPROX = "Yahoo's hourly bars"
PAID_BATCH = 50              # tickers in one request for dividends
PAID_MIN = 0.001             # a dividend under this share of the price is not looked for
PAID_NEAR = 4                # Yahoo may have it this many days earlier or later
PAID_KEEP = 90               # days a "Finviz has no such dividend" is kept; one of the last PAID_NEW days is asked again the next day (Finviz may be late too)
PAID_NEW = 45

_listed: dict = {}           # {ticker: first trade}, kept in the same file under "_listed"
_memo: dict = {}             # {(ticker, "YYYY-MM-DD"): {"src", "at", Open..Volume}}; "src": "no trades" has no prices
_lock = threading.Lock()
_many = threading.Lock()
APPROX_KEPT = 900            # seconds until an hourly-bar day is asked of everybody again (stdist asks for a few days at every refresh)
_approx: dict = {}           # {(ticker, day): when it was made (time.monotonic)}
_paid: dict = {}             # {(ticker, "ex-date"): {"d": dollars, "ok": Finviz has it too, "at": day asked}}, in the same file under "_paid"
_paid_list: dict = {}        # {ticker: (day asked, {ex-date: dollars})}: Tradier's list, for this process
_paid_wait: dict = {}        # {ticker: time.monotonic() before which a source that did not answer is not asked again}
_paid_why: list = [""]        # why Tradier's list could not be read the last time
_paying = threading.Lock()
_newest: dict = {}           # {(ticker, day, today): Tradier's volume} of the history file's newest days


@dataclass
class Report:
    """What a check found. filled: {(ticker, day): source}; errors: {ticker: [day]} nobody could fill."""
    tickers: int = 0
    first: date | None = None
    last: date | None = None
    lacking: dict = field(default_factory=dict)      # {ticker: [day]} Yahoo had not
    filled: dict = field(default_factory=dict)
    errors: dict = field(default_factory=dict)
    short: dict = field(default_factory=dict)        # {ticker: text}: the history starts later than it should
    files: dict = field(default_factory=dict)        # {SPY / QQQ: text}: its .csv file was not used, or ends too early
    wrong: dict = field(default_factory=dict)        # {SPY / QQQ: text}: a price in that file that Yahoo does not have
    paid: dict = field(default_factory=dict)         # {ticker: text}: a dividend Yahoo lacks

    def notes(self) -> list[str]:
        """One line a day and source: "12/22/2026: missing at Yahoo, filled from Tradier for 541 tickers"."""
        by = {}
        for (t, d), src in self.filled.items():
            by.setdefault((d, src), []).append(t)
        return [f"{d:%m/%d/%Y}: missing at Yahoo, filled from {src}{' (approximate volume)' if src == APPROX else ''} for {_who(ts)}"
                for (d, src), ts in sorted(by.items())] + [f"{t}: {text}" for t, text in sorted([*self.files.items(), *self.paid.items()])]

    def problems(self) -> list[str]:
        """One line a day nobody had, and a line a history that starts too late."""
        by = {}
        for t, days in self.errors.items():
            for d in days:
                by.setdefault(d, []).append(t)
        return [f"{d:%m/%d/%Y}: NO PRICE from any source (Yahoo, Tradier, Finviz) for {_who(ts)}" for d, ts in sorted(by.items())] + \
               [f"{t}: {text}" for t, text in sorted([*self.short.items(), *self.wrong.items()])]

    def add(self, other: "Report") -> None:
        """Take in a newer check: its tickers' old findings are replaced."""
        self.tickers = max(self.tickers, other.tickers)
        for mine, new in ((self.lacking, other.lacking), (self.errors, other.errors), (self.short, other.short), (self.files, other.files),
                          (self.wrong, other.wrong), (self.paid, other.paid)):
            mine.update(new)
        self.filled.update(other.filled)

    def forget(self, names) -> None:
        names = {*names, "Dividends"}
        for d in (self.lacking, self.errors, self.short, self.files, self.wrong, self.paid):
            for t in names & set(d):
                del d[t]
        for k in [k for k in self.filled if k[0] in names]:
            del self.filled[k]


def _days(ds: list[date], most: int = 5) -> str:
    return ", ".join(f"{d:%m/%d/%Y}" for d in ds[:most]) + (f" and {len(ds) - most} more" if len(ds) > most else "")


def _who(ts: list[str], most: int = 8) -> str:
    ts = sorted(set(ts))
    return ", ".join(ts) if len(ts) <= most else f"{len(ts)} tickers ({', '.join(ts[:most])}, ...)"


def kind(ticker: str) -> str | None:
    """"stock" (an ETF too), "index" (Yahoo only, volume not checked; futures, currencies and coins too), or None: not checked."""
    if ticker in US_INDEXES or ticker in FOREIGN or ticker == "DX-Y.NYB" or re.search(r"=[FX]$|-USD$", ticker):
        return "index"
    return "stock" if re.fullmatch(r"[A-Z0-9]{1,6}(-[A-Z]{1,2})?", ticker) else None


def ny_today() -> date:
    return datetime.now(NY).date()


def sessions(first: date, last: date, exchange: str = "XNYS") -> tuple[list[date], bool]:
    """(the exchange's sessions from first to last, whether they are its own); weekdays without exchange_calendars."""
    if last < first:
        return [], True
    try:
        import exchange_calendars as xc
        cal = xc.get_calendar(exchange)
        if first < cal.first_session.date():                    # its default starts 20 years back
            cal = xc.get_calendar(exchange, start=(first - timedelta(days=10)).isoformat())
        return [d.date() for d in cal.sessions_in_range(first.isoformat(), last.isoformat())], True
    except Exception:  # noqa: BLE001
        return [d.date() for d in pd.bdate_range(first, last)], False


def lacking(df: pd.DataFrame, days: list[date], volume: bool = True) -> dict[date, str]:
    """{day: "missing" | "no volume"} for the days (after the first bar) without a complete row."""
    if df is None or df.empty:
        return {}
    idx = pd.DatetimeIndex(df.index)
    idx = (idx.tz_localize(None) if idx.tz is not None else idx).normalize()
    y = df.set_axis(idx)[list(FIELDS)]
    priced = (y[list(PRICES)] > 0).all(axis=1)
    if not priced.any():
        return {}
    y = y[~y.index.duplicated(keep="last")]
    want = pd.DatetimeIndex(days)
    want = want[want >= idx[priced.to_numpy()][0]]
    y = y.reindex(want)
    ok = (y[list(PRICES)] > 0).all(axis=1)
    out = {d.date(): "missing" for d in want[~ok.to_numpy()]}
    if volume:
        out.update({d.date(): "no volume" for d in want[(ok & ~(y["Volume"] > 0)).to_numpy()]})
    return dict(sorted(out.items()))


def valid(row: dict, near: pd.DataFrame) -> str | None:
    """None when a bar can be right, "bad" when it cannot (a value missing, open / close outside high / low), "odd" when its price or
    volume is far from the days around it (Tradier has QQQ 09/11/2023 with 100 shares): then a second source must agree."""
    if not all(isinstance(row.get(k), (int, float)) and row[k] == row[k] and row[k] > 0 for k in FIELDS):
        return "bad"
    if not all(row["Low"] * (1 - SLACK) <= row[k] <= row["High"] * (1 + SLACK) for k in ("Open", "Close")):
        return "bad"
    if near is not None and len(near):
        c, v = near["Close"].median(), near["Volume"][near["Volume"] > 0].median()
        if c > 0 and not 0.5 <= row["Close"] / c <= 2:
            return "odd"
        if v > 0 and not SUSPECT <= row["Volume"] / v <= 1 / SUSPECT:
            return "odd"
    return None


def _agree(a: dict, b: dict) -> bool:
    return abs(a["Close"] / b["Close"] - 1) <= 0.005 and abs(a["Volume"] / b["Volume"] - 1) <= 0.2


# ---- the sources: each gives {ticker: {day: {Open..Volume}}}, with a ticker left out when the request failed ({} = it has nothing)
def _get(url: str, params: dict, headers: dict | None = None, timeout: int = 20) -> tuple[str, dict]:
    from urllib.parse import urlencode
    from urllib.request import Request, urlopen
    with urlopen(Request(f"{url}?{urlencode(params)}", headers={"User-Agent": "Mozilla/5.0", **(headers or {})}), timeout=timeout) as r:
        return r.read().decode("utf-8-sig"), {k.lower(): v for k, v in r.headers.items()}


def _number(v) -> float:
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return float("nan")


def tradier_symbol(ticker: str) -> str | None:
    """Yahoo's spelling -> Tradier's (BRK-B -> BRK/B; it does not know BRK.B); None for what Tradier does not have."""
    return None if ticker in NOT_AT_TRADIER or ticker.startswith("^") or "=" in ticker or ticker.endswith("-USD") else ticker.replace("-", "/")


def _positive(v) -> float | None:
    v = _number(v)
    return v if v > 0 else None


def ny_day(stamp, ms: bool = False) -> date | None:
    """The New York date of a quote's time (seconds, or milliseconds)."""
    v = _positive(stamp)
    return datetime.fromtimestamp(v / (1000 if ms else 1), NY).date() if v else None


def read_tradier_quote(q: dict) -> dict:
    """One Tradier quote: last, close (official, None until the session is over), price (the close when it is near the last trade, else
    the last), open, high, low, volume (None while the quote has no high / low: before the open and from midnight on, when it counts the
    next day's trades), prev_close, day (of the last trade), opened, and raw (the answer itself)."""
    got = {k: _positive(q.get(k)) for k in ("last", "close", "open", "high", "low", "volume")}
    near = bool(got["close"] and got["last"] and abs(got["close"] / got["last"] - 1) <= CLOSE_MAX_DIFF)
    opened = got["high"] is not None and got["low"] is not None
    return {**got, "price": got["close"] if near else got["last"], "close_ok": near, "volume": got["volume"] if opened else None,
            "prev_close": _positive(q.get("prevclose")), "day": ny_day(q.get("trade_date"), ms=True), "opened": opened, "raw": q}


def tradier_quotes(names, token: str | None = None, get=None, failed=None, symbols: dict | None = None) -> dict[str, dict]:
    """{ticker: read_tradier_quote} for those Tradier knows. get(path, params) -> dict (default: with the token); failed(tickers, exception)
    hears of a request that did not work. symbols: {Tradier's spelling: ticker} when the caller spells them itself (portMonitor)."""
    if get is None:
        if not token:
            return {}
        head = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

        def get(path, params):
            return json.loads(_get(TRADIER_HOST + path, params, head, timeout=10)[0])
    spelled = symbols if symbols is not None else {s: t for t in names if (s := tradier_symbol(t))}
    asked, out = sorted(spelled), {}
    for i in range(0, len(asked), BATCH):
        some = asked[i:i + BATCH]
        try:
            quotes = ((get("/v1/markets/quotes", {"symbols": ",".join(some), "greeks": "false"}) or {}).get("quotes") or {}).get("quote") or []
        except Exception as exc:  # noqa: BLE001
            if failed:
                failed(some, exc)
            continue
        for q in quotes if isinstance(quotes, list) else [quotes]:
            t = spelled.get(str(q.get("symbol", "")).upper())
            if t:
                out[t] = read_tradier_quote(q)
    return out


def finviz_quotes(names: list[str], key: str, get=None) -> dict[str, dict]:
    """{ticker: open, high, low, close, volume (those it has)} from Finviz Elite's export. It has no date: the caller must know whose
    session it is. get(url, params) -> text."""
    get = get or (lambda url, params: _get(url, params)[0])
    out = {}
    for _ in range(2):                                            # stocks and ETFs asked together can come back without the ETFs
        rest = [t for t in names if t not in out and tradier_symbol(t)]
        if not rest:
            break
        try:
            text = get(FINVIZ_NOW, {"v": "152", "t": ",".join(rest), "c": FINVIZ_COLUMNS, "auth": key})
        except Exception:  # noqa: BLE001
            if out:                                               # what the first answer had is still good
                break
            raise
        for row in csv.DictReader(io.StringIO(text)):
            row = {str(k).lower(): v for k, v in row.items()}
            got = {k: v for k, name in (("open", "open"), ("high", "high"), ("low", "low"), ("close", "price"), ("volume", "volume"))
                   if (v := _positive(row.get(name)))}
            if got:
                out[row["ticker"].upper()] = got
    return out


def session_close(day: date) -> datetime:
    """When the NYSE closes that day, New York time (1 PM on a half day; 4 PM when the calendar can't say)."""
    try:
        import exchange_calendars as xc
        return xc.get_calendar("XNYS").session_close(day.isoformat()).tz_convert(NY).to_pydatetime()
    except Exception:  # noqa: BLE001
        return datetime(day.year, day.month, day.day, 16, tzinfo=NY)


def outside_trade(ticker: str, token: str | None, now: datetime | None = None) -> dict | None:
    """{price, at (New York time), kind} of the last trade outside the session, from Tradier's one-minute bars (its quote stays on the
    official close). kind "AH": after the last session's close, until 4 AM of the next one; "Pre": premarket, from then until the 9:30
    open (owner, 2026-12-31). None during the session, without such a trade, and for what Tradier does not have (indexes, coins).
    Display only: never a candle."""
    now, symbol = now or datetime.now(NY), tradier_symbol(ticker)
    days = sessions(now.date() - timedelta(days=10), now.date())[0]
    if days and days[-1] == now.date() and now.hour < 4:
        days = days[:-1]                                          # the night after the session before
    if not token or not symbol or not days:
        return None
    opens = datetime(days[-1].year, days[-1].month, days[-1].day, 9, 30, tzinfo=NY)
    if now < opens:                                               # 4 AM to the open of a session day
        kind, start, end = "Pre", opens.replace(hour=4, minute=0), opens - timedelta(minutes=1)
        fits = lambda t: start <= t < opens
    elif now > (start := session_close(days[-1])):
        kind, end = "AH", start + timedelta(hours=4)
        fits = lambda t: t > start                                # (the minute of the close itself is the closing auction)
    else:
        return None
    at = lambda t: t.strftime("%Y-%m-%d %H:%M")
    try:
        text = _get(TRADIER_HOST + "/v1/markets/timesales",
                    {"symbol": symbol, "interval": "1min", "start": at(start), "end": at(end), "session_filter": "all"},
                    {"Authorization": f"Bearer {token}", "Accept": "application/json"}, timeout=10)[0]
        rows = (json.loads(text).get("series") or {}).get("data") or []
        got = [(datetime.fromisoformat(r["time"]).replace(tzinfo=NY), _positive(r.get("close"))) for r in (rows if isinstance(rows, list) else [rows])]
    except Exception:  # noqa: BLE001                             # only the line is missing then
        return None
    got = [(t, p) for t, p in got if fits(t) and p]
    if got:                                                       # a lone print far off the ones around it (a bad one) would squash the chart
        usual = sorted(p for _, p in got[-9:])[len(got[-9:]) // 2]
        got = [(t, p) for t, p in got if abs(p / usual - 1) <= 0.2]
    return {"price": float(got[-1][1]), "at": got[-1][0], "kind": kind} if got else None


def outside_text(o: dict, close: float | None) -> str:
    """The hover of that trade's line: its change from the official close (left out without one) and when it was."""
    change = f" ({o['price'] / close - 1:+.2%} from the close)" if close else ""
    return (f"{'Premarket' if o.get('kind') == 'Pre' else 'After hours'} {o['price']:,.2f}{change}, "
            f"last trade {o['at'].astimezone(ZoneInfo('America/Chicago')):%m/%d %I:%M %p} Central, Tradier")


def finviz_counts(session: date, now: datetime | None = None) -> bool:
    """Whether Finviz's undated numbers are that session's: from its close until 4 AM New York of the next session (premarket)."""
    now = now or datetime.now(NY)
    coming = sessions(session + timedelta(days=1), session + timedelta(days=10))[0]
    after = coming[0] if coming else session + timedelta(days=1)
    return session_close(session) <= now < datetime(after.year, after.month, after.day, 4, tzinfo=NY)


def finviz_day(names: list[str], session: date, key: str | None, now: datetime | None = None, get=None, failed=None,
               before: dict[str, pd.DataFrame] | None = None) -> dict[str, dict]:
    """The session's bar from Finviz after the close, for every app: the source right after Tradier (owner, 2026-12-23: Tradier, Finviz,
    Yahoo). {ticker: open, high, low, close, volume}, only whole bars whose open and close lie in the day's range; {} without a key or
    outside finviz_counts. FINVIZ_BATCH tickers a request; the first that fails ends it (failed(exception); its text holds the key).
    before: bars up to the day before (Yahoo's names); the same four prices again are still that day's (no trade since): left out."""
    names, out = [t for t in names if tradier_symbol(t)], {}
    if not key or not names or not finviz_counts(session, now):
        return out
    for i in range(0, len(names), FINVIZ_BATCH):
        try:
            got = finviz_quotes(names[i:i + FINVIZ_BATCH], key, get)
        except Exception as exc:  # noqa: BLE001
            if failed:
                failed(exc)
            break
        out.update({t: q for t, q in got.items() if valid({k.title(): v for k, v in q.items()}, None) is None})
    for t, df in (before or {}).items():
        if t in out and len(df) and all(round(out[t][k.lower()], 2) == round(float(df[k].iloc[-1]), 2) for k in FIELDS[:4]):
            del out[t]
    return out


def finnhub_quote(ticker: str, key: str, get=None) -> dict | None:
    """Finnhub's quote: price, open, high, low, prev_close, day; it has no volume. None for a symbol it does not know."""
    q = (get or (lambda url, params: json.loads(_get(url, params, timeout=10)[0])))(FINNHUB, {"symbol": ticker.replace("-", "."), "token": key})
    if not isinstance(q, dict) or not _positive(q.get("c")):
        return None
    return {"price": _positive(q["c"]), "open": _positive(q.get("o")), "high": _positive(q.get("h")), "low": _positive(q.get("l")),
            "prev_close": _positive(q.get("pc")), "day": ny_day(q.get("t"))}


def yahoo_quote(ticker: str, day: date, want_open: bool = True, closed=None) -> dict:
    """{close, high, low, volume, open} of the session from Yahoo's own quote, which has them before its history does; {} unless the quote
    is from that session's close. closed: when the session closes (4 PM New York)."""
    import yfinance as yf
    t = yf.Ticker(ticker)
    bars = t.history(period="1d", interval="1m" if want_open else "1d", auto_adjust=False)
    m = t.get_history_metadata() or {}
    when = m.get("regularMarketTime")
    if when is None:
        return {}
    when = (pd.Timestamp(when, unit="s", tz="UTC") if isinstance(when, (int, float)) else pd.Timestamp(when)).tz_convert(NY)
    closed = closed if closed is not None else pd.Timestamp(day, tz=NY) + pd.Timedelta(hours=16)
    if when.date() != day or when < closed or not _positive(m.get("regularMarketPrice")):
        return {}
    first = bars.index[0].tz_convert(NY) if want_open and len(bars) else None
    opened = first is not None and first.date() == day and (first.hour, first.minute) == (9, 30)
    got = {"close": m["regularMarketPrice"], "high": m.get("regularMarketDayHigh"), "low": m.get("regularMarketDayLow"),
           "volume": m.get("regularMarketVolume"), "open": bars["Open"].iloc[0] if opened else None}
    return {k: v for k, x in got.items() if (v := _positive(x))}


class _Pace:
    """Tradier's allowance as its answers report it: waits for the next minute when only KEEP_FREE requests are left."""
    def __init__(self):
        self.lock, self.until, self.failed = threading.Lock(), 0.0, 0

    def wait(self) -> None:
        while (left := self.until - time.time()) > 0:
            time.sleep(min(left, 5))

    def seen(self, headers: dict) -> None:
        left, reset = _number(headers.get("x-ratelimit-available")), _number(headers.get("x-ratelimit-expiry"))
        with self.lock:
            self.failed = 0
            if left == left and left <= KEEP_FREE:
                end = reset / 1000 if reset == reset else time.time() + 60
                self.until = max(self.until, min(end, time.time() + 61) + 1)

    def full(self) -> None:
        with self.lock:
            self.until = max(self.until, time.time() + 61)


def _ask_all(asks: dict, one, workers: int, say) -> dict:
    out, done = {}, 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for t, got in pool.map(lambda kv: (kv[0], one(*kv)), asks.items()):
            done += 1
            if got is not None:
                out[t] = got
            if say and done % 50 == 0:
                say(f"{done} of {len(asks)} tickers asked")
    return out


def tradier_bars(asks: dict[str, list[date]], token: str | None, get=None, say=None) -> dict[str, dict]:
    if not token or not asks:
        return {}
    get, pace = get or _get, _Pace()

    def one(t, days):
        for _ in range(3):
            pace.wait()
            if pace.failed >= GIVE_UP:
                return None
            try:
                text, head = get(TRADIER, {"symbol": tradier_symbol(t), "interval": "daily", "start": days[0].isoformat(), "end": days[-1].isoformat()},
                                 {"Authorization": f"Bearer {token}", "Accept": "application/json"})
                rows = (json.loads(text).get("history") or {}).get("day") or []
                pace.seen(head)
                return {date.fromisoformat(r["date"]): {k: _number(r.get(k.lower())) for k in FIELDS}
                        for r in (rows if isinstance(rows, list) else [rows])}
            except Exception as exc:  # noqa: BLE001
                if getattr(exc, "code", None) == 429:
                    pace.full()
                    continue
                with pace.lock:
                    pace.failed += 1
        return None
    return _ask_all(asks, one, 6, say)


def finviz_bars(asks: dict[str, list[date]], key: str | None, get=None, say=None) -> dict[str, dict]:
    if not key or not asks:
        return {}
    get, failed = get or _get, []

    def one(t, days):
        if len(failed) >= GIVE_UP:
            return None
        try:
            text, _ = get(FINVIZ, {"t": t, "p": "d", "auth": key})
            df = pd.read_csv(io.StringIO(text))
            df.columns = [str(c).strip().title() for c in df.columns]
            df.index = pd.to_datetime(df["Date"]).dt.date
            failed.clear()
            return {d: {k: _number(df.at[d, k]) for k in FIELDS} for d in days if d in df.index}
        except Exception as exc:  # noqa: BLE001
            if getattr(exc, "code", None) not in (400, 404):    # (a ticker it does not know)
                failed.append(t)
            return None
    return _ask_all(dict(list(asks.items())[:FINVIZ_MAX]), one, 2, say)


def tradier_dividends(names: list[str], token: str | None, get=None) -> tuple[dict[str, dict[date, float]], str]:
    """({ticker: {ex-date: dollars a share}} for those Tradier answered about, "" or why a request failed). Two payments of one day are one."""
    spelled, get, why = {s: t for t in names if (s := tradier_symbol(t))}, get or _get, []
    if not token or not spelled:
        return {}, ""
    asked = sorted(spelled)

    def one(some):
        try:
            body = json.loads(get(DIVIDENDS, {"symbols": ",".join(some)}, {"Authorization": f"Bearer {token}", "Accept": "application/json"})[0])
            out = {}                                             # (one share class of several has the list, the others null)
            each = lambda v: [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, dict)]
            for item in each(body):
                t = spelled.get(str(item.get("request", "")).upper())
                if not t:
                    continue
                out.setdefault(t, {})
                for tables in (table for result in each(item.get("results")) for table in each(result.get("tables"))):
                    for x in each(tables.get("cash_dividends")):
                        dollars = _positive(x.get("cash_amount"))
                        if dollars and x.get("ex_date") and str(x.get("currency_i_d") or "USD").upper() == "USD":
                            d = date.fromisoformat(str(x["ex_date"])[:10])
                            out[t].setdefault(d, set()).add((str(x.get("dividend_type")), dollars))
            return {t: {d: sum(v for _, v in pays) for d, pays in by.items()} for t, by in out.items()}      # (a set: a share class listed twice)
        except Exception as exc:  # noqa: BLE001 - the type only
            why.append(f"{type(exc).__name__}{f' {exc.code}' if getattr(exc, 'code', None) else ''}")
            return {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        got = {t: by for part in pool.map(one, [asked[i:i + PAID_BATCH] for i in range(0, len(asked), PAID_BATCH)]) for t, by in part.items()}
    return got, why[0] if why else ""


def _unpaid(df: pd.DataFrame, paid: dict[date, float], through: date, least: float = PAID_MIN) -> dict[date, tuple[float, date, date]]:
    """{ex-date: (what the days before it have still to be multiplied by, the day before and the day after to compare another source on)} for
    the dividends Yahoo's Adj Close has no step for, or only a small part of one (the regular dividend without the special one)."""
    if not paid or "Adj Close" not in df:
        return {}
    y = df[(df["Close"] > 0) & (df["Adj Close"] > 0)]
    i = pd.DatetimeIndex(y.index)
    y = y.set_axis((i.tz_localize(None) if i.tz is not None else i).normalize())
    y = y[~y.index.duplicated(keep="last") & (y.index <= pd.Timestamp(through))]
    factor, near, out = y["Adj Close"] / y["Close"], pd.Timedelta(days=PAID_NEAR), {}
    for ex, dollars in sorted(paid.items()):
        x = pd.Timestamp(ex)
        before, after = y.index[y.index < x], y.index[y.index >= x]
        if not len(before) or not len(after):
            continue
        share = dollars / float(y["Close"][before[-1]])
        if not least <= share < 0.5:
            continue
        early, late = before[before < x - near], after[after >= x + near]
        a, b = early[-1] if len(early) else before[0], late[0] if len(late) else after[-1]
        have = float(factor[a] / factor[b])                       # 1: no step
        if have - (1 - share) > share / 2:
            out[ex] = ((1 - share) / have, a.date(), b.date())
    return out


def _regular(df: pd.DataFrame, ex: date, dollars: float, through: date, least: float = PAID_MIN) -> bool:
    """Is this dividend like the ones around it in Yahoo's Adj Close: a similar amount, and at a time where one is due but not there?"""
    y = df[(df["Close"] > 0) & (df["Adj Close"] > 0)]
    i = pd.DatetimeIndex(y.index)
    y = y.set_axis((i.tz_localize(None) if i.tz is not None else i).normalize())
    y = y[~y.index.duplicated(keep="last") & (y.index <= pd.Timestamp(through))]
    factor = y["Adj Close"] / y["Close"]
    theirs = ((1 - factor.shift() / factor) * y["Close"].shift())[factor.shift() / factor < 1 - least / 4]
    away = pd.Series(abs((theirs.index - pd.Timestamp(ex)).days), index=theirs.index, dtype=float).sort_values(kind="stable").iloc[:4]
    if len(away) < 3:
        return False
    when = away.index.sort_values()
    apart = float(pd.Series(when).diff().dt.days.min())
    return 0.6 <= dollars / float(theirs[when].median()) <= 1.7 and away.iloc[0] > max(PAID_NEAR, apart / 2)


def paid_lists(names: list[str], token: str | None, get=None) -> tuple[dict[str, dict[date, float]], str]:
    """tradier_dividends() asked once a day for each ticker (one it did not answer about: again after 15 minutes)."""
    if not token:
        return {}, ""
    today = ny_today()
    with _paying:
        ask = [t for t in names if _paid_list.get(t, (None,))[0] != today and _paid_wait.get(t, 0) <= time.monotonic()]
        got, why = tradier_dividends(ask, token, get)
        _paid_list.update({t: (today, by) for t, by in got.items()})
        _paid_wait.update({t: time.monotonic() + APPROX_KEPT for t in ask if t not in got})
        if ask:
            _paid_why[0] = why
        out = {t: _paid_list[t][1] for t in names if _paid_list.get(t, (None,))[0] == today}
        return out, _paid_why[0] if len(out) < len(names) else ""


def merge_dividends(tradier: dict[date, float], yahoo: dict[date, float]) -> dict[date, tuple[float, bool]]:
    """{ex-date: (dollars, both list it)}: Tradier's list with the ones only Yahoo's has. Up to PAID_NEAR days apart they are the same one
    (Tradier's date and amount are kept; both: the amounts are within 2%)."""
    out, left = {ex: (v, False) for ex, v in tradier.items()}, dict(yahoo)
    for ex, v in tradier.items():
        near = min((d for d in left if abs((d - ex).days) <= PAID_NEAR), key=lambda d: abs((d - ex).days), default=None)
        if near is not None:
            out[ex] = (v, abs(left.pop(near) / v - 1) <= 0.02)
    return {**{ex: (v, False) for ex, v in left.items()}, **out}


def missing_dividends(bars: dict[str, pd.DataFrame], token: str | None, finviz: str | None, through: date, path: Path | None = None,
                      get=None, yahoo: dict[str, dict[date, float]] | None = None, least: float = PAID_MIN) -> tuple[dict[str, dict[date, tuple[float, float]]], dict[str, str]]:
    """({ticker: {ex-date: (dollars, what Adj Close before it is multiplied by)}}, {ticker: text for the page}) for the dividends Tradier lists
    and Yahoo lacks: regular ones (_regular()), and others when Finviz's history has them. yahoo: the
    dividends Yahoo itself lists ({ticker: {ex-date: dollars}}), which its Adj Close may not have yet: one both list needs no Finviz.
    least: a dividend under this share of the price is not looked for. Asked again every day, so one Yahoo adds later is not taken off twice."""
    names = [t for t, df in bars.items() if kind(t) == "stock" and tradier_symbol(t) and "Adj Close" in df]
    if not (token or yahoo) or not names:
        return {}, {}
    today, notes = ny_today(), {}
    lists, why = paid_lists(names, token, get)
    waiting = lambda t: _paid_wait.get(t, 0) > time.monotonic()
    with _paying:
        _load(path)
        if why:
            notes["Dividends"] = f"Tradier's list could not be read ({why}): not checked for ones Yahoo lacks"
        both = {t: merge_dividends(lists.get(t, {}), (yahoo or {}).get(t, {})) for t in names if t in lists or t in (yahoo or {})}
        paid = {t: {ex: v for ex, (v, _) in by.items()} for t, by in both.items()}
        lost = {t: found for t in paid if (found := _unpaid(bars[t], paid[t], through, least))}
        usual = {(t, ex) for t, found in lost.items() for ex in found if both[t][ex][1] or _regular(bars[t], ex, paid[t][ex], through, least)}

        def known(t, ex):
            v = _paid.get((t, ex.isoformat()))
            if not v or abs(v["d"] - paid[t][ex]) > 1e-6:
                return None
            old = (today - date.fromisoformat(v["at"])).days
            return v if v["ok"] or (old < 1 if (today - ex).days <= PAID_NEW else old <= PAID_KEEP) else None
        ask = {t: sorted({d for ex, (_, a, b) in found.items() if (t, ex) not in usual and not known(t, ex) for d in (a, b)}) for t, found in lost.items() if not waiting(t)}
        ask = {t: days for t, days in ask.items() if days}
        theirs = finviz_bars(ask, finviz, get)
        _paid_wait.update({t: time.monotonic() + APPROX_KEPT for t in ask if t not in theirs})
        for t, by in theirs.items():
            i = pd.DatetimeIndex(bars[t].index)
            y = bars[t].set_axis((i.tz_localize(None) if i.tz is not None else i).normalize())
            y = y[~y.index.duplicated(keep="last")]
            for ex, (left, a, b) in lost[t].items():
                if a in by and b in by and by[a]["Close"] > 0 and by[b]["Close"] > 0 and (t, ex) not in usual and not known(t, ex):
                    # against Yahoo's adjusted prices, and as traded: a regular dividend of the same days is in Yahoo's, not in Finviz's
                    steps = [by[a]["Close"] / by[b]["Close"] * float(y[c][pd.Timestamp(b)]) / float(y[c][pd.Timestamp(a)]) for c in ("Adj Close", "Close")]
                    _paid[t, ex.isoformat()] = {"d": paid[t][ex], "ok": min(abs(s - left) for s in steps) <= max(0.0005, 0.25 * (1 - left)), "at": today.isoformat()}
        if theirs:
            _save(path)
        out = {}
        for t, found in lost.items():
            yes = {ex: (paid[t][ex], left) for ex, (left, _, _) in found.items() if (t, ex) in usual or (known(t, ex) or {}).get("ok")}
            open_ = [ex for ex, (left, _, _) in found.items() if (t, ex) not in usual and not known(t, ex) and left < 0.99]
            if yes:
                out[t] = yes
                notes[t] = "; ".join(f"Yahoo lacks the ${f'{d:.4f}'.rstrip('0').rstrip('.')} dividend of {ex:%m/%d/%Y}" for ex, (d, _) in yes.items()) + \
                    ": the prices before it are adjusted for it (Tradier's amount" + \
                    (", Finviz has it too)" if not any((t, ex) in usual for ex in yes) else ", like its regular ones)" if all((t, ex) in usual for ex in yes) else ")")
            elif open_:
                notes[t] = f"Yahoo may lack the dividend of {_days(open_)}: Finviz could not be asked, so the prices before it are as Yahoo has them"
        return out, notes


def _lower(df: pd.DataFrame, paid: dict[date, tuple[float, float]]) -> tuple[pd.DataFrame, dict[date, dict]]:
    """(the bars with the Adj Close of the days before each missing dividend lowered by it, those days' rows)."""
    i = pd.DatetimeIndex(df.index)
    days = (i.tz_localize(None) if i.tz is not None else i).normalize()
    factor = pd.Series(1.0, index=df.index)
    for ex, (_, left) in paid.items():
        factor[days < pd.Timestamp(ex)] *= left
    df = df.assign(**{"Adj Close": df["Adj Close"] * factor})
    changed = days < pd.Timestamp(max(paid))
    return df, dict(zip(days[changed].date, df[changed].to_dict("records")))


def _own_days(ticker: str, index) -> list[date]:
    """The trading day of each hourly bar: the exchange's date (a download of many tickers is in UTC). A future's and the dollar
    index's day starts at 6 PM New York the evening before."""
    i = pd.DatetimeIndex(index)
    if i.tz is None or ticker.endswith(("=X", "-USD")):
        return list(i.date)
    if ticker in FOREIGN:
        import exchange_calendars as xc
        return list(i.tz_convert(xc.get_calendar(FOREIGN[ticker]).tz).date)
    i = i.tz_convert(NY)
    return list((i.tz_localize(None) + pd.Timedelta(hours=6)).date if ticker.endswith("=F") or ticker == "DX-Y.NYB" else i.date)


def hourly_bars(asks: dict[str, list[date]], download=None) -> dict[str, dict]:
    """The days made from Yahoo's hourly bars (it keeps about two years of them)."""
    oldest = ny_today() - timedelta(days=HOURLY_DAYS)
    asks = {t: ds for t, days in asks.items() if (ds := [d for d in days if d > oldest])}
    if not asks:
        return {}
    if download is None:
        import yfinance as yf
        download = yf.download
    names, days = list(asks), sorted({d for ds in asks.values() for d in ds})
    out = {}
    try:
        raw = download(names, interval="1h", start=(days[0] - timedelta(days=1)).isoformat(), end=(days[-1] + timedelta(days=1)).isoformat(), group_by="ticker",
                       auto_adjust=False, progress=False, threads=True)
    except Exception:  # noqa: BLE001
        return {}
    for t in names:
        try:
            h = raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw
            h = h.dropna(subset=["Open", "High", "Low", "Close"])
            on = pd.Series(_own_days(t, h.index), index=h.index, dtype=object)
        except Exception:  # noqa: BLE001
            continue
        out[t] = {}
        for d in asks[t]:
            b = h[on == d]
            if len(b):
                out[t][d] = {"Open": float(b["Open"].iloc[0]), "High": float(b["High"].max()), "Low": float(b["Low"].min()),
                             "Close": float(b["Close"].iloc[-1]), "Volume": float(b["Volume"].fillna(0).sum())}
    return out


def yahoo_dividends(ticker: str) -> dict[date, float]:
    import yfinance as yf
    return {pd.Timestamp(d).date(): float(v) for d, v in yf.Ticker(ticker).dividends.items()}


def yahoo_close(ticker: str) -> tuple[date, float] | None:
    """(session, its official close) of Yahoo's last regular price, when that is from a close: until the next session opens."""
    import yfinance as yf
    t = yf.Ticker(ticker)
    t.history(period="1d")
    m = t.get_history_metadata() or {}
    when = m.get("regularMarketTime")
    when = pd.Timestamp(when, unit="s", tz="UTC") if isinstance(when, (int, float)) else pd.Timestamp(when)
    when = when.tz_convert(NY)
    return (when.date(), float(m["regularMarketPrice"])) if when.hour >= 13 and when < pd.Timestamp.now(tz=NY) - pd.Timedelta(minutes=20) else None


def yahoo_first_trade(ticker: str) -> date | None:
    """The first day Yahoo says the ticker traded."""
    import yfinance as yf
    t = yf.Ticker(ticker)
    t.history(period="5d")
    v = (t.get_history_metadata() or {}).get("firstTradeDate")
    if v is None:
        return None
    return (pd.Timestamp(v, unit="s", tz="UTC") if isinstance(v, (int, float)) else pd.Timestamp(v)).date()


# ---- the small file of filled bars: when Yahoo lacks a day for every ticker, a restart does not ask Tradier 550 times again
def _load(path: Path | None) -> None:
    if not path:
        return
    try:
        got = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    with _lock:
        try:
            for t, d in got.pop("_listed", {}).items():
                _listed.setdefault(t, date.fromisoformat(d))
            for t, by in got.pop("_paid", {}).items():
                for ex, v in by.items():
                    if (t, ex) not in _paid or _paid[t, ex]["at"] < v["at"]:
                        date.fromisoformat(v["at"])
                        _paid[t, ex] = {"d": float(v["d"]), "ok": bool(v["ok"]), "at": v["at"]}
            for t, days in got.items():
                for d, row in days.items():
                    date.fromisoformat(row["at"])
                    if row["src"] and ((t, d) not in _memo or _memo[t, d]["at"] < row["at"]):
                        _memo[t, d] = row
        except (AttributeError, KeyError, TypeError, ValueError):  # a damaged file only means asking again
            return


def _fresh(row: dict) -> bool:
    return (ny_today() - date.fromisoformat(row["at"])).days <= (KEEP_NONE_DAYS if row["src"] == "no trades" else KEEP_BAR_DAYS)


def _save(path: Path | None) -> None:
    if not path:
        return
    _load(path)                                                   # another app may have saved since
    with _lock:
        out = {"_listed": {t: d.isoformat() for t, d in _listed.items()}}
        for (t, ex), v in _paid.items():
            out.setdefault("_paid", {}).setdefault(t, {})[ex] = v
        for (t, d), row in _memo.items():
            if row["src"] != APPROX and _fresh(row):              # an approximate bar is asked again: Tradier may have it then
                out.setdefault(t, {})[d] = row
    try:
        tmp = Path(path).with_name(f"{Path(path).name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(out), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


# ---- SPY and QQQ: updateHistData's files
def history_file(ticker: str, token: str | None = None) -> tuple[pd.DataFrame | None, str]:
    """(the ticker's file, oldest day first, "") from HIST_DATA_DIR, the IndexStrats folder beside this repo, or GitHub (token: may read
    IndexStrats; the levels app on Streamlit has no folder); (None, why) without it."""
    name, home = HISTORY_FILES[ticker], Path(__file__).resolve().parents
    folders = [Path(os.environ["HIST_DATA_DIR"]).expanduser()] if os.environ.get("HIST_DATA_DIR") else []
    folders += [up / repo / "data" for up in home[1:3] for repo in ("IndexStrats", "indexstrats", "indestrats")]
    path = next((f / name for f in folders if (f / name).is_file()), None)
    try:
        if path:
            text = path.read_text(encoding="utf-8-sig")
        elif token:
            text = _get(HISTORY_URL + name, {"ref": "main"}, {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw+json"})[0]
        else:
            return None, "no IndexStrats folder here and no INDEXSTRATS_TOKEN"
        df = pd.read_csv(io.StringIO(text))
        df.index = pd.DatetimeIndex(pd.to_datetime(df.pop("Date"), format="%m/%d/%Y"))
        df = df[list(FIELDS)].astype(float).sort_index()
        df = df[~df.index.duplicated(keep="last") & (df > 0).all(axis=1)]
        return (df, "") if len(df) else (None, "it is empty")
    except Exception as exc:  # noqa: BLE001 - the type only: the text can hold the address
        return None, f"{type(exc).__name__}{f' {exc.code}' if getattr(exc, 'code', None) else ''}"


def _spans(factor: pd.Series) -> pd.Series:
    """A number for each day that changes at every ex-dividend date (Adj Close / Close steps there)."""
    out, n, ref = [], 0, None
    for f in factor:
        if ref is not None and abs(f / ref - 1) > 0.0002:
            n, ref = n + 1, None
        ref = ref or f
        out.append(n)
    return pd.Series(out, index=factor.index)


def _from_file(t: str, df: pd.DataFrame, start: date | None, through: date, token, file_token, get, dividends) -> tuple[dict[date, dict], str, str]:
    """({day: row as traded with Adj Close} for each finished day the ticker's history file has, what to say about it or "", what is
    wrong with it or ""). repair() then checks every trading day of the result as for any other ticker.
    The prices and volumes are the file's; df (Yahoo's bars) only gives the first day and the dividend footing: the file is on the one of
    its last full download, and between an ex-dividend date and the next full download (a few days a quarter) its older days are put on
    today's, or the chart would jump by the dividend. A dividend the file has and Yahoo lacks stays the file's (updateHistData checked it with
    a second source; owner, 2026-12-25). The newest two days, and the days the file does not have yet, get the higher of the
    file's, Yahoo's and Tradier's volume: the file's own were written before the volume was final and are corrected by its next update."""
    book, why = history_file(t, file_token)
    said = f"updateHistData's file could not be read ({why}): Yahoo's bars are used" if book is None else ""
    idx = pd.DatetimeIndex(df.index)
    y = df.set_axis((idx.tz_localize(None) if idx.tz is not None else idx).normalize())
    y = y[~y.index.duplicated(keep="last") & (y["Close"] > 0) & (y.index <= pd.Timestamp(through))]
    adjusted = y["Adj Close"].where(y["Adj Close"] > 0, y["Close"]) if "Adj Close" in y else y["Close"]
    factor, rows, wrong = adjusted / y["Close"], {}, ""
    if book is not None:
        book = book[(book.index >= pd.Timestamp(start or (y.index[0] if len(y) else idx.min().date()))) & (book.index <= pd.Timestamp(through))]
        ratio = (adjusted / book["Close"]).dropna()
        if len(ratio) < len(y) // 2:
            said, book = "updateHistData's file has too few of the days: Yahoo's bars are used", book[:0]
        each = ratio                                                     # one odd price at Yahoo does not count; a row written again
        steps = [1.0, *ratio.groupby(_spans(factor[ratio.index])).median()]      # after the ex-dividend date is on the newer footing
        ratio = each.map(lambda x: min(steps, key=lambda k: abs(x / k - 1)))
        ratio = ratio.where((ratio - 1).abs() > 0.0003, 1.0)             # the file's two decimals
        if ((ratio - 1).abs() > FOOTING_MAX).any():
            said, book = "updateHistData's file is on other prices than Yahoo (a split?): Yahoo's bars are used", book[:0]
        inside = (book[["Open", "Close"]].max(axis=1) <= book["High"] * 1.001) & (book[["Open", "Close"]].min(axis=1) >= book["Low"] * 0.999)
        off = [] if book.empty else sorted({*book.index[~inside], *ratio.index[(each / ratio - 1).abs() > PRICE_OFF]})
        if off:                                                          # which of the two is wrong is not known: said in red
            wrong = f"updateHistData's file and Yahoo have different prices, or one makes no sense, on {_days([d.date() for d in off])}"
        for day, r in book.iterrows():
            d, f, k = day.date(), 1.0, 1.0
            if day in ratio.index:
                f, k = float(factor[day]), float(ratio[day])
            elif len(ratio):                                             # Yahoo lacks the day: the side of an ex-dividend date it is on
                f = _factor(df, d, dividends)[0]
                before, after = ratio.index[ratio.index < day], ratio.index[ratio.index > day]
                sides = [(float(factor[i]), float(ratio[i])) for i in [*before[-1:], *after[:1]]] + ([] if len(after) else [(1.0, 1.0)])
                k = min(sides, key=lambda s: abs(s[0] - f))[1]
            rows[d] = {**{c: float(r[c]) * k / f for c in PRICES}, "Volume": float(r["Volume"]), "Adj Close": float(r["Close"]) * min(k, 1.0)}
    newer = sessions(max(rows) + timedelta(days=1), through)[0] if rows else []
    holes = [d for d in sessions(min(rows), max(rows))[0] if d not in rows] if rows else []
    if holes:
        said = f"updateHistData's file lacks {_days(holes)}: taken from Yahoo or the backups"
    if newer:
        said = "; ".join(filter(None, [said, f"updateHistData's file ends {max(rows):%m/%d/%Y}: newer days are Yahoo's"]))
    for d in newer or ([] if rows else [x.date() for x in y.index[-2:]]):
        if pd.Timestamp(d) in y.index:
            r = y.loc[pd.Timestamp(d)]
            if all(r[c] > 0 for c in FIELDS):                            # a broken one is left to the check
                rows[d] = {**{c: float(r[c]) for c in FIELDS}, "Adj Close": float(adjusted[pd.Timestamp(d)])}
    last, today = sorted(rows)[-max(2, min(len(newer), 10)):], ny_today()
    ask = [d for d in last if (t, d, today) not in _newest]
    if ask and token:
        got = tradier_bars({t: ask}, token, get).get(t) or {}
        _newest.update({(t, d, today): got[d]["Volume"] for d in ask if d in got and got[d]["Volume"] > 0})
    for d in last:                                                       # never lowered
        mine = rows[d]["Volume"]
        seen = (float(y["Volume"].get(pd.Timestamp(d), 0)), _newest.get((t, d, today), 0))
        rows[d]["Volume"] = max([mine] + [v for v in seen if mine * (1 + VOLUME_SAME) < v <= mine * VOLUME_JUMP])
    return rows, said, wrong


# ---- the check
def _factor(df: pd.DataFrame, d: date, dividends) -> tuple[float, float]:
    """(Adj Close / Close for the day, the dividend the next session goes without, else 0), from the bars around it."""
    if "Adj Close" not in df:
        return 1.0, 0.0
    f = (df["Adj Close"] / df["Close"]).dropna()
    when = pd.DatetimeIndex(f.index)
    when = (when.tz_localize(None) if when.tz is not None else when).normalize()
    before, after = f[(when < pd.Timestamp(d))], f[(when > pd.Timestamp(d))]
    a, b = float(before.iloc[-1]) if len(before) else None, float(after.iloc[0]) if len(after) else 1.0
    if a is None or abs(a / b - 1) < 1e-6:
        return b, 0.0
    low, high = when[when < pd.Timestamp(d)][-1].date(), when[when > pd.Timestamp(d)][0].date() if len(after) else ny_today()
    try:
        ex = {x: v for x, v in dividends().items() if low < x <= high}
    except Exception:  # noqa: BLE001
        ex = {}
    if ex and max(ex) <= d:                                       # it went ex-dividend that day: already on the newer footing
        return b, 0.0
    return a, max((v for x, v in ex.items() if x > d), default=0.0)


def repair(bars: dict[str, pd.DataFrame], *, token: str | None = None, finviz: str | None = None, through: date | None = None,
           start: date | None = None, path: Path | None = None, hourly: bool = True, fill: bool = True, log=print, get=None,
           download=None, dividends=yahoo_dividends, last_close=yahoo_close, first_trade=None, history: bool = False,
           file_token: str | None = None) -> tuple[dict[str, dict], Report]:
    """Check Yahoo's daily bars as traded ({ticker: Open, High, Low, Close, Volume and maybe Adj Close}) for every session up to
    through (yesterday, New York) and find the missing ones. Returns ({ticker: {day: row with Adj Close}}, Report): the rows to put in
    (put()). start: the first day asked for; with first_trade (yahoo_first_trade) a history that starts later than both is an
    error, and a few days missing right at the start are looked for like any other. fill=False only checks. path: the file of filled bars. history: SPY's and QQQ's finished days from HISTORY_FILES (rows for all
    of them are returned), and the dividends Yahoo lacks for any ticker (missing_dividends(): then the rows of all days before one are returned);
    file_token: reads those files from GitHub where there is no IndexStrats folder."""
    through = through or ny_today() - timedelta(days=1)
    ours = [t for t in bars if history and fill and t in HISTORY_FILES]
    names = [t for t, df in bars.items() if kind(t) and df is not None and (len(df) or t in ours)]
    rep = Report(tickers=len(names), last=through)
    if not names:
        return {}, rep
    book, moved = {}, {}
    if history and fill:
        lost, rep.paid = missing_dividends({t: bars[t] for t in names}, token, finviz, through, path, get)
        for t, paid in lost.items():
            df, moved[t] = _lower(bars[t], paid)
            bars = {**bars, t: df}
    whole = lambda out: {t: {**moved.get(t, {}), **book.get(t, {}), **out.get(t, {})} for t in {**moved, **book, **out}}
    for t in [t for t in ours if t in names]:
        rows, text, wrong = _from_file(t, bars[t], start, through, token, file_token, get, lambda t=t: dividends(t))
        if text:
            rep.files[t] = text
        if wrong:
            rep.wrong[t] = wrong
        if rows:
            book[t], bars = rows, {**bars, t: put(bars[t], rows)}
        elif not bars[t]["Close"].notna().any():
            names.remove(t)
    if not names:
        return {}, rep
    firsts = {t: pd.Timestamp(bars[t].index[0]).date() for t in names}
    rep.first = min(firsts.values())
    oldest = ny_today() - timedelta(days=HOURLY_DAYS)              # foreign indexes: as far back as hourly bars go
    calendar = {c: sessions(rep.first if c == "XNYS" else max(rep.first, oldest), through, c) for c in {FOREIGN.get(t, "XNYS") for t in names}}
    days_of = {t: calendar[FOREIGN.get(t, "XNYS")][0] for t in names}
    for t in set(names) & set(FOREIGN):                           # Yahoo leaves out India's Saturday sessions
        days_of[t] = [d for d in days_of[t] if d.weekday() < 5]
    need = {t: got for t in names if (got := lacking(bars[t], days_of[t], kind(t) == "stock"))}
    edge = set()                                                  # days Yahoo lacks right at the start of the range asked for
    if start and first_trade:
        ahead = {t: [d for d in sessions(max(start, oldest) if t in FOREIGN else start, firsts[t] - timedelta(days=1), FOREIGN.get(t, "XNYS"))[0]
                     if d.weekday() < 5] for t in names if firsts[t] > start}
        late = [t for t, ds in ahead.items() if ds and (kind(t) == "stock" or len(ds) <= 7)]
        _load(path)
        known = len(_listed)
        rep.short = _too_short(late, firsts, start, first_trade)
        if len(_listed) > known:
            _save(path)
        for t in late:
            if t not in rep.short and _listed.get(t) and (ds := [d for d in ahead[t] if d >= _listed[t]]):
                edge |= {(t, d) for d in ds}
                need[t] = {**dict.fromkeys(ds, "missing"), **need.get(t, {})}
    if not need:
        return whole({}), rep
    rep.lacking = {t: [d for d, why in ds.items() if why == "missing"] for t, ds in need.items()}
    rep.lacking = {t: ds for t, ds in rep.lacking.items() if ds}
    if not fill:
        rep.errors = dict(rep.lacking)
        return {}, rep
    with _many if len(need) > 20 else nullcontext():              # a second thread then finds them filled, instead of asking again
        rows, factor, answered = _find(bars, need, through, token, finviz, path, hourly, log, get, download, dividends, last_close)
    out: dict[str, dict] = {}
    for t, ds in need.items():
        exact = calendar[FOREIGN.get(t, "XNYS")][1]
        for d, why in ds.items():
            row = rows.get((t, d))
            if row and row["src"] != "no trades":
                f = (factor.get((t, d)) or _factor(bars[t], d, lambda t=t: dividends(t)))[0]
                out.setdefault(t, {})[d] = {**{k: row[k] for k in FIELDS}, "Adj Close": row["Close"] * f}
                rep.filled[t, d] = row["src"]
            elif not row and (t, d) in edge and answered and kind(t) == "stock":
                pass                                              # Yahoo's first trade is a few days early for some: nobody traded it yet
            elif not row and why == "missing" and exact:
                rep.errors.setdefault(t, []).append(d)
            elif not row and why == "no volume":                  # nobody to ask: an unchanged price is a day without a trade
                x = own_row(bars[t], d)
                if exact and x.get("High") != x.get("Low"):
                    rep.errors.setdefault(t, []).append(d)
    if answered:                                                  # with no backup reached, nobody knows whether the market was open
        _closed_market(rep)
    for t, ds in list(rep.errors.items()):                        # delisted or halted: one line, not one a day
        after = [d for d in days_of[t] if d > _last_bar(bars[t], through)]
        if len(after) >= 3 and set(after) <= set(ds):
            rep.short[t] = f"no prices from any source since {_last_bar(bars[t], through):%m/%d/%Y} (delisted, renamed or halted?)"
            rep.errors[t] = [d for d in ds if d not in after]
            if not rep.errors[t]:
                del rep.errors[t]
    return whole(out), rep


def _find(bars, need, through, token, finviz, path, hourly, log, get, download, dividends, last_close) -> tuple[dict, dict, bool]:
    """repair()'s asking: ({(ticker, day): {"src", Open..Volume} or {"src": "no trades"}}, {(ticker, day): _factor() where known},
    whether Tradier or Finviz answered at all)."""
    _load(path)
    answered = False
    rows: dict[tuple, dict] = {}

    def before(t, d):                                             # Yahoo's close of the day before: a split since the bar was kept changes it
        i = pd.DatetimeIndex(bars[t].index)
        past = bars[t]["Close"][(i.tz_localize(None) if i.tz is not None else i) < pd.Timestamp(d)].dropna()
        return float(past.iloc[-1]) if len(past) else None

    def same_scale(got, now):
        return not now or bool(got.get("ref")) and abs(got["ref"] / now - 1) < 0.02      # found for a range that began that day: asked again
    with _lock:
        for t, ds in need.items():
            for d in ds:
                got = _memo.get((t, d.isoformat()))
                if got and _fresh(got) and same_scale(got, before(t, d)) and \
                        (got["src"] != APPROX or hourly and time.monotonic() - _approx.get((t, d), -APPROX_KEPT) < APPROX_KEPT):
                    rows[t, d] = got
    new = {}

    def left(stock_only=True):
        out = {t: [d for d in ds if (t, d) not in rows and (t, d) not in new] for t, ds in need.items() if not stock_only or kind(t) == "stock"}
        return dict(sorted(((t, ds) for t, ds in out.items() if ds), key=lambda kv: (kv[0] not in ("SPY", "QQQ"), -kv[1][-1].toordinal())))

    def near(t, d):
        df = bars[t]
        i = pd.DatetimeIndex(df.index)
        i = i.tz_localize(None) if i.tz is not None else i
        day = pd.Timestamp(d)
        return pd.concat([df[i < day].iloc[-10:], df[i > day].iloc[:10]]).dropna(subset=["Close"])

    odd, factor, repaid = {}, {}, set()

    def take(t, d, row, src):
        why = valid(row, near(t, d))
        if why == "odd" and (t, d) in odd and _agree(odd[t, d], row):
            why = None                                            # two sources say the same: it was such a day
        if why == "odd":
            odd[t, d] = row
        if why:
            return
        new[t, d] = {**{k: float(row[k]) for k in FIELDS}, "High": max(row[k] for k in PRICES), "Low": min(row[k] for k in PRICES), "src": src}

    ask = left()
    if ask and token:
        if log and len(ask) > 20:
            log(f"Yahoo lacks a day for {len(ask)} tickers: asking Tradier, about {max(1, round(len(ask) / 90))} min")
        got = tradier_bars(ask, token, get, log)
        answered = bool(got)
        for t, ds in ask.items():
            if t not in got:
                continue
            for d in ds:
                row = got[t].get(d)
                if need[t][d] == "no volume" and (row is None or not row["Volume"] > 0):
                    new[t, d] = {"src": "no trades"}
                elif row and row["Volume"] == 0 and valid({**row, "Volume": 1.0}, None) is None:       # nobody traded: a flat candle
                    new[t, d] = {**{k: float(row[k]) for k in FIELDS}, "src": "Tradier"}
                elif row:
                    take(t, d, row, "Tradier")
                    paid = _factor(bars[t], d, lambda t=t: dividends(t))[1] if (t, d) not in new and row["Close"] < row["Low"] else 0
                    if paid:                                      # low by the dividend (below), so far that it is under the day's low
                        take(t, d, {**row, "Close": row["Close"] + paid}, "Tradier")
                        repaid.add((t, d))
    for (t, d) in list(new):                                      # Tradier's close on the day before a dividend is often low by it
        if new[t, d]["src"] == "Tradier":
            factor[t, d] = _factor(bars[t], d, lambda t=t: dividends(t))
    # (off by exactly the dividend: SPY 09/17/2026 760.71, not 762.60; its open, high, low and volume are right)
    before_ex = {k: paid for k, (_, paid) in factor.items() if paid and k not in repaid}
    ask = left()
    for t, d in before_ex:
        ask.setdefault(t, []).append(d)
    if ask and finviz:
        got = finviz_bars({t: sorted(ds) for t, ds in ask.items()}, finviz, get, log)
        answered = answered or bool(got)
        for t, ds in ask.items():
            for d in ds:
                row = got.get(t, {}).get(d)
                if not row:
                    continue
                if (t, d) not in new:
                    take(t, d, row, "Finviz")
                elif valid(row, None) is None:
                    before_ex[t, d] = row["Close"] - new[t, d]["Close"] if abs(row["Close"] / new[t, d]["Close"] - 1) > EX_DIFF else 0.0
    for k, off in before_ex.items():                              # without Finviz: the dividend itself is put back
        if off and new[k]["src"] == "Tradier":
            c = new[k]["Close"] + off
            new[k].update(Close=c, High=max(new[k]["High"], c), Low=min(new[k]["Low"], c))
    ask = {t: ds for t, all_ in left(False).items() if (ds := [d for d in all_ if need[t][d] == "missing"])} if hourly else {}
    if ask:
        for t, by in hourly_bars(ask, download).items():
            for d, row in by.items():
                if not all(row[k] > 0 for k in PRICES) or not (kind(t) == "index" or row["Volume"] > 0):
                    continue
                own = own_row(bars[t], d)                         # what Yahoo's own unfinished row does have is better
                row = {**row, **own}
                if d == through and len(ask) <= 20:               # until the next open its last price is the official close
                    try:
                        got = last_close(t)
                    except Exception:  # noqa: BLE001
                        got = None
                    if got and got[0] == d:
                        row["Close"] = got[1]
                new[t, d] = {**row, "High": max(row[k] for k in PRICES), "Low": min(row[k] for k in PRICES), "src": APPROX}
    today = ny_today().isoformat()
    if new:
        with _lock:
            _memo.update({(t, d.isoformat()): {**row, "at": today, "ref": before(t, d)} for (t, d), row in new.items()})
            _approx.update({k: time.monotonic() for k, row in new.items() if row["src"] == APPROX})
        _save(path)
    rows.update(new)
    return rows, factor, answered


def own_row(df: pd.DataFrame, d: date) -> dict:
    """The values above 0 that Yahoo's row for the day does have ({} without a row)."""
    i = pd.DatetimeIndex(df.index)
    got = df[(i.tz_localize(None) if i.tz is not None else i).normalize() == pd.Timestamp(d)]
    return {k: float(got[k].iloc[-1]) for k in FIELDS if len(got) and got[k].iloc[-1] > 0}


def _last_bar(df: pd.DataFrame, through: date) -> date:
    """The last day up to through with a price."""
    i = pd.DatetimeIndex(df.index)[df["Close"].notna().to_numpy()]
    return max(d for d in i.date if d <= through)


def _closed_market(rep: Report) -> None:
    """A day no source (Tradier or Finviz did answer) has for any of 20 or more tickers is a day the exchange stayed shut (the calendar can be older than that)."""
    n = Counter(d for ds in rep.errors.values() for d in ds)
    have = {d for _, d in rep.filled}
    shut = {d for d, k in n.items() if k >= 20 and k >= 0.95 * rep.tickers and d not in have}
    if shut and all(d < ny_today() - timedelta(days=5) for d in shut):
        rep.errors = {t: ds for t, all_ in rep.errors.items() if (ds := [d for d in all_ if d not in shut])}


def _too_short(late: list[str], firsts: dict, start: date, first_trade) -> dict[str, str]:
    """{ticker: text} for histories that start more than 10 days after the day asked for and after the ticker's first trade."""
    def one(t):
        if t not in _listed:
            try:
                got = first_trade(t)
            except Exception:  # noqa: BLE001
                got = None
            if got:
                _listed[t] = got
        return t, _listed.get(t)
    out = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for t, listed in pool.map(one, late):
            if listed and (firsts[t] - max(listed, start)).days > 10:
                out[t] = f"history cut short: it starts {firsts[t]:%m/%d/%Y}, expected {max(listed, start):%m/%d/%Y}"
    return out


def put(df: pd.DataFrame, rows: dict[date, dict]) -> pd.DataFrame:
    """One ticker's bars with the found rows in place."""
    if not rows:
        return df
    tz = pd.DatetimeIndex(df.index).tz
    add = pd.DataFrame.from_dict({pd.Timestamp(d, tz=tz): r for d, r in rows.items()}, orient="index")
    add = add.reindex(columns=df.columns)
    keep = df[~pd.DatetimeIndex(df.index).normalize().isin(add.index)]
    return pd.concat([keep, add]).sort_index().rename_axis(df.index.name)


def week_from_days(weekly: pd.DataFrame, daily: pd.DataFrame, ticker: str = "") -> pd.DataFrame:
    """Weekly bars (dated Monday) made from the days, every week the days cover (owner, 2026-12-27, as stdist): Yahoo's own bar
    of a week with a dividend in it is adjusted as one, so the days before the ex-date stay too high in it. Yahoo's (`weekly`) only for
    the weeks before the first day, and where its volume says that the days lack one (never SPY and QQQ: their volumes are the history
    files'). Where the days are on another dividend footing (a dividend Yahoo lacks), the weeks before the first day get theirs too."""
    if weekly.empty or daily.empty:
        return weekly
    monday = daily.index.normalize() - pd.to_timedelta(daily.index.weekday, unit="D")
    g = daily.groupby(monday)
    made = pd.DataFrame({"Open": g["Open"].first(), "High": g["High"].max(), "Low": g["Low"].min(), "Close": g["Close"].last(),
                         "Volume": g["Volume"].sum()}).astype(float)
    if daily.index[0].normalize() > made.index[0] + pd.Timedelta(days=0 if len(made) > 1 else 6):
        made = made.iloc[1:]                                      # the days start inside that week
    at = weekly.index.normalize() - pd.to_timedelta(weekly.index.weekday, unit="D")
    volume = weekly["Volume"].groupby(at).sum().reindex(made.index)
    use = ~(volume > made["Volume"] * 1.02) | ~(made["Volume"] > 0)       # also where Yahoo has no such week, or no volume to tell by (an index)
    if ticker in HISTORY_FILES:
        use[:] = True
    ratio = (made[["Open", "High", "Low", "Close"]] / weekly.groupby(at).agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"})
             .reindex(made.index)).iloc[:-1]
    same = (ratio.div(ratio["Close"], axis=0) - 1).abs().le(PAID_MIN).sum(axis=1) >= 3      # the whole bar is off, not one bad price
    off = ratio.index[same & ((ratio["Close"] - 1).abs() > PAID_MIN)]
    if len(off):                                                  # a dividend lowers every week before it, and part of its own week
        use |= made.index <= off[-1] + pd.Timedelta(days=7)
        old = weekly.index < made.index[0]
        weekly = weekly.astype({c: float for c in PRICES})
        weekly.loc[old, list(PRICES)] *= float(ratio["Close"][off[0]])
    use &= made.index >= at[0]
    if len(use):
        use.iloc[-1] = True
    made = made[use]
    return pd.concat([weekly[~at.isin(made.index)], made]).sort_index().rename_axis(weekly.index.name)
