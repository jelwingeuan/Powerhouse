import asyncio
import contextlib
import json
import os
import sqlite3
import subprocess
import sys
import time
import types
from datetime import UTC, datetime

from powerhouse import __main__ as core
from powerhouse.journal import Journal
from powerhouse.mode import read_mode, set_mode


async def until(cond, timeout=5):
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.02)


def test_run_beats_then_stops_cleanly_when_stdin_closes(tmp_path):
    env = {**os.environ, "PH_DATA_DIR": str(tmp_path), "PH_FEEDS": "none", "PYTHONUTF8": "1"}
    cmd = [sys.executable, "-m", "powerhouse", "run"]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, env=env)
    try:
        beat = tmp_path / "state" / "core.heartbeat"
        deadline = time.monotonic() + 30
        while not beat.exists():
            assert proc.poll() is None, "the core exited early"
            assert time.monotonic() < deadline, "no heartbeat"
            time.sleep(0.05)
        # Not proc.pid: on Windows a venv python.exe runs the real interpreter as a child.
        assert json.loads(beat.read_bytes())["pid"] > 0
        assert len((tmp_path / "state" / "app.token").read_text()) == 64  # the app's API is up
        proc.stdin.close()
        assert proc.wait(timeout=5) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert "clean stop" in (tmp_path / "logs" / "core.log").read_text(encoding="utf-8")


def test_full_stop_keeps_collectors_running_and_pauses_the_watchdog(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    starts, stops = [], []

    async def run(net, tape, health, cfg, stop):  # never beats, so it goes blind at once
        starts.append(1)
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            stops.append(1)
            raise

    monkeypatch.setitem(sys.modules, "powerhouse.collectors.fake", types.SimpleNamespace(run=run))
    cadence = {"regular": 0, "extended": 0, "closed": 0}
    feeds = {"fake": {"hosts": [], "env": None, "licence": {}, "cadence": cadence}}
    db = tmp_path / "state" / "state.db"

    def rows():
        with contextlib.closing(sqlite3.connect(db)) as con:
            return con.execute("SELECT text FROM outbox").fetchall()

    async def go():
        set_mode(tmp_path, "FULL_STOP", "test")
        stop = asyncio.Event()
        serving = asyncio.create_task(core.serve(tmp_path, feeds, stop))
        await until(lambda: starts and (tmp_path / "state" / "core.heartbeat").exists())
        assert rows() == []  # the first tick skipped the watchdog
        set_mode(tmp_path, "RUN", "test")
        await until(rows)
        assert starts == [1] and stops == []  # the same collector ran throughout
        stop.set()
        await asyncio.wait_for(serving, 5)

    asyncio.run(go())
    assert stops == [1]
    assert rows() == [("WATCHER BLIND: fake, last tick never",)]


def test_the_minute_job_rests_in_full_stop_and_a_sleep_is_told_to_the_watchdog(
        tmp_path, monkeypatch):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(core, "POSTURE_AT", (24, 0))  # no daily posture here
    more, slept = [], []
    monkeypatch.setattr(core, "_posture_more", lambda *a: more.append(1))
    monkeypatch.setattr(core.Health, "slept", lambda self: slept.append(1))
    beat = tmp_path / "state" / "core.heartbeat"

    async def go():
        set_mode(tmp_path, "FULL_STOP", "test")
        stop = asyncio.Event()
        serving = asyncio.create_task(core.serve(tmp_path, {}, stop))
        await until(beat.exists)
        await asyncio.sleep(0.2)
        assert more == slept == []
        monkeypatch.setattr(core, "ASLEEP_S", -60)  # as if the date had run ahead
        set_mode(tmp_path, "PAUSE_ALERTS", "test")
        await until(lambda: more and slept)
        stop.set()
        await asyncio.wait_for(serving, 5)

    asyncio.run(go())


def test_drift_over_2s_trips_pause_alerts(tmp_path, monkeypatch):
    def no_reply():
        raise TimeoutError

    for offset, mode in ((no_reply, "RUN"), (lambda: 1.5, "RUN"), (lambda: -2.5, "PAUSE_ALERTS")):
        monkeypatch.setattr(core, "check_drift", offset)
        asyncio.run(core._drift(tmp_path, None))  # a failed check is logged, not raised
        assert read_mode(tmp_path) == mode


def test_a_halt_on_the_tape_reaches_the_phone_through_router_and_delivery(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "PUSHOVER_APP_TOKEN",
                 "PUSHOVER_USER_KEY", "HEALTHCHECKS_PING_URL"):
        monkeypatch.delenv(name, raising=False)  # every channel DRY-RUN: no network
    monkeypatch.setattr(core, "ROUTE_S", 0)
    monkeypatch.setattr(core.deliver, "TICK_S", 0.05)
    (tmp_path / "watchlist.yaml").write_text("[EXMP]")
    (tmp_path / "config.yaml").write_text('quiet_hours: "00:00-00:00"')  # never quiet
    alerts = tmp_path / "logs" / "alerts.log"

    async def run(net, tape, health, cfg, stop):
        now = datetime.now(UTC).isoformat()
        tape.append("halts", "tradehalts", "EXMP", now, {"ReasonCode": "T1"})
        await stop.wait()

    monkeypatch.setitem(sys.modules, "powerhouse.collectors.halts", types.SimpleNamespace(run=run))
    feeds = {"halts": {"hosts": [], "env": None, "licence": {}, "cadence": {
        "regular": None, "extended": None, "closed": None}}}

    async def go():
        stop = asyncio.Event()
        serving = asyncio.create_task(core.serve(tmp_path, feeds, stop))
        await until(lambda: alerts.exists() and "halted T1" in alerts.read_text("utf-8"), 10)
        stop.set()
        await asyncio.wait_for(serving, 5)

    asyncio.run(go())
    assert "DRY-RUN telegram: EXMP · halted T1" in alerts.read_text("utf-8")


class Tuesday(datetime):
    """2026-12-01 09:00 in New York: a trading day, after the daily posture time."""

    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 1, 14, tzinfo=UTC).astimezone(tz)


