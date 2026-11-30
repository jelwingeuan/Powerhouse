import json
import sqlite3
from datetime import UTC, datetime, timedelta

from powerhouse.feeds import load_feeds
from powerhouse.health import Health

CRYPTO = {"regular": 600, "extended": 600, "closed": 600}


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def outbox(tmp_path):
    db = sqlite3.connect(tmp_path / "state/state.db")
    try:
        return db.execute("SELECT priority, kind, text, dedupe_key FROM outbox").fetchall()
    finally:
        db.close()


def test_silent_feed_goes_blind_once_and_clears_on_beat(tmp_path):
    clock = Clock(datetime(2026, 11, 29, 12, 0, tzinfo=UTC))
    health = Health(tmp_path, {"coinbase": CRYPTO}, now=clock)
    health.beat("coinbase")

    clock.t += timedelta(seconds=600)
    assert health.check() == []
    clock.t += timedelta(seconds=1)
    assert health.check() == ["coinbase"]
    assert health.check() == []
    assert outbox(tmp_path) == [
        ("P0", "blind", "WATCHER BLIND: coinbase, last tick 10m 1s", "blind:coinbase:2026-11-29")
    ]
    feeds = json.loads((tmp_path / "state/feeds.json").read_bytes())
    assert feeds["feeds"]["coinbase"]["blind"] is True

    health.beat("coinbase")
    assert health.status()["feeds"]["coinbase"]["blind"] is False

    clock.t += timedelta(seconds=601)  # blind again the same day: no second row
    assert health.check() == ["coinbase"]
    assert len(outbox(tmp_path)) == 1


def test_shipped_cadence_follows_the_us_session(tmp_path):
    feeds = load_feeds()
    cadence = {n: feeds[n]["cadence"] for n in ("edgar", "halts")}
    assert cadence["edgar"] == cadence["halts"] == {"regular": 180, "extended": 600, "closed": None}
    assert feeds["coinbase"]["cadence"] == feeds["kraken"]["cadence"] == CRYPTO
    clock = Clock(datetime(2026, 11, 30, 15, 0, tzinfo=UTC))  # Monday 10:00 ET, regular
    health = Health(tmp_path, cadence, now=clock)
    clock.t += timedelta(seconds=181)
    assert health.check() == ["edgar", "halts"]
    assert outbox(tmp_path)[0][2] == "WATCHER BLIND: edgar, last tick never"

    clock = Clock(datetime(2026, 11, 29, 12, 0, tzinfo=UTC))  # Sunday, closed
    health = Health(tmp_path, cadence, now=clock)
    clock.t += timedelta(hours=12)  # silent till Sunday 19:00 ET: closed, never blind
    assert health.check() == []
    assert health.status()["feeds"]["edgar"]["limit_s"] is None


def test_idle_feed_cant_go_blind_and_waking_restarts_its_clock(tmp_path):
    clock = Clock(datetime(2026, 11, 29, 12, 0, tzinfo=UTC))
    health = Health(tmp_path, {"finnhub": CRYPTO}, now=clock)
    health.idle("finnhub")
    clock.t += timedelta(days=1)
    assert health.check() == []
    assert health.status()["feeds"]["finnhub"]["idle"] is True

    health.wake("finnhub")
    clock.t += timedelta(seconds=600)
    assert health.check() == []  # silence counts from waking, not from the start
    clock.t += timedelta(seconds=1)
    assert health.check() == ["finnhub"]
    assert outbox(tmp_path)[0][2] == "WATCHER BLIND: finnhub, last tick never"
