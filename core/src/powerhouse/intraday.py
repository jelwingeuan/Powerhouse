"""Intraday 1-minute and 5-minute bars from your own tape, and the no-lookahead rule.

US names: Finnhub trade prints in the New York regular session (09:30 to 16:00 ET, 13:00 on
a half day). Crypto: Coinbase ticks by UTC day, else Kraken's, chosen bar by bar (a bar is
Coinbase's when Coinbase has a tick in it). Closed days come from the Parquet history, the
rest from the JSONL, read the way bars.py reads them. Nothing is backfilled: history starts
when collection started.

Every Finnhub print counts: trade conditions are not filtered, so a late or average-price
print can set a bar's high or low.

A bar is stamped with its start: the 10:10 bar runs from 10:10:00 to 10:15:00 and closes at 10:15. It holds
o h l c, v (summed print sizes when every print has one, else None: the crypto tickers carry
no trade size), n (prints), asof (its close time), src and ref (its last print's tape record,
for GET /record), never a vendor payload.

The no-lookahead rule: every later desk tool reads intraday bars through bars_until() (or
sessions(), which calls it). It returns only bars that have closed by `until`, built only
from ticks with source_ts <= until AND received_ts <= until. The bar still forming at
`until` is left out, never returned partial. A closed bar is as the tape knew it at
`until`: a print stamped inside it but received later can still change it at a later
`until`, which is what point in time means.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb

from powerhouse.bars import records, ref
from powerhouse.clock import NEW_YORK, regular_hours
from powerhouse.outcomes import _norm, _regular
from powerhouse.watchers import PRICE

STEP = {"1m": 60, "5m": 300}  # seconds per bar
SIZE = {"finnhub": "v"}  # payload field with a print's size; the crypto tickers have none


def _seen(ts: datetime, received: datetime, until: datetime) -> bool:
    """The guard: a tick exists at `until` only once it happened and reached the tape."""
    return ts <= until and received <= until


def _days(data: Path, source: str, first, last) -> list:
    """The UTC day files of a source, JSONL or Parquet, from first (None: all) to last."""
    found = set()
    for folder, pattern in (("tape", "*.jsonl"), ("parquet", "*.parquet")):
        for path in (data / folder / source).glob(pattern):
            try:
                found.add(datetime.strptime(path.stem, "%Y-%m-%d").date())
            except ValueError:
                continue
    return sorted(d for d in found if d <= last and (first is None or d >= first))


def bars_until(data_dir: Path, symbol: str, interval: str, until: datetime, *,
               crypto: bool = False, since: datetime | None = None) -> list[dict]:
    """[{start, start_ny, o, h, l, c, v, n, asof, src, ref}] oldest first: symbol's bars of
    interval ("1m" or "5m") closed by until, from ticks seen by until (and at or after since,
    when given). The only way later milestones may read intraday bars."""
    if interval not in STEP:
        raise ValueError(f"interval must be one of {', '.join(STEP)}")
    step = timedelta(seconds=STEP[interval])
    until = until.astimezone(UTC)
    since = since and since.astimezone(UTC)
    data, sym = Path(data_dir), _norm(symbol)
    names = sorted({sym, sym.replace("-", "/")})
    first = since and since.date() - timedelta(days=1)  # a file holds a tick by its received day
    ticks: dict[str, list] = {}
    compacted = any(next((data / "parquet" / s).glob("*.parquet"), None) for s, _ in PRICE)
    con = duckdb.connect() if compacted else None  # a connection costs ~0.1 s: only for Parquet
    try:
        for (source, feed), field in PRICE.items():
            if (source != "finnhub") != crypto:
                continue
            for d in _days(data, source, first, until.date()):
                for rec in records(data, source, d, names, feed, con=con):
                    try:
                        ts = datetime.fromisoformat(rec["source_ts"]).astimezone(UTC)
                        received = datetime.fromisoformat(rec["received_ts"])
                        price = float(rec["payload"][field])
                        size = rec["payload"].get(SIZE.get(source))
                        size = float(size) if size is not None else None
                    except (TypeError, ValueError, KeyError, AttributeError):
                        continue
                    if not _seen(ts, received, until) or _norm(rec["symbol"]) != sym or (
                            since and ts < since):
                        continue
                    if not crypto and not _regular(ts.replace(second=0, microsecond=0)):
                        continue
                    ticks.setdefault(source, []).append(
                        (ts, received, price, size, ref(source, d, rec["sha256"])))
    finally:
        if con:
            con.close()
    found: dict[datetime, dict] = {}
    for source, _ in PRICE:  # PRICE order: a Coinbase bar before Kraken's
        built: dict[datetime, dict] = {}
        for ts, _, price, size, r in sorted(ticks.get(source, []), key=lambda t: t[:2]):
            start = datetime.fromtimestamp(ts.timestamp() // step.total_seconds()
                                           * step.total_seconds(), UTC)
            if start + step > until:
                continue  # still forming at until
            b = built.get(start)
            if b is None:
                built[start] = b = {"start": start.isoformat(),
                                    "start_ny": start.astimezone(NEW_YORK).isoformat(),
                                    "o": price, "h": price, "l": price, "c": price, "v": 0.0,
                                    "n": 0, "asof": (start + step).isoformat(), "src": source,
                                    "ref": r}
            b["h"], b["l"], b["c"], b["ref"] = max(b["h"], price), min(b["l"], price), price, r
            b["n"] += 1
            b["v"] = None if size is None or b["v"] is None else b["v"] + size
        for start, b in built.items():
            found.setdefault(start, b)
    return [found[s] for s in sorted(found)]


def split_sessions(bars: list[dict], crypto: bool = False) -> list[dict]:
    """[{day, open, close, slots, full, bars}] oldest first: bars grouped by New York
    regular session (UTC day for crypto). slots is how many bars a gapless session has
    (78 five-minute bars on a full day, 42 on a half day); full says it has them all.
    Bars outside the session are dropped."""
    days: dict = {}
    hours: dict = {}
    for b in bars:
        start = datetime.fromisoformat(b["start"]).astimezone(UTC)
        step = datetime.fromisoformat(b["asof"]) - start
        if crypto:
            day = start.date()
            opens = datetime(day.year, day.month, day.day, tzinfo=UTC)
            span = (opens, opens + timedelta(days=1))
        else:
            day = start.astimezone(NEW_YORK).date()
            if day not in hours:
                hours[day] = regular_hours(day)
            span = hours[day]
            if span is None or not span[0] <= start < span[1]:
                continue
        s = days.setdefault(day, {"day": day.isoformat(), "open": span[0].isoformat(),
                                  "close": span[1].isoformat(),
                                  "slots": int((span[1] - span[0]) / step), "bars": []})
        s["bars"].append(b)
    out = [days[d] for d in sorted(days)]
    for s in out:
        s["full"] = len(s["bars"]) == s["slots"]
    return out


def sessions(data_dir: Path, symbol: str, interval: str, before: datetime, *,
             crypto: bool = False, since: datetime | None = None) -> list[dict]:
    """split_sessions() of bars_until(before): only sessions that had ended by before, so
    never today's while it trades. A gappy session (full False) is the caller's to drop."""
    bars = bars_until(data_dir, symbol, interval, before, crypto=crypto, since=since)
    return [s for s in split_sessions(bars, crypto)
            if datetime.fromisoformat(s["close"]) <= before]


def opening_range(session: dict, minutes: int = 15) -> tuple[float, float] | None:
    """(high, low) of a session's first `minutes` (15: the 09:30, 09:35 and 09:40 five-minute
    bars). None until every bar of the range has closed, or when one is missing."""
    bars = session["bars"]
    if not bars:
        return None
    step = (datetime.fromisoformat(bars[0]["asof"])
            - datetime.fromisoformat(bars[0]["start"])).total_seconds()
    end = datetime.fromisoformat(session["open"]) + timedelta(minutes=minutes)
    rows = [b for b in bars if datetime.fromisoformat(b["start"]) < end]
    if (minutes * 60) % step or len(rows) != minutes * 60 // step:
        return None
    return max(b["h"] for b in rows), min(b["l"] for b in rows)