def test_serve_journals_plans_checks_each_new_version_and_runs_posture_and_outcomes(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(core, "datetime", Tuesday)
    (tmp_path / "plans.yaml").write_text("- {id: P-1, symbol: EXMP, entry: 10, stop: 9}\n")
    (tmp_path / "rules.yaml").write_text("risk_pct: 1\n")
    checked, postured = [], []

    def check_plan(plan, ctx):
        checked.append((plan["id"], plan["version"], ctx["rules"], ctx["skills_dir"]))

    def run(data_dir, journal, skills_dir, now):
        postured.append(skills_dir)

    gates = types.SimpleNamespace(check_plan=check_plan)
    monkeypatch.setitem(sys.modules, "powerhouse.gates", gates)
    monkeypatch.setitem(sys.modules, "powerhouse.posture", types.SimpleNamespace(
        run=run, again=lambda *a: False, fill_past=lambda *a, **k: 0))
    wed = datetime(2026, 11, 25, 15, tzinfo=UTC)
    os.utime(tmp_path / "rules.yaml", (wed.timestamp(), wed.timestamp()))
    with contextlib.closing(Journal(tmp_path, now=lambda: wed)) as j:  # +1 due on Friday
        j.add_outcome_slots(j.record_call("rule_check", "ZZZZ", "green", "", [], []), wed.date())

    def noted():
        with contextlib.closing(sqlite3.connect(tmp_path / "state" / "journal.db")) as con:
            return con.execute("SELECT note FROM outcomes WHERE horizon = 1").fetchone()[0]

    async def go(done, linger=0.0):
        stop = asyncio.Event()
        serving = asyncio.create_task(core.serve(tmp_path, {}, stop))
        await until(done)
        await asyncio.sleep(linger)
        stop.set()
        await asyncio.wait_for(serving, 5)

    # The new plan's check, then posture and a fresh check of every live plan after it.
    asyncio.run(go(lambda: len(checked) == 2 and postured and noted()))
    assert checked == 2 * [("P-1", 1, {"risk_pct": 1}, tmp_path / "skills")]
    assert postured == [tmp_path / "skills"]
    assert noted() == "no price source"

    # A restart the same day: today's posture is in the journal, so none runs again.
    with contextlib.closing(Journal(tmp_path, now=lambda: Tuesday.now(UTC))) as j:
        j.record_call("posture", "SPY", "cash priority", "", [], [])
    beat = tmp_path / "state" / "core.heartbeat"
    beat.unlink()
    asyncio.run(go(beat.exists, linger=0.5))  # a posture job would start on the first tick
    assert postured == [tmp_path / "skills"] and len(checked) == 2


def test_changed_rules_check_every_live_plan_again_and_unchanged_ones_do_not(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(core, "datetime", Tuesday)
    monkeypatch.setattr(core, "WATCH_S", 0)
    (tmp_path / "plans.yaml").write_text("- {id: P-1, symbol: EXMP, entry: 10, stop: 9}\n")
    checked = []
    monkeypatch.setitem(sys.modules, "powerhouse.gates", types.SimpleNamespace(
        check_plan=lambda plan, ctx: checked.append((plan["id"], ctx["rules"]))))
    monkeypatch.setitem(sys.modules, "powerhouse.posture", types.SimpleNamespace(
        run=lambda *a: None, again=lambda *a: False, fill_past=lambda *a, **k: 0))

    async def go():
        stop = asyncio.Event()
        serving = asyncio.create_task(core.serve(tmp_path, {}, stop))
        await until(lambda: len(checked) == 2)  # the new plan's, then the one after posture
        await asyncio.sleep(1.5)  # a tick with the same rules checks nothing
        assert checked == 2 * [("P-1", {})]
        (tmp_path / "rules.yaml").write_text("account_size: 10000\nrisk_pct: 1\n")
        await until(lambda: len(checked) == 3)
        await asyncio.sleep(1.5)
        stop.set()
        await asyncio.wait_for(serving, 5)

    asyncio.run(go())
    assert checked[2:] == [("P-1", {"account_size": 10000, "risk_pct": 1})]


def test_rules_saved_while_the_engine_was_off_check_the_plans_again(tmp_path):
    rules = tmp_path / "rules.yaml"
    (tmp_path / "state").mkdir()
    with contextlib.closing(Journal(tmp_path)) as j:
        assert core._checked(tmp_path, j) is None  # no rules yet
        rules.write_text("risk_pct: 1\n")
        assert core._checked(tmp_path, j) == core._ruled(tmp_path)  # no plan was checked yet
        j.record_call("rule_check", "ZZZZ", "green", "", [], [])
        for later, seen in ((60, None), (-60, core._ruled(tmp_path))):
            at = datetime.now(UTC).timestamp() + later
            os.utime(rules, (at, at))
            assert core._checked(tmp_path, j) == (seen and core._ruled(tmp_path))
