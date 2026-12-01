"""`python -m powerhouse run`: the 24/7 core. phd starts it and stops it by closing stdin."""

import asyncio
import importlib
import json
import logging
import os
import sys
import threading
import time
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from powerhouse import collectors, deliver
from powerhouse.clock import check_drift
from powerhouse.compact import compact_closed_days
from powerhouse.feeds import load_feeds
from powerhouse.health import Health
from powerhouse.mode import read_modes, trip
from powerhouse.net import Net
from powerhouse.redact import Redact, secret_names
from powerhouse.router import open_outbox, quiet_hours, route_pending
from powerhouse.tape import Tape
from powerhouse.watchers import Watchers, sec_tickers

log = logging.getLogger("powerhouse")

HEARTBEAT_S = 5
HEALTH_S = 15
ROUTE_S = 5
WATCH_S = 60  # watchlist, plans, ATRs, the CIK map and quiet hours are re-read this often
COMPACT_AFTER = (0, 30)  # UTC hour, minute: yesterday's tape file is closed by then
DRIFT_S = 3600  # NTP check every hour, the first an hour after start
DRIFT_TRIP_S = 2.0
# SEC: under 10 requests/s in total. Nasdaq halts: never faster than once a minute.
# Finnhub free: 60 REST calls/min. FRED: 120 requests/min.
MIN_INTERVAL_S = {"edgar": 0.2, "halts": 60.0, "finnhub": 1.0, "fred": 0.5}


def pick_feeds() -> dict:
    """PH_FEEDS is "none" or comma-separated names; unset means every enabled feed."""
    feeds = load_feeds()
    names = os.environ.get("PH_FEEDS", "").strip()
    if not names:
        return {n: c for n, c in feeds.items() if c["enabled"]}
    if names.lower() == "none":
        return {}
    picked = [n.strip() for n in names.split(",") if n.strip()]
    unknown = [n for n in picked if n not in feeds]
    if unknown:
        sys.exit(f"PH_FEEDS names unknown feeds: {', '.join(unknown)}")
    return {n: feeds[n] for n in picked}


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
    try:
        written = await asyncio.to_thread(compact_closed_days, data_dir, today)
        log.info("compacted %d tape day(s)", len(written))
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
    tape.listeners.append(watch)
    modes = read_modes(data_dir)
    # Collectors run in every mode, FULL_STOP included, so the tape has no gaps. So does
    # delivery: its Healthchecks ping proves the engine is alive.
    tasks = [asyncio.create_task(_collect(n, net, tape, health, c, stop)) for n, c in feeds.items()]
    tasks.append(asyncio.create_task(_deliver(data_dir, net, lambda: modes, tape, stop)))
    if "edgar" in on:
        ua = os.environ[feeds["edgar"]["env"]]
        tasks.append(asyncio.create_task(sec_tickers(net, data_dir, ua, stop)))
    log.info("collectors started: %s", ", ".join(feeds) or "none")
    background = set()

    def spawn(job) -> None:
        task = asyncio.create_task(job)
        background.add(task)
        task.add_done_callback(background.discard)

    next_beat = next_check = next_route = next_watch = 0.0
    next_drift = loop.time() + DRIFT_S
    compacted = None
    try:
        while not stop.is_set():
            try:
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
                if loop.time() >= next_route:
                    next_route = loop.time() + ROUTE_S
                    cfg = {"quiet": quiet, "watchlist": watch.watchlist}
                    if route_pending(db, datetime.now(UTC), modes, cfg):
                        trip(data_dir, "PAUSE_ALERTS", "alert storm", tape)
                if loop.time() >= next_drift:
                    next_drift = loop.time() + DRIFT_S
                    spawn(_drift(data_dir, tape))
                now = datetime.now(UTC)
                if (now.hour, now.minute) >= COMPACT_AFTER and compacted != now.date():
                    compacted = now.date()
                    spawn(_compact(data_dir, now.date()))
            except Exception:  # e.g. Windows briefly locking a file; the next tick retries
                log.exception("core tick failed")
            await collectors.wait(stop, 1)
    finally:
        await _halt(tasks)
        await net.close()
        tape.close()
        db.close()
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
    feeds = pick_feeds()
    log.info("core start, pid %d, feeds: %s", os.getpid(), ", ".join(feeds) or "none")
    log_secrets(feeds)
    asyncio.run(_run(data_dir, feeds))


if __name__ == "__main__":
    main()
