import asyncio
import contextlib
import json
import os
import sqlite3
import subprocess
import sys
import time
import types

from powerhouse import __main__ as core
from powerhouse.mode import read_mode, set_mode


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
        proc.stdin.close()
        assert proc.wait(timeout=5) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert "clean stop" in (tmp_path / "logs" / "core.log").read_text(encoding="utf-8")


def test_full_stop_keeps_collectors_running_and_pauses_the_watchdog(tmp_path, monkeypatch):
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

    async def until(cond):
        async with asyncio.timeout(5):
            while not cond():
                await asyncio.sleep(0.02)

    async def go():
        set_mode(tmp_path, "FULL_STOP", "test")
        stop = asyncio.Event()
        serving = asyncio.create_task(core.serve(tmp_path, feeds, stop))
        await until(lambda: starts and (tmp_path / "state" / "core.heartbeat").exists())
        assert not db.exists()  # the first tick skipped the watchdog
        set_mode(tmp_path, "RUN", "test")
        await until(db.exists)
        assert starts == [1] and stops == []  # the same collector ran throughout
        stop.set()
        await asyncio.wait_for(serving, 5)

    asyncio.run(go())
    assert stops == [1]
    with contextlib.closing(sqlite3.connect(db)) as con:
        [(text,)] = con.execute("SELECT text FROM outbox").fetchall()
    assert text == "WATCHER BLIND: fake, last tick never"


def test_drift_over_2s_trips_pause_alerts(tmp_path, monkeypatch):
    def no_reply():
        raise TimeoutError

    for offset, mode in ((no_reply, "RUN"), (lambda: 1.5, "RUN"), (lambda: -2.5, "PAUSE_ALERTS")):
        monkeypatch.setattr(core, "check_drift", offset)
        asyncio.run(core._drift(tmp_path, None))  # a failed check is logged, not raised
        assert read_mode(tmp_path) == mode
