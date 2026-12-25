"""`python -m powerhouse run`: the 24/7 core. phd starts it and stops it by closing stdin."""

import asyncio
import importlib
import json
import logging
import os
import sys
import threading
import time
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path

import yaml

from powerhouse import (
    api, collectors, deliver, egress_proxy, quality, render, shown, skills, triggers)
from powerhouse.clock import NEW_YORK, add_trading_days, check_drift
from powerhouse.compact import compact_closed_days
from powerhouse.feeds import load_feeds
from powerhouse.health import Health
from powerhouse.journal import Journal
from powerhouse.mode import read_modes, trip
from powerhouse.net import Net
from powerhouse.outcomes import fill_due
from powerhouse.redact import Redact, secret_names
from powerhouse.router import open_outbox, quiet_hours, route_pending
from powerhouse.tape import Tape
from powerhouse.watchers import Watchers, sec_tickers

log = logging.getLogger("powerhouse")

HEARTBEAT_S = 5
HEALTH_S = 15
ASLEEP_S = 60  # the clocks this far apart since the last tick: the computer slept
ROUTE_S = 5
WATCH_S = 60  # watchlist, plans, ATRs, the CIK map and quiet hours are re-read this often
COMPACT_AFTER = (0, 30)  # UTC hour, minute: yesterday's tape file is closed by then
POSTURE_AT = (8, 30)  # New York hour, minute: the daily posture, before the US open
DRIFT_S = 3600  # NTP check every hour, the first an hour after start
DRIFT_TRIP_S = 2.0
BAR_GRACE_S = 2  # a bar is read this long after it closes, so its last prints are on the tape
# SEC: under 10 requests/s in total. Nasdaq halts: never faster than once a minute.
# Finnhub free: 60 REST calls/min. FRED: 120 requests/min.
MIN_INTERVAL_S = {"edgar": 0.2, "halts": 60.0, "finnhub": 1.0, "fred": 0.5}


