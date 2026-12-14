"""Fill due +1/+5/+20 outcome slots from closes on the tape; a missing price is never invented.

+N is the close of that session: the last regular-session Finnhub trade of the New York
day, else moomoo's last snapshot in its market's regular session (HK names: HKEX, moomoo
only), else for crypto the last Coinbase or Kraken tick of the UTC day. A slot is tried once,
the day after it falls due, when its tape day is complete; with no close it stays pending
(value NULL) with note "no price source". Closes after a split in <data>/splits.yaml
({SYMBOL: [{date: 2026-12-01, ratio: "4:1"}]}) are multiplied back to the call day's
shares, so they compare with the price the call saw. That price is the call's quote input,
from quote(): the symbol's last tick on the tape when the call was made.
"""

import json
import logging
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import yaml

from powerhouse.clock import NEW_YORK, session_state
from powerhouse.watchers import EQUITY, PRICE

log = logging.getLogger(__name__)

NO_PRICE = "no price source"
QUOTE_DAYS = 4  # tape days before today a quote may come from: a long weekend


def _norm(symbol: str) -> str:
    return str(symbol).strip().upper().replace("/", "-")  # Kraken's BTC/USD is BTC-USD


@lru_cache(maxsize=4096)
def _regular(minute: datetime) -> bool:
    return session_state("us_equity", minute) == "regular"


def _ratio(r) -> float:
    if isinstance(r, str) and ":" in r:
        new, old = r.split(":")
        return float(new) / float(old)
    return float(r)


def _splits(data: Path) -> dict[str, list[tuple[date, float]]]:
    """{SYMBOL: [(date, ratio)]}; raises on a file that's there but unusable."""
    try:
        doc = yaml.safe_load((data / "splits.yaml").read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        return {}
    return {
        _norm(sym): [(date.fromisoformat(str(s["date"])), _ratio(s["ratio"])) for s in items]
        for sym, items in doc.items()
    }


def _closes(path: Path, feed: str, field: str, equity: bool, only=()) -> dict[str, tuple]:
    """{symbol: (last price, its source_ts)} in one tape day file; equities only from their
    market's regular session. `only`: skip lines that don't mention one of these strings."""
    from powerhouse.bars import _session_day  # bars imports this module

    closes = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if only and not any(s in line for s in only):
                    continue
                try:
                    rec = json.loads(line)
                    if rec["feed"] != feed or not rec["symbol"]:
                        continue
                    if equity:
                        ts = datetime.fromisoformat(rec["source_ts"]).astimezone(UTC)
                        if _session_day(_norm(rec["symbol"]), ts) is None:
                            continue
                    closes[_norm(rec["symbol"])] = float(rec["payload"][field]), rec["source_ts"]
                except (ValueError, KeyError, TypeError):  # a torn last line, a bad record
                    continue
    except FileNotFoundError:
        pass
    return closes


def quote(data_dir: Path, symbol: str, now: datetime) -> dict:
    """A call's price input: the symbol's last tick on the tape, today's UTC file or the
    QUOTE_DAYS before it. Equities count regular-session prices only, so before the open it
    is the last session's close. With none, the input says so: a price is never invented."""
    data, sym, stamp = Path(data_dir), _norm(symbol), now.isoformat()
    day = now.astimezone(UTC).date()
    for back in range(QUOTE_DAYS + 1):
        name = f"{day - timedelta(days=back)}.jsonl"
        for (source, feed), field in PRICE.items():
            path = data / "tape" / source / name
            hit = _closes(path, feed, field, source in EQUITY, (sym, sym.replace("-", "/")))
            if sym in hit:
                return {"source": f"{source} quote", "fetched_at": stamp, "as_of": hit[sym][1],
                        "payload": {"symbol": sym, "price": hit[sym][0]}}
    return {"source": "quote", "fetched_at": stamp, "as_of": None,
            "payload": {"symbol": sym, "price": None, "note": NO_PRICE}}


def fill_due(journal, data_dir: Path, today: date) -> int:
    """Try each untried slot due before `today` (UTC); returns how many were filled."""
    data = Path(data_dir)
    try:
        splits = _splits(data)
    except Exception as e:  # unknown splits would store wrong closes: fill nothing until fixed
        log.error("splits.yaml unusable, outcomes wait: %r", e)
        return 0
    days: dict[tuple[str, str], dict[str, float]] = {}
    due = journal.db.execute(
        "SELECT o.call_id, o.horizon, o.due_day, c.subject, c.ts FROM outcomes o"
        " JOIN calls c ON c.id = o.call_id"
        " WHERE o.filled_ts IS NULL AND o.note IS NULL AND o.due_day < ?",
        (today.isoformat(),),
    ).fetchall()
    filled = 0
    with journal.db:
        for call_id, horizon, due_day, subject, ts in due:
            symbol = _norm(subject or "")
            found = None
            for (source, feed), field in PRICE.items():
                if (source, due_day) not in days:
                    path = data / "tape" / source / f"{due_day}.jsonl"
                    days[source, due_day] = _closes(path, feed, field, source in EQUITY)
                if symbol in days[source, due_day]:
                    found = source, days[source, due_day][symbol][0]
                    break
            key = (call_id, horizon)
            if not found:
                journal.db.execute(
                    "UPDATE outcomes SET note = ? WHERE call_id = ? AND horizon = ?",
                    (NO_PRICE, *key),
                )
                continue
            source, close = found
            called = datetime.fromisoformat(ts).astimezone(NEW_YORK).date()
            factor = 1.0
            for day, ratio in splits.get(symbol, []):
                if called < day <= date.fromisoformat(due_day):
                    factor *= ratio
            note = f"{source} close {close:g}" + (f" · split x{factor:g}" if factor != 1 else "")
            journal.db.execute(
                "UPDATE outcomes SET filled_ts = ?, value = ?, note = ? WHERE call_id = ?"
                " AND horizon = ?",
                (datetime.now(UTC).isoformat(), close * factor, note, *key),
            )
            filled += 1
    return filled
