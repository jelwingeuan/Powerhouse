"""Monty's public breadth and uptrend CSVs, keyless, fetched at most once a day after the close.

The same two files the posture skills read (market-breadth-analyzer, uptrend-analyzer): the
breadth index by day, and the uptrend ratio by day for all stocks and for 11 sectors. Each
CSV is fetched once per trading day, from FETCH_AT New York time, through the core's net
client. Every row goes on the tape as a point-in-time record (its date's close as
source_ts, the fetch as received_ts), and only rows that are new or changed since the tape
last saw them: a revised row is a new record, never an edit, so the tape keeps what was
known when. Each good fetch also tapes a "fetch" record, so a restart knows the day's
fetch is done. No data licence is stated: personal use only, no_train, no relaying.
"""

import asyncio
import csv
import hashlib
import io
import json
import logging
import os
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from powerhouse import collectors
from powerhouse.clock import NEW_YORK, add_trading_days

SOURCE = "monty"
# feed: (URL, the columns a row must have, its key column, its symbol column or None)
FILES = {
    "breadth": ("https://tradermonty.github.io/market-breadth-analysis/market_breadth_data.csv",
                ("Date", "Breadth_Index_8MA"), "Date", None),
    "uptrend": ("https://raw.githubusercontent.com/tradermonty/uptrend-dashboard/main/data/"
                "uptrend_ratio_timeseries.csv", ("worksheet", "date", "ratio"), "date",
                "worksheet"),
}
FETCH_AT = time(18, 0)  # New York, on trading days: after the close and the files' update
CHECK_S = 3600.0  # how often the loop looks again (and the retry after a failed fetch)
CLOSE = time(16, 0)

log = logging.getLogger(__name__)


def now() -> datetime:
    return datetime.now(UTC)


def due(at: datetime) -> datetime:
    """The latest fetch moment at or before `at`: FETCH_AT on the last trading day."""
    ny = at.astimezone(NEW_YORK)
    day = add_trading_days(ny.date() + timedelta(days=1), -1)  # the last trading day <= today
    if day == ny.date() and ny.time() < FETCH_AT:
        day = add_trading_days(day, -1)
    return datetime.combine(day, FETCH_AT, NEW_YORK).astimezone(UTC)


def close_ts(day: str) -> str:
    """A row's date as its New York close, in UTC: the moment its values are as of."""
    return datetime.combine(date.fromisoformat(day), CLOSE, NEW_YORK).astimezone(UTC).isoformat()


def parse(feed: str, body: bytes) -> list[tuple[str | None, str, dict]]:
    """(symbol, source_ts, row) per usable row, every column kept as text. ValueError when a
    needed column is missing (the file changed shape): nothing of it is taped."""
    _, need, key, sym = FILES[feed]
    reader = csv.DictReader(io.StringIO(body.decode("utf-8-sig")))
    names = [(n or "").strip() for n in reader.fieldnames or []]
    if missing := sorted(set(need) - set(names)):
        raise ValueError(f"{feed} CSV lacks {', '.join(missing)}")
    reader.fieldnames = names
    out = []
    for raw in reader:
        row = {k: (v or "").strip() for k, v in raw.items() if k}
        try:
            source_ts = close_ts(row[key])
        except ValueError:  # a row without a date can't be placed in time
            continue
        out.append((row[sym] if sym else None, source_ts, row))
    return out


def _digest(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def latest(data_dir: Path, until: datetime | None = None) -> tuple[dict, dict]:
    """From the tape, as known at `until` (default: everything): ({(feed, symbol, date):
    record}, the newest version of each row; {feed: received_ts of its last good fetch})."""
    rows, fetched = {}, {}
    for path in sorted((Path(data_dir) / "tape" / SOURCE).glob("*.jsonl")):
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                    received = datetime.fromisoformat(rec["received_ts"])
                except (ValueError, KeyError, TypeError):  # a torn last line
                    continue
                if until is not None and received > until:
                    continue
                if rec["feed"] == "fetch":
                    fetched[rec["payload"]["file"]] = rec["received_ts"]
                elif rec["feed"] in FILES:
                    key = rec["payload"].get(FILES[rec["feed"]][2])
                    rows[rec["feed"], rec["symbol"], key] = rec  # later lines are newer
    return rows, fetched


def store(tape, feed: str, body: bytes, known: dict, received: str | None = None) -> int:
    """Tapes the rows of one fetched CSV that are new or changed, then its fetch record, all
    received at `received` (default: now). known: {(feed, symbol, date): digest}, updated in
    place. Returns the rows taped."""
    new = 0
    rows = parse(feed, body)
    for symbol, source_ts, row in rows:
        key, digest = (feed, symbol, row[FILES[feed][2]]), _digest(row)
        if known.get(key) != digest:
            tape.append(SOURCE, feed, symbol, source_ts, row, received)
            known[key] = digest
            new += 1
    last = max((r[FILES[feed][2]] for _, _, r in rows), default=None)
    tape.append(SOURCE, "fetch", None, None, {
        "file": feed, "rows": len(rows), "new": new, "last": last,
        "sha256": hashlib.sha256(body).hexdigest()}, received)
    return new


async def run(net, tape, health, cfg: dict, stop) -> None:
    data = Path(os.environ["PH_DATA_DIR"])
    rows, fetched = await asyncio.to_thread(latest, data)
    known = {k: _digest(r["payload"]) for k, r in rows.items()}
    last = {f: datetime.fromisoformat(ts) for f, ts in fetched.items()}
    if len(last) == len(FILES):
        health.beat(SOURCE, min(last.values()))  # silence counts from the last good fetch
    while True:
        moment = due(now())
        for feed, (url, *_) in FILES.items():
            if feed in last and last[feed] >= moment:
                continue  # this one's fetch is done for the day
            try:
                status, _, body = await net.get(url, SOURCE)
                if status != 200:
                    log.warning("monty %s HTTP %s", feed, status)
                    continue
                at = now()
                n = store(tape, feed, body, known, at.isoformat())
                last[feed] = at
                log.info("monty %s: %d new or changed row(s)", feed, n)
            except Exception as e:  # a bad fetch waits for the next check
                log.warning("monty %s: %r", feed, e)
        if len(last) == len(FILES) and min(last.values()) >= moment:
            health.beat(SOURCE, min(last.values()))
        if await collectors.wait(stop, CHECK_S):
            return
