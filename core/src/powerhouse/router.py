"""One router for every alert: outbox rows move from 'queued' to 'ready', 'held' or 'suppressed'.

P0 is ready in every mode but FULL_STOP. P1 is held in quiet hours and in PAUSE_ALERTS,
then routed again; P2 stays held for the hourly digest; P3 is journal only. The delivery
side sends what is 'ready' and marks it 'delivered' (with delivered_ts), later 'acked'.
"""

import logging
import sqlite3
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from powerhouse.health import OUTBOX

log = logging.getLogger(__name__)

NEW_YORK = ZoneInfo("America/New_York")
COLUMNS = {
    "instrument": "TEXT",
    "event": "TEXT",
    "trading_day": "TEXT",
    "status": "TEXT DEFAULT 'queued'",  # queued|ready|held|suppressed|delivered|acked
    "channel": "TEXT",
    "acked_ts": "TEXT",
    "receipt": "TEXT",
}
COOLDOWN = timedelta(hours=2)  # per ticker
DESK = ("trigger fired", "flat by")  # your plan's own trigger and flat_by: never cooled down
P1_PER_HOUR = 5
P1_EXPIRE = timedelta(hours=12)  # a held P1 still waiting after this is dropped
STORM_WINDOW = timedelta(minutes=10)
STORM_OVER = 10  # P1 candidates in the window
STORM_SHARE = 0.2  # of the watchlist at once...
STORM_NAMES = 3  # ...and never fewer names than this, so a tiny watchlist can't storm
QUIET = (time(22), time(7))
STORM_EVENT = "possible data problem or market-wide event"


def open_outbox(data_dir: Path) -> sqlite3.Connection:
    """state/state.db with the outbox migrated: the router's columns and the dedupe index."""
    state = Path(data_dir) / "state"
    state.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(state / "state.db")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute(OUTBOX)
    have = {row[1] for row in db.execute("PRAGMA table_info(outbox)")}
    with db:
        for name, kind in COLUMNS.items():
            if name not in have:
                db.execute(f"ALTER TABLE outbox ADD COLUMN {name} {kind}")
        if "status" not in have:  # rows from before the router are history: never sent now
            db.execute("UPDATE outbox SET status = 'suppressed'")
        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS outbox_dedupe"
            " ON outbox(instrument, event, trading_day)"
        )
    return db


def age(seconds: float | None) -> str:
    if seconds is None:
        return "age unknown"
    s = max(0, int(seconds))
    return (f"{s}s" if s < 60 else f"{s // 60}m" if s < 3600 else f"{s // 3600}h" if s < 86400
            else f"{s // 86400}d")


def insert_alert(
    db: sqlite3.Connection,
    priority: str,
    kind: str,
    instrument: str | None,
    event: str,
    text: str,
    source: str,
    age_s: float | None,
    now: datetime | None = None,
) -> int | None:
    """Queue "instrument · event / text (why I get it) / source · age / J-row".

    A repeat of (instrument, event, trading day of the event) is dropped: None.
    """
    now = now or datetime.now(UTC)
    day = (now - timedelta(seconds=age_s or 0)).astimezone(NEW_YORK).date().isoformat()
    head = f"{instrument} · {event}" if instrument else event
    with db:
        cur = db.execute(
            "INSERT OR IGNORE INTO outbox(created_ts, priority, kind, instrument, event,"
            " trading_day, text) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (now.astimezone(UTC).isoformat(), priority, kind, instrument, event, day,
             f"{head}\n{text}\n{source} · {age(age_s)}\nJ-"),
        )
        if not cur.rowcount:
            return None
        db.execute("UPDATE outbox SET text = text || id WHERE id = ?", (cur.lastrowid,))
    return cur.lastrowid


def quiet_hours(data_dir: Path) -> tuple[time, time]:
    """config.yaml's quiet_hours "HH:MM-HH:MM" in the OS local time zone; else 22:00-07:00."""
    try:
        doc = yaml.safe_load((Path(data_dir) / "config.yaml").read_text(encoding="utf-8"))
        text = (doc or {}).get("quiet_hours")
        if text is None:
            return QUIET
        start, end = str(text).split("-")
        return time.fromisoformat(start.strip()), time.fromisoformat(end.strip())
    except FileNotFoundError:
        return QUIET
    except Exception as e:  # a hand edit gone wrong: the default until it's fixed
        log.warning("config.yaml quiet_hours unusable, using 22:00-07:00: %r", e)
        return QUIET