def granted(data_dir: Path) -> set[str]:
    """Feeds <data>/exceptions.yaml grants ({name: {granted: ts}}, written by phd only).
    Missing, empty or unreadable: none."""
    try:
        doc = yaml.safe_load((data_dir / "exceptions.yaml").read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return set()
    if not isinstance(doc, dict):
        return set()
    return {n for n, v in doc.items() if isinstance(v, dict) and v.get("granted")}


def pick_feeds(data_dir: Path) -> dict:
    """PH_FEEDS is "none" or comma-separated names; unset means every enabled feed.

    Either way, a feed marked exception: true starts only while exceptions.yaml names it.
    """
    feeds = load_feeds()
    names = os.environ.get("PH_FEEDS", "").strip()
    if not names:
        picked = {n: c for n, c in feeds.items() if c["enabled"]}
    elif names.lower() == "none":
        return {}
    else:
        listed = [n.strip() for n in names.split(",") if n.strip()]
        unknown = [n for n in listed if n not in feeds]
        if unknown:
            sys.exit(f"PH_FEEDS names unknown feeds: {', '.join(unknown)}")
        picked = {n: feeds[n] for n in listed}
    ok = granted(data_dir)
    for n in [n for n, c in picked.items() if c.get("exception") and n not in ok]:
        log.info("%s off: no exception granted", n)
        del picked[n]
    return picked


def _wait_for_eof(loop: asyncio.AbstractEventLoop, stop: asyncio.Event) -> None:
    """A thread, because asyncio can't read a piped stdin on Windows."""
    try:
        while os.read(0, 4096):
            pass
    except OSError:  # no usable stdin counts as closed
        pass
    loop.call_soon_threadsafe(stop.set)


def _heartbeat(state: Path) -> None:
    tmp = state / "core.heartbeat.tmp"
    tmp.write_bytes(json.dumps({"pid": os.getpid(), "ts": datetime.now(UTC).isoformat()}).encode())
    os.replace(tmp, state / "core.heartbeat")


async def _collect(name: str, net, tape, health, cfg: dict, stop) -> None:
    try:
        module = importlib.import_module(f"powerhouse.collectors.{name}")
        await module.run(net, tape, health, cfg, stop)
    except Exception:  # the watchdog reports it blind
        log.exception("%s collector crashed", name)


async def _deliver(data_dir: Path, net, modes_fn, tape, stop) -> None:
    try:
        await deliver.run(data_dir, net, stop, modes_fn, tape)
    except Exception:  # its Healthchecks ping stops too, so the outside watchdog notices
        log.exception("delivery crashed")


async def _halt(tasks: list[asyncio.Task]) -> None:
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def _compact(data_dir: Path, today) -> None:
    await _job("zipping what Today showed", shown.zip_days, data_dir,
               datetime.now(NEW_YORK).date())  # its days are New York's, today is UTC's
    try:
        written = await asyncio.to_thread(compact_closed_days, data_dir, today)
        log.info("compacted %d tape day(s)", len(written))
        pruned = await asyncio.to_thread(skills.prune_runs, data_dir, today)
        log.info("removed %d skill run folder(s)", pruned)
    except Exception:
        log.exception("compaction failed")


async def _drift(data_dir: Path, tape) -> None:
    try:
        offset = await asyncio.to_thread(check_drift)
    except Exception:  # ntplib raises on a timeout; the next hour tries again
        log.exception("NTP drift check failed")
        return
    if abs(offset) > DRIFT_TRIP_S:
        trip(data_dir, "PAUSE_ALERTS", f"clock drift {offset:.1f} s", tape)


def _trading_day(d: date) -> bool:
    return add_trading_days(add_trading_days(d, -1), 1) == d


def _rules(data_dir: Path) -> dict:
    """<data>/rules.yaml, the owner's rules; {} until it exists."""
    try:
        doc = yaml.safe_load((data_dir / "rules.yaml").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return doc if isinstance(doc, dict) else {}


def _ruled(data_dir: Path) -> int | None:
    """When rules.yaml was last written; None without one."""
    try:
        return (data_dir / "rules.yaml").stat().st_mtime_ns
    except OSError:
        return None


def _checked(data_dir: Path, journal: Journal) -> int | None:
    """The rules.yaml the plans were last checked by; None when it was written since, as when
    Settings saves it while the engine is off."""
    ruled = _ruled(data_dir)
    (last,) = journal.db.execute("SELECT max(ts) FROM calls WHERE kind = 'rule_check'").fetchone()
    late = ruled and last and ruled / 1e9 > datetime.fromisoformat(last).timestamp()
    return None if late else ruled


async def _job(name: str, fn, *args) -> None:
    """Journal work in a thread, with its own connection: skill runs must not stall the tick."""
    try:
        await asyncio.to_thread(fn, *args)
    except Exception:
        log.exception("%s failed", name)


# Gates and posture are imported per run, like the collectors: a broken one is logged,
# never a crash that would stop the collectors with it.
def _posture(data_dir: Path, now: datetime) -> None:
    """Today's posture, then a fresh rule check of every live plan, which reads it: earnings,
    drawdown and posture facts don't go stale, and a check that failed is retried."""
    try:
        posture = importlib.import_module("powerhouse.posture")
        with closing(Journal(data_dir)) as journal:
            posture.run(data_dir, journal, data_dir / "skills", now)
    except Exception:
        log.exception("posture failed")
    with closing(Journal(data_dir)) as journal:
        live = _live(journal, now)
    _check_plans(data_dir, live, now)


def _live(journal: Journal, now: datetime) -> list[str]:
    """The ids of the plans still in force."""
    return [r[0] for r in journal.db.execute(
        "SELECT id FROM plans p WHERE stage != 'invalidated' AND expiry_day >= ?"
        " AND version = (SELECT max(version) FROM plans WHERE id = p.id) ORDER BY id",
        (now.astimezone(NEW_YORK).date().isoformat(),),
    )]


def _posture_more(data_dir: Path, now: datetime, halt) -> None:
    """Once a minute, but not in FULL_STOP: today's posture at once when moomoo's bars just
    filled an input the last call missed, else a few of the past sessions the band lacks."""
    posture = importlib.import_module("powerhouse.posture")
    with closing(Journal(data_dir)) as journal:
        due = posture.again(data_dir, journal, now)
        if not due:
            posture.fill_past(data_dir, journal, data_dir / "skills", now, halt=halt)
    if due:
        _posture(data_dir, now)


def _check_plans(data_dir: Path, plan_ids: list[str], now: datetime) -> None:
    """A rule check of each plan's latest version."""
    gates = importlib.import_module("powerhouse.gates")
    with closing(Journal(data_dir)) as journal:
        ctx = {"data_dir": data_dir, "journal": journal, "rules": _rules(data_dir),
               "skills_dir": data_dir / "skills", "now": now}
        for plan_id in plan_ids:
            try:
                gates.check_plan(journal.plan(plan_id), ctx)
            except Exception:
                log.exception("rule check of %s failed", plan_id)


def _triggers(data_dir: Path, now: datetime) -> None:
    """Every live plan's trigger and flat_by, after a bar closed (triggers.watch)."""
    with closing(Journal(data_dir)) as journal, closing(open_outbox(data_dir)) as outbox:
        desk = _rules(data_dir).get("desk")
        triggers.watch(data_dir, now, journal, outbox, desk if isinstance(desk, dict) else {})


def _outcomes(data_dir: Path, today: date) -> None:
    with closing(Journal(data_dir)) as journal:
        log.info("filled %d outcome(s)", fill_due(journal, data_dir, today))


async def serve(data_dir: Path, feeds: dict, stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    net = Net({h for c in feeds.values() for h in c["hosts"]}, MIN_INTERVAL_S)
    tape = Tape(data_dir, {n: c["licence"] for n, c in feeds.items()})
    # A feed whose env var is missing stays off, so the watchdog doesn't watch it.
    on = {n for n, c in feeds.items() if not c["env"] or os.environ.get(c["env"])}
    (data_dir / "state").mkdir(parents=True, exist_ok=True)
    health = Health(data_dir, {n: feeds[n]["cadence"] for n in on})
    db = open_outbox(data_dir)  # migrated before the watchdog or delivery writes to it
    watch = Watchers(data_dir, db)
    journal = Journal(data_dir)  # the plan sync's; jobs open their own in their thread
    tape.listeners.append(watch)
    prices = render.Prices()  # each symbol's last tick, for the app's Today
    tape.listeners.append(prices)
    try:
        app_api = await api.start(data_dir, prices, tape=tape)
    except OSError:  # the engine runs on without the app's API
        log.exception("app API not started")
        app_api = None
    modes = read_modes(data_dir)
    proxy = egress_proxy.EgressProxy(egress_proxy.hosts(), net._pace)  # the core's limiter
    skills.PROXY = await proxy.start()
    # Collectors run in every mode, FULL_STOP included, so the tape has no gaps. So does
    # delivery: its Healthchecks ping proves the engine is alive.
    tasks = [asyncio.create_task(_collect(n, net, tape, health, c, stop)) for n, c in feeds.items()]
    tasks.append(asyncio.create_task(_deliver(data_dir, net, lambda: modes, tape, stop)))
    if "edgar" in on:
        ua = os.environ[feeds["edgar"]["env"]]
        tasks.append(asyncio.create_task(sec_tickers(net, data_dir, ua, stop)))
    log.info("collectors started: %s", ", ".join(feeds) or "none")
    background = set()

    def spawn(job) -> asyncio.Task:
        task = asyncio.create_task(job)
        background.add(task)
        task.add_done_callback(background.discard)
        return task

    def postured_on() -> date | None:
        """The New York day of the last posture call."""
        (last,) = journal.db.execute(
            "SELECT max(ts) FROM calls WHERE kind = 'posture'").fetchone()
        return datetime.fromisoformat(last).astimezone(NEW_YORK).date() if last else None

    next_beat = next_check = next_route = next_watch = next_quality = next_more = 0.0
    next_drift = loop.time() + DRIFT_S
    compacted = filled = barred = None
    ruled = _checked(data_dir, journal)
    armed = False  # a live plan has a trigger or a flat_by: nothing runs until one does
    # One posture a New York trading day, at POSTURE_AT or the first start after it, unless one
    # was made that day already: a restart adds no second scored call. Between them, one more
    # when moomoo's bars fill what the last one missed (_posture_more), one job at a time.
    postured, posturing = None, None
    ticked = datetime.now(UTC), loop.time()  # this loop's last tick, by both clocks
    try:
        while not stop.is_set():
            try:
                now = datetime.now(UTC)
                # On a Mac loop.time() stands still while the computer sleeps, the date doesn't.
                if (now - ticked[0]).total_seconds() - (loop.time() - ticked[1]) > ASLEEP_S:
                    health.slept()
                ticked = now, loop.time()
                if loop.time() >= next_beat:
                    next_beat = loop.time() + HEARTBEAT_S
                    _heartbeat(data_dir / "state")
                modes = read_modes(data_dir)
                # FULL_STOP stops the watchers, the router and this watchdog. Beats keep
                # arriving, so leaving FULL_STOP raises no false BLIND.
                watch.on = "FULL_STOP" not in modes
                if loop.time() >= next_check and watch.on:
                    next_check = loop.time() + HEALTH_S
                    health.check()
                if loop.time() >= next_watch:
                    next_watch = loop.time() + WATCH_S
                    quiet = quiet_hours(data_dir)
                    watch.refresh()
                    changed = journal.sync_plans()
                    if (written := _ruled(data_dir)) != ruled:  # new rules: every plan again
                        ruled, changed = written, _live(journal, now)
                    if changed:
                        spawn(_job("rule check", _check_plans, data_dir, changed, now))
                    armed = bool(triggers.live(journal, now.astimezone(NEW_YORK).date()))
                # Bars close on the minute: once a minute, BAR_GRACE_S after it.
                bar = (now - timedelta(seconds=BAR_GRACE_S)).replace(second=0, microsecond=0)
                if armed and watch.on and bar != barred:
                    barred = bar
                    spawn(_job("triggers", _triggers, data_dir, now))
                if loop.time() >= next_route:
                    next_route = loop.time() + ROUTE_S
                    cfg = {"quiet": quiet, "watchlist": watch.watchlist}
                    if route_pending(db, datetime.now(UTC), modes, cfg):
                        trip(data_dir, "PAUSE_ALERTS", "alert storm", tape)
                if loop.time() >= next_quality:
                    next_quality = loop.time() + quality.EVERY_S
                    spawn(_job("quality report", quality.build, data_dir, now))
                if loop.time() >= next_drift:
                    next_drift = loop.time() + DRIFT_S
                    spawn(_drift(data_dir, tape))
                if (now.hour, now.minute) >= COMPACT_AFTER and compacted != now.date():
                    compacted = now.date()
                    spawn(_compact(data_dir, now.date()))
                # Outcomes: at start, then with compaction, after the US close and the UTC day's.
                if filled != now.date() and (filled is None or compacted == now.date()):
                    filled = now.date()
                    spawn(_job("outcomes", _outcomes, data_dir, now.date()))
                ny = now.astimezone(NEW_YORK)
                if posturing and not posturing.done():
                    pass
                elif (ny.hour, ny.minute) >= POSTURE_AT and postured != ny.date():
                    postured = ny.date()
                    if _trading_day(ny.date()) and postured_on() != ny.date():
                        posturing = spawn(_job("posture", _posture, data_dir, now))
                elif loop.time() >= next_more and watch.on:
                    next_more = loop.time() + WATCH_S
                    posturing = spawn(_job("posture from moomoo", _posture_more, data_dir, now,
                                           stop.is_set))
            except Exception:  # e.g. Windows briefly locking a file; the next tick retries
                log.exception("core tick failed")
            await collectors.wait(stop, 1)
    finally:
        if app_api:
            await app_api.cleanup()
        proxy.close()
        await _halt(tasks)
        await net.close()
        tape.close()
        db.close()
        journal.close()
    log.info("clean stop")


async def _run(data_dir: Path, feeds: dict) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    threading.Thread(target=_wait_for_eof, args=(loop, stop), daemon=True).start()
    await serve(data_dir, feeds, stop)


def log_handler(data_dir: Path) -> logging.Handler:
    """logs/core.log, rotated in-process; every record is redacted before it's written."""
    (data_dir / "logs").mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        data_dir / "logs" / "core.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8"
    )
    fmt = logging.Formatter("%(asctime)sZ %(levelname)s %(name)s: %(message)s")
    fmt.converter = time.gmtime
    handler.setFormatter(fmt)
    handler.addFilter(Redact())
    return handler


def log_secrets(feeds: dict) -> None:
    """Which secrets phd injected, by name and length only."""
    names = set(secret_names()) | {c["env"] for c in feeds.values() if c["env"]}
    for name in sorted(names):
        value = os.environ.get(name)
        if value:
            log.info("secret %s present (len %d)", name, len(value))
        else:
            log.info("%s missing", name)


def main() -> None:
    if sys.argv[1:] != ["run"]:
        sys.exit("usage: python -m powerhouse run")
    if not os.environ.get("PH_DATA_DIR"):
        sys.exit("PH_DATA_DIR is required")
    data_dir = Path(os.environ["PH_DATA_DIR"])
    logging.basicConfig(level=logging.INFO, handlers=[log_handler(data_dir)])
    # Uncaught, a traceback would go to stderr, which phd appends to phd.log unredacted.
    sys.excepthook = lambda *exc: log.critical("core crashed", exc_info=exc)
    feeds = pick_feeds(data_dir)
    log.info("core start, pid %d, feeds: %s", os.getpid(), ", ".join(feeds) or "none")
    log_secrets(feeds)
    asyncio.run(_run(data_dir, feeds))


if __name__ == "__main__":
    main()
