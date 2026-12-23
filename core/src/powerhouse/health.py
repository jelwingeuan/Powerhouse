"""Watchdog: feeds heartbeat here; one silent past its cadence goes blind and queues a P0.

From the start on, with no exception: a feed that never ticked is "starting" for its first
minutes, and blind when its own cadence says so. One whose collector knows its source is shut
(down(): OpenD closed or signed out) is blind sooner, after DOWN_S.
"""

import json
import logging
import os
import sqlite3
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

from powerhouse.clock import NEW_YORK, add_trading_days, session_state
from powerhouse.feeds import load_feeds

log = logging.getLogger(__name__)

OUTBOX = (
    "CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY, created_ts TEXT,"
    " priority TEXT, kind TEXT, text TEXT, dedupe_key TEXT UNIQUE, delivered_ts TEXT)"
)
# The cadence key for each US equity session. Crypto feeds set all three keys alike.
CADENCE_KEY = {"regular": "regular", "pre": "extended", "post": "extended", "closed": "closed"}
STARTING_S = 600  # with no tick yet since a start or a sign-in: "starting", at most this long
DOWN_S = 180  # known to be shut this long after its last tick (or the start): blind
AWAKE_S = 120  # after the computer slept, feeds get this long to tick before any goes blind
NET = "check your internet connection"  # what to do about a silent feed, unless it knows better


def _age(seconds: float) -> str:
    h, rest = divmod(int(seconds), 3600)
    m, s = divmod(rest, 60)
    return f"{h}h {m}m" if h else f"{m}m {s}s" if m else f"{s}s"


