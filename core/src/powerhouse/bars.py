"""Daily bars from your own tape: OHLC per symbol per day, each with its asof, src and ref.

US names: Finnhub trades in the New York regular session (a half day ends at 13:00 ET), so
a bar is a session. Crypto: Coinbase ticks by UTC day, else Kraken's, the order outcomes.py
takes closes in. Closed days come from the Parquet history (compact.py), the rest from the
JSONL; a tick counts on the day of its source_ts, whichever file holds it, and only up to
`now`. Nothing is backfilled: history starts when collection started. A bar holds numbers,
its asof (its close's source_ts), src (the tape source) and ref (the close's tape record,
for GET /record), never a vendor payload.
"""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb

from powerhouse.clock import NEW_YORK
from powerhouse.outcomes import _norm, _regular
from powerhouse.watchers import PRICE

SHA = 16  # hex digits of a record's sha256 in its ref
KEYS = ("source", "feed", "no_train", "purge_on_cancel", "source_ts", "received_ts", "symbol")


def ref(source: str, day: date, sha: str) -> str:
    """A tape record's reference: its source, its file's UTC day and its sha256 prefix."""
    return f"tape:{source}:{day.isoformat()}:{sha[:SHA]}"


def records(data_dir: Path, source: str, day: date, symbols=None, feed: str | None = None,
            sha: str | None = None, con=None):
    """The records of one tape day file of a source, as written: from its Parquet file once
    compacted, else its JSONL. Only `symbols` (as on the tape), `feed` and a sha256 prefix."""
    data = Path(data_dir)
    pq = data / "parquet" / source / f"{day.isoformat()}.parquet"
    if pq.exists():
        own = con is None
        con = con or duckdb.connect()
        try:
            rows = con.execute(
                f"SELECT {', '.join(KEYS)}, CAST(payload AS VARCHAR), sha256 FROM read_parquet(?)"
                " WHERE (? IS NULL OR list_contains(?, symbol)) AND (? IS NULL OR feed = ?)"
                " AND (? IS NULL OR starts_with(sha256, ?))",
                [pq.as_posix(), symbols, symbols, feed, feed, sha, sha]).fetchall()
            return [dict(zip(KEYS, r[:7]), payload=json.loads(r[7]), sha256=r[8]) for r in rows]
        except (duckdb.Error, ValueError):  # a bad Parquet file: its JSONL is never deleted
            pass
        finally:
            if own:
                con.close()
    need = [f'"symbol":{json.dumps(s, ensure_ascii=False)}' for s in symbols or ()]
    out = []
    try:
        with open(data / "tape" / source / f"{day.isoformat()}.jsonl", encoding="utf-8") as f:
            for line in f:
                if (need and not any(n in line for n in need)) or (
                        feed and f'"feed":"{feed}"' not in line) or (
                        sha and f'"sha256":"{sha}' not in line):
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:  # a torn last line
                    continue
                if (not symbols or rec.get("symbol") in symbols) and (
                        not feed or rec.get("feed") == feed):
                    out.append(rec)
    except FileNotFoundError:
        pass
    return out


def daily(data_dir: Path, symbol: str, crypto: bool, frm: date, to: date,
          now: datetime) -> list[dict]:
    """[{day, o, h, l, c, asof, src, ref}] oldest first, days frm to to (New York sessions,
    or UTC days for crypto), from ticks at or before now."""
    return daily_many(data_dir, [symbol], crypto, frm, to, now)[_norm(symbol)]


def daily_many(data_dir: Path, symbols: list[str], crypto: bool, frm: date, to: date,
               now: datetime) -> dict[str, list[dict]]:
    """daily() for several symbols in one read of the tape, keyed by the normalised symbol."""
    wanted = {_norm(s) for s in symbols}
    names = sorted({n for s in wanted for n in (s, s.replace("-", "/"))})
    found: dict[tuple[str, str], dict] = {}  # (symbol, source) -> {day: bar}
    con = duckdb.connect()
    try:
        for (source, feed), field in PRICE.items():
            if (source != "finnhub") != crypto:
                continue
            d = frm - timedelta(days=1)  # a file holds a tick by its received day
            while d <= min(to + timedelta(days=1), now.astimezone(UTC).date()):
                for rec in records(data_dir, source, d, names, feed, con=con):
                    try:
                        ts = datetime.fromisoformat(rec["source_ts"]).astimezone(UTC)
                        price = float(rec["payload"][field])
                        sym = _norm(rec["symbol"])
                    except (TypeError, ValueError, KeyError):
                        continue
                    if ts > now or datetime.fromisoformat(rec["received_ts"]) > now:
                        continue  # not on the tape yet at now
                    if crypto:
                        day = ts.date()
                    elif _regular(ts.replace(second=0, microsecond=0)):
                        day = ts.astimezone(NEW_YORK).date()
                    else:
                        continue
                    if not frm <= day <= to or sym not in wanted:
                        continue
                    bars = found.setdefault((sym, source), {})
                    b = bars.get(day)
                    if b is None:
                        bars[day] = b = {"o": price, "h": price, "l": price, "c": price,
                                         "first": ts, "last": ts, "src": source,
                                         "ref": ref(source, d, rec["sha256"])}
                    b["h"], b["l"] = max(b["h"], price), min(b["l"], price)
                    if ts < b["first"]:
                        b["first"], b["o"] = ts, price
                    if ts >= b["last"]:
                        b["last"], b["c"], b["ref"] = ts, price, ref(source, d, rec["sha256"])
                d += timedelta(days=1)
    finally:
        con.close()
    result = {}
    for sym in wanted:
        out = {}
        for source, _ in PRICE:  # PRICE order: Coinbase's day before Kraken's
            for day, b in found.get((sym, source), {}).items():
                out.setdefault(day, b)
        result[sym] = [{"day": day.isoformat(), "o": b["o"], "h": b["h"], "l": b["l"],
                        "c": b["c"], "asof": b["last"].isoformat(timespec="seconds"),
                        "src": b["src"], "ref": b["ref"]} for day, b in sorted(out.items())]
    return result


def extremes(data_dir: Path, symbol: str, crypto: bool, start: datetime, end: datetime,
             now: datetime) -> tuple | None:
    """(low, high, n, src) of symbol's prices on the tape from start to end, both included,
    as on the tape by now: US names from regular-session Finnhub prints, crypto from Coinbase
    else Kraken (the first source with any). None when the tape has none."""
    names = sorted({_norm(symbol), _norm(symbol).replace("-", "/")})
    con = duckdb.connect()
    try:
        for (source, feed), field in PRICE.items():
            if (source != "finnhub") != crypto:
                continue
            lo = hi = None
            n = 0
            d = start.astimezone(UTC).date()  # a file holds a tick by its received day
            while d <= min(end.astimezone(UTC).date() + timedelta(days=1),
                           now.astimezone(UTC).date()):
                for rec in records(data_dir, source, d, names, feed, con=con):
                    try:
                        ts = datetime.fromisoformat(rec["source_ts"]).astimezone(UTC)
                        price = float(rec["payload"][field])
                        late = datetime.fromisoformat(rec["received_ts"]) > now
                    except (TypeError, ValueError, KeyError):
                        continue
                    if late or not start <= ts <= end or (
                            not crypto and not _regular(ts.replace(second=0, microsecond=0))):
                        continue
                    lo, hi, n = min(price, lo or price), max(price, hi or price), n + 1
                d += timedelta(days=1)
            if n:
                return lo, hi, n, source
    finally:
        con.close()
    return None
