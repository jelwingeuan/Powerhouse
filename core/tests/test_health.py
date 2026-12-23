import json
import sqlite3
from datetime import UTC, datetime, timedelta

from powerhouse.feeds import load_feeds
from powerhouse.health import AWAKE_S, DOWN_S, NET, Health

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
    clock.t += timedelta(seconds=180)
    assert health.check() == [] and health.status()["feeds"]["edgar"]["starting"]
    clock.t += timedelta(seconds=1)
    assert health.check() == ["edgar", "halts"]  # an outage from the start: no extra time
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


def test_a_feed_with_no_tick_yet_is_starting_for_a_limited_time(tmp_path):
    clock = Clock(datetime(2026, 11, 30, 15, 0, tzinfo=UTC))  # Monday 10:00 ET, regular
    health = Health(tmp_path, {"moomoo": CRYPTO, "halts": CRYPTO}, now=clock)
    health.fix["moomoo"] = "open OpenD and sign in"

    def feed(name="moomoo"):
        health.check()
        return health.status()["feeds"][name]

    clock.t += timedelta(seconds=600)
    assert (feed()["starting"], feed()["blind"], feed()["fix"]) == (True, False, None)
    clock.t += timedelta(seconds=1)
    assert (feed()["starting"], feed()["blind"]) == (False, True)  # a real outage still says so
    assert (feed()["fix"], feed("halts")["fix"]) == ("open OpenD and sign in", NET)
    health.restart("moomoo", "close OpenD")  # signed in: its first minutes again
    assert (feed()["starting"], feed()["blind"], feed("halts")["blind"]) == (True, False, True)
    health.beat("moomoo")
    assert (feed()["starting"], feed()["blind"]) == (False, False)
    clock.t += timedelta(seconds=601)
    assert (feed()["starting"], feed()["blind"]) == (False, True)


def test_a_source_known_to_be_shut_goes_blind_sooner_from_the_start_too(tmp_path):
    clock = Clock(datetime(2026, 11, 29, 12, 0, tzinfo=UTC))  # Sunday
    health = Health(tmp_path, {"moomoo": CRYPTO}, now=clock)

    def after(seconds: int) -> tuple:
        clock.t += timedelta(seconds=seconds)
        health.check()
        f = health.status()["feeds"]["moomoo"]
        return f["starting"], f["blind"], f["fix"]

    health.down("moomoo", "open OpenD")  # closed when the core started
    assert after(DOWN_S) == (True, False, None)
    assert after(1) == (False, True, "open OpenD")
    health.restart("moomoo", "close it")
    assert after(0) == (True, False, None)
    health.beat("moomoo")
    clock.t += timedelta(seconds=60)
    health.down("moomoo", "sign in")  # signed out a minute after its last tick
    assert after(DOWN_S - 60) == (False, False, None)
    assert after(1) == (False, True, "sign in")

    health.restart("moomoo", "close it")
    for _ in range(5):  # it comes and goes, and never ticks: no fresh start each time
        after(50)
        health.down("moomoo", "open OpenD")
        after(50)
        if health.blind:
            break
        health.restart("moomoo", "close it")
    assert health.blind == {"moomoo"}


def test_after_a_sleep_feeds_get_a_moment_to_tick_and_an_outage_still_shows(tmp_path):
    clock = Clock(datetime(2026, 11, 29, 12, 0, tzinfo=UTC))
    health = Health(tmp_path, {"coinbase": CRYPTO, "kraken": CRYPTO}, now=clock)
    health.beat("coinbase")
    health.beat("kraken")
    clock.t += timedelta(hours=8)  # the lid was shut
    health.slept()
    assert health.check() == [] and health.status()["feeds"]["kraken"]["starting"]
    clock.t += timedelta(seconds=AWAKE_S)
    health.beat("coinbase")
    assert health.check() == ["kraken"] and not health.status()["feeds"]["coinbase"]["starting"]


def test_an_optional_feed_with_no_key_is_off_never_blind(tmp_path, monkeypatch):
    for env in ("FRED_API_KEY", "FMP_API_KEY", "SEC_USER_AGENT"):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv("FINNHUB_API_KEY", "test")
    clock = Clock(datetime(2026, 11, 30, 15, 0, tzinfo=UTC))
    health = Health(tmp_path, {"coinbase": CRYPTO, "finnhub": CRYPTO}, now=clock)
    health.beat("coinbase")
    health.beat("finnhub")
    clock.t += timedelta(seconds=30)
    assert health.check() == [] and health.status()["off"] == ["edgar", "fred", "fmp"]
    assert set(health.status()["feeds"]) == {"coinbase", "finnhub"}