def in_quiet(now: datetime, window: tuple[time, time]) -> bool:
    start, end = window
    t = now.astimezone().time()  # the OS local time zone
    return start <= t < end if start <= end else t >= start or t < end


def _ts(text: str) -> datetime:
    t = datetime.fromisoformat(text)
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def route(row: dict, state: dict, now: datetime) -> str | None:
    """'ready', 'held' or 'suppressed' for one row; None leaves it queued (FULL_STOP).

    row: priority, kind, event, instrument, created. state: modes, quiet, storm, sent ({ticker: last
    push}), p1 (P1 pushes in the last hour).
    """
    modes, priority = state["modes"], row["priority"]
    if "FULL_STOP" in modes:
        return None
    if priority == "P0":
        return "ready"
    if priority == "P2":
        return "held"  # the hourly digest
    if priority != "P1":
        return "suppressed"  # P3: journal only
    last = state["sent"].get(row["instrument"])
    if row.get("kind") == "plan" and (row.get("event") or "").startswith(DESK):
        last = None  # it follows "near your entry" on the same name by design
    if state["storm"] or now - row["created"] > P1_EXPIRE or (last and now - last < COOLDOWN):
        return "suppressed"
    if "PAUSE_ALERTS" in modes or in_quiet(now, state["quiet"]) or state["p1"] >= P1_PER_HOUR:
        return "held"
    return "ready"


def route_pending(db: sqlite3.Connection, now: datetime, modes: frozenset, cfg: dict) -> bool:
    """Route queued rows, and held P1s again. cfg: quiet (start, end), watchlist.

    True when this call raised the storm alert, so the caller trips PAUSE_ALERTS.
    """
    if "FULL_STOP" in modes:
        return False
    window = (now - STORM_WINDOW).astimezone(UTC).isoformat()
    (recent,) = db.execute(
        "SELECT COUNT(*) FROM outbox WHERE priority = 'P1' AND created_ts >= ?", (window,)
    ).fetchone()
    queued = db.execute("SELECT instrument FROM outbox WHERE status = 'queued' AND priority = 'P1'")
    watchlist = set(cfg["watchlist"])
    hit = {i for (i,) in queued} & watchlist
    storm = recent > STORM_OVER or len(hit) >= max(STORM_NAMES, STORM_SHARE * len(watchlist))
    active = db.execute(
        "SELECT 1 FROM outbox WHERE kind = 'storm' AND created_ts >= ?", (window,)
    ).fetchone()
    # While alerts stay paused (the first storm trips the pause) a long event raises no
    # second storm alert; its P1s still fold.
    raised = storm and not active and "PAUSE_ALERTS" not in modes
    if raised:
        why = f"{max(recent, len(hit))} signals in 10 min, alerts paused until you re-arm"
        insert_alert(db, "P0", "storm", None, STORM_EVENT, why, "router", 0, now)

    state = {"modes": modes, "quiet": cfg["quiet"], "storm": storm or bool(active)}
    state["sent"], state["p1"] = {}, 0
    since = (now - timedelta(days=1)).astimezone(UTC).isoformat()
    for instrument, priority, status, created, delivered in db.execute(
        "SELECT instrument, priority, status, created_ts, delivered_ts FROM outbox"
        " WHERE priority IN ('P0', 'P1') AND status IN ('ready', 'delivered', 'acked')"
        " AND created_ts >= ?",
        (since,),
    ).fetchall():
        at = now if status == "ready" else _ts(delivered or created)
        if instrument:
            state["sent"][instrument] = max(state["sent"].get(instrument, at), at)
        state["p1"] += priority == "P1" and now - at < timedelta(hours=1)

    rows = db.execute(
        "SELECT id, priority, kind, event, instrument, created_ts, status FROM outbox"
        " WHERE status = 'queued' OR (status = 'held' AND priority = 'P1') ORDER BY id"
    ).fetchall()
    with db:
        for id_, priority, kind, event, instrument, created, old in rows:
            row = {"priority": priority, "kind": kind, "event": event, "instrument": instrument,
                   "created": _ts(created)}
            new = route(row, state, now)
            if new == "ready":
                if instrument:
                    state["sent"][instrument] = now
                state["p1"] += priority == "P1"
            if new and new != old:
                db.execute(  # an ack from the app may land between the read and here
                    "UPDATE outbox SET status = ? WHERE id = ? AND status = ?", (new, id_, old)
                )
    return bool(raised)