class Health:
    def __init__(self, data_dir: Path, cadence: dict[str, dict[str, int]], now=None):
        """cadence: {feed: {"regular": s, "extended": s, "closed": s}} of allowed silence.

        None means no limit: the feed can't go blind in that session. A daily feed sets
        {"trading_days": n} instead: blind at the end of the nth New York trading day after
        the one its silence started on.
        """
        self.state = Path(data_dir) / "state"
        self.cadence = cadence
        self.now = now or (lambda: datetime.now(UTC))
        self.started = self.now()
        self.last: dict[str, datetime] = {}
        self.woke: dict[str, datetime] = {}
        self.new = set(cadence)  # no tick yet since the start, or since it woke or restarted
        self.shut: set[str] = set()  # their collectors know the source is down
        self.hold = self.started  # nothing goes blind before this
        self.blind: set[str] = set()
        self.idling: set[str] = set()
        self.fix: dict[str, str] = {}  # what the owner can do once this feed is blind
        # Optional feeds with no key: never watched, so never blind.
        self.off = [n for n, c in load_feeds().items() if c["enabled"] and c["env"]
                    and not os.environ.get(c["env"]) and n not in cadence]

    def beat(self, feed: str, ts: datetime | None = None) -> None:
        self.last[feed] = ts or self.now()
        self.new.discard(feed)
        if feed in self.blind:
            self.blind.discard(feed)
            log.info("%s recovered, ticking again", feed)

    def idle(self, feed: str) -> None:
        """Nothing to watch (an empty watchlist), so the feed can't go blind."""
        self.idling.add(feed)
        self.blind.discard(feed)

    def wake(self, feed: str) -> None:
        """Watching again: silence counts from now, not from before the feed idled."""
        if feed in self.idling:
            self.idling.discard(feed)
            self.woke[feed] = self.now()
            self.new.add(feed)

    def down(self, feed: str, fix: str) -> None:
        """Its source is shut, not just quiet: blind in DOWN_S, whatever its cadence allows."""
        self.fix[feed] = fix
        self.shut.add(feed)

    def restart(self, feed: str, fix: str) -> None:
        """Its source is back (the owner signed in): not blind, its first minutes start now. One
        still waiting for its first tick gets no new ones, so a source that comes and goes
        without a tick does go blind."""
        self.fix[feed] = fix
        self.shut.discard(feed)
        if feed in self.blind or feed not in self.new:
            self.woke[feed] = self.now()
            self.new.add(feed)
            self.blind.discard(feed)

    def slept(self) -> None:
        """The computer was asleep: the silence was its own, so feeds get AWAKE_S to tick."""
        self.hold = self.now() + timedelta(seconds=AWAKE_S)

    def fail(self, feed: str, why: str, fix: str = NET) -> None:
        """Blind at once, for a feed that can't recover by itself (its key was rejected)."""
        self.fix[feed] = fix
        if feed not in self.blind:
            self._go_blind(self.now(), feed, why)
            self._write_status(self.status())

    def check(self) -> list[str]:
        """Feeds that became blind in this call. Also rewrites state/feeds.json."""
        now = self.now()
        key = CADENCE_KEY[session_state("us_equity", now)]
        newly = []
        for feed in self.cadence:
            last = self.last.get(feed)
            age = self._silence(feed, now)
            limit = self._limit(feed, key)
            if limit is not None and age > limit and now >= self.hold and (
                    feed not in self.blind | self.idling):
                newly.append(feed)
                self._go_blind(now, feed, f"last tick {_age(age) if last else 'never'}")
        self._write_status(self.status())
        return newly

    def _since(self, feed: str) -> datetime:
        return max(self.last.get(feed, self.started), self.woke.get(feed, self.started))

    def _silence(self, feed: str, now: datetime) -> float:
        return (now - self._since(feed)).total_seconds()

    def _limit(self, feed: str, key: str) -> float | None:
        cadence = self.cadence[feed]
        if feed in self.shut:
            return DOWN_S
        if "trading_days" not in cadence:
            return cadence[key]
        since = self._since(feed)
        day = add_trading_days(since.astimezone(NEW_YORK).date(), cadence["trading_days"])
        end = datetime.combine(day + timedelta(days=1), time(), NEW_YORK)
        return (end - since).total_seconds()

    def _go_blind(self, now: datetime, feed: str, why: str) -> None:
        self.blind.add(feed)
        text = f"WATCHER BLIND: {feed}, {why}"
        log.warning(text)
        self._queue_p0(now, text, f"blind:{feed}:{now.astimezone(UTC).date()}")

    def status(self) -> dict:
        now = self.now()
        session = session_state("us_equity", now)
        feeds = {}
        for feed in self.cadence:
            last = self.last.get(feed)
            silence, blind = self._silence(feed, now), feed in self.blind
            limit = self._limit(feed, CADENCE_KEY[session])
            late = limit is not None and silence > limit  # and not blind: just awake
            feeds[feed] = {
                "last_tick": last.isoformat() if last else None,
                "age_s": round(silence, 1),
                "limit_s": limit,
                "blind": blind,
                "idle": feed in self.idling,
                "starting": (late or feed in self.new and silence <= STARTING_S)
                and not blind and feed not in self.idling,
                "fix": self.fix.get(feed, NET) if blind else None,
            }
        return {"ts": now.isoformat(), "session": session, "feeds": feeds, "off": self.off}

    def _queue_p0(self, now: datetime, text: str, dedupe_key: str) -> None:
        self.state.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.state / "state.db")
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(OUTBOX)
            with db:
                db.execute(
                    "INSERT OR IGNORE INTO outbox(created_ts, priority, kind, text, dedupe_key)"
                    " VALUES (?, 'P0', 'blind', ?, ?)",
                    (now.astimezone(UTC).isoformat(), text, dedupe_key),
                )
        finally:
            db.close()

    def _write_status(self, status: dict) -> None:
        self.state.mkdir(parents=True, exist_ok=True)
        tmp = self.state / "feeds.json.tmp"
        tmp.write_bytes(json.dumps(status, indent=1).encode("utf-8"))
        os.replace(tmp, self.state / "feeds.json")
