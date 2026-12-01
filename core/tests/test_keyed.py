"""FRED, Finnhub and FMP against local stubs: no live network, no real keys."""

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from aiohttp import web
from aiohttp.test_utils import TestServer

from powerhouse.collectors import finnhub, fmp, fred
from powerhouse.feeds import load_feeds
from powerhouse.health import Health
from powerhouse.net import Net
from powerhouse.tape import Tape

FIXTURES = Path(__file__).parent / "fixtures"
KEY = "k3y-under-test"


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def setup(tmp_path, monkeypatch, mod, watch=("AAPL",)):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv(load_feeds()[mod.SOURCE]["env"], KEY)
    if watch is not None:
        (tmp_path / "watchlist.yaml").write_text(yaml.safe_dump(list(watch)), encoding="utf-8")


def patch(mod, host, monkeypatch):
    if mod is finnhub:
        monkeypatch.setattr(finnhub, "URL", f"ws://{host}/ws")
        monkeypatch.setattr(finnhub, "EARNINGS_URL", f"http://{host}/earnings")
    else:
        monkeypatch.setattr(mod, "URL", f"http://{host}/{mod.SOURCE}")


def rows(data_dir: Path, source: str) -> list[dict]:
    files = sorted((data_dir / "tape" / source).glob("*.jsonl"))
    return [json.loads(line) for p in files for line in p.read_text(encoding="utf-8").splitlines()]


def outbox(data_dir: Path) -> list[str]:
    with contextlib.closing(sqlite3.connect(data_dir / "state" / "state.db")) as db:
        return [text for (text,) in db.execute("SELECT text FROM outbox")]


async def until(cond, timeout=5.0):
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


@contextlib.asynccontextmanager
async def stub(routes):
    app = web.Application()
    app.add_routes(routes)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    try:
        yield f"127.0.0.1:{server.port}"
    finally:
        await server.close()


@contextlib.asynccontextmanager
async def running(mod, data_dir, health, cfg=None):
    cfg = cfg or load_feeds()[mod.SOURCE]
    tape = Tape(data_dir, {mod.SOURCE: cfg["licence"]})
    net, stop = Net({"127.0.0.1"}), asyncio.Event()
    task = asyncio.create_task(mod.run(net, tape, health, cfg, stop))
    try:
        yield task
    finally:
        stop.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await net.close()
        tape.close()


@pytest.mark.parametrize("mod", [fred, finnhub, fmp], ids=lambda m: m.SOURCE)
def test_stays_off_without_its_key(mod, tmp_path, monkeypatch, caplog):
    cfg = load_feeds()[mod.SOURCE]
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    monkeypatch.delenv(cfg["env"], raising=False)
    (tmp_path / "watchlist.yaml").write_text("[AAPL]", encoding="utf-8")

    class NoNet:
        async def get(self, *args, **kw):
            raise AssertionError("called the vendor without a key")

        ws_connect = get

    health = Health(tmp_path, {mod.SOURCE: cfg["cadence"]})
    caplog.set_level(logging.INFO)
    run = mod.run(NoNet(), Tape(tmp_path), health, cfg, asyncio.Event())
    asyncio.run(asyncio.wait_for(run, 1))
    assert [r.getMessage() for r in caplog.records] == [f"{mod.SOURCE} off: {cfg['env']} missing"]
    assert not health.blind
    assert [p.name for p in tmp_path.iterdir()] == ["watchlist.yaml"]  # no tape, no cache


FRED_BAD_KEY = (
    b'{"error_code":400,"error_message":"Bad Request.'
    b'  The value for variable api_key is not registered."}'
)


@pytest.mark.parametrize(
    "mod, refused, status, body",
    [
        (fred, "/fred", 401, b""),
        (fred, "/fred", 400, FRED_BAD_KEY),
        (finnhub, "/ws", 403, b""),  # the websocket handshake
        (finnhub, "/earnings", 401, b""),
        (fmp, "/fmp", 401, b""),
    ],
    ids=["fred-401", "fred-400-api_key", "finnhub-ws-403", "finnhub-rest-401", "fmp-401"],
)
def test_rejected_key_turns_the_feed_off_and_blind_once(
    mod, refused, status, body, tmp_path, monkeypatch, caplog
):
    setup(tmp_path, monkeypatch, mod)
    cfg = load_feeds()[mod.SOURCE]
    hits = []

    async def refuse(request):  # any other path fails in a way that keeps the feed on
        hits.append(request.path)
        if request.path != refused:
            return web.Response(status=500)
        return web.Response(status=status, body=body)

    health = Health(tmp_path, {mod.SOURCE: cfg["cadence"]})
    caplog.set_level(logging.WARNING)

    async def go():
        async with stub([web.get("/{tail:.*}", refuse)]) as host:
            patch(mod, host, monkeypatch)
            async with running(mod, tmp_path, health) as task:
                await asyncio.wait_for(task, 5)  # ends by itself, without a crash

    asyncio.run(go())
    why = f"{cfg['env']} rejected (HTTP {status})"
    assert [r.getMessage() for r in caplog.records if " off: " in r.getMessage()] == [
        f"{mod.SOURCE} off: {why}"
    ]
    assert health.blind == {mod.SOURCE}
    assert outbox(tmp_path) == [f"WATCHER BLIND: {mod.SOURCE}, {why}"]
    assert hits.count(refused) == 1
    assert len(hits) in ((1, 2) if mod is finnhub else (1,))  # finnhub runs two halves
    assert not (tmp_path / "tape").exists() and not (tmp_path / "cache").exists()


def test_finnhub_subscribes_the_first_50_watchlist_symbols_and_keeps_them(tmp_path, monkeypatch):
    watch = ["AAPL", "MSFT"] + [f"T{i:03d}" for i in range(53)]  # 55 names
    setup(tmp_path, monkeypatch, finnhub, watch)
    monkeypatch.setattr(finnhub, "WATCHLIST_S", 0.05)  # re-read the watchlist often
    frames = (FIXTURES / "finnhub.jsonl").read_text(encoding="utf-8").splitlines()
    earnings = (FIXTURES / "finnhub_earnings.json").read_bytes()
    received, tokens, queries = [], [], []

    async def socket(request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        tokens.append(request.query.get("token"))
        for _ in range(50):
            received.append(json.loads((await ws.receive()).data))
        for frame in frames:  # the over-limit error comes before the trades
            await ws.send_str(frame)
        async for msg in ws:  # anything sent after the error, an unsubscribe say
            received.append(json.loads(msg.data))
        return ws

    async def calendar(request):
        queries.append(dict(request.query))
        return web.Response(body=earnings, content_type="application/json")

    health = Health(tmp_path, {})

    async def go():
        async with stub([web.get("/ws", socket), web.get("/earnings", calendar)]) as host:
            patch(finnhub, host, monkeypatch)
            async with running(finnhub, tmp_path, health):
                await until(lambda: len(rows(tmp_path, "finnhub")) == 5)
                # MSFT leaves, so T048, the 51st name, moves into the first 50.
                tmp = tmp_path / "watchlist.tmp"
                tmp.write_text(yaml.safe_dump([s for s in watch if s != "MSFT"]), encoding="utf-8")
                os.replace(tmp, tmp_path / "watchlist.yaml")
                await until(lambda: len(received) == 52)
                await asyncio.sleep(0.3)

    asyncio.run(go())
    assert tokens == [KEY]  # one connection
    assert received == [{"type": "subscribe", "symbol": s} for s in watch[:50]] + [
        {"type": "unsubscribe", "symbol": "MSFT"},  # first, so the socket never holds 51
        {"type": "subscribe", "symbol": "T048"},
    ]
    taped = rows(tmp_path, "finnhub")
    assert all(r["purge_on_cancel"] and r["no_train"] for r in taped)  # feeds.yaml's tags
    assert [(r["symbol"], r["source_ts"]) for r in taped if r["feed"] == "trade"] == [
        ("AAPL", "2026-11-30T15:00:00.123000+00:00"),
        ("MSFT", "2026-11-30T15:00:00.456000+00:00"),
        ("AAPL", "2026-11-30T15:00:00.789000+00:00"),
    ]
    assert "finnhub" in health.last  # trades beat
    # The calendar covers every US listing; only watchlist names reach the tape.
    assert [r["symbol"] for r in taped if r["feed"] == "earnings"] == ["AAPL"]
    today = datetime.now(UTC).date()
    # What the poll covered, so a covered name with no record has no report in the window.
    assert [r["payload"] for r in taped if r["feed"] == "earnings_window"] == [{
        "from": today.isoformat(), "to": (today + timedelta(days=30)).isoformat(),
        "symbols": sorted(watch)}]
    assert queries == [
        {"from": today.isoformat(), "to": (today + timedelta(days=30)).isoformat(), "token": KEY}
    ]


def test_finnhub_without_a_watchlist_subscribes_nothing_and_is_not_blind(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, finnhub, watch=None)
    hits = []

    async def count(request):
        hits.append(request.path)
        return web.Response(status=500)

    clock = Clock(datetime(2026, 11, 30, 15, 0, tzinfo=UTC))  # Monday 10:00 New York
    health = Health(tmp_path, {"finnhub": load_feeds()["finnhub"]["cadence"]}, now=clock)

    async def go():
        async with stub([web.get("/{tail:.*}", count)]) as host:
            patch(finnhub, host, monkeypatch)
            async with running(finnhub, tmp_path, health):
                await until(lambda: "finnhub" in health.idling)
                await asyncio.sleep(0.2)

    asyncio.run(go())
    clock.t += timedelta(hours=1)  # regular session, far past the 300 s cadence
    assert health.check() == []
    assert health.status()["feeds"]["finnhub"]["idle"] is True
    assert hits == []


def test_fmp_writes_only_under_cache_and_prunes_after_30_days(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, fmp)
    cache = tmp_path / "cache" / "fmp"
    cache.mkdir(parents=True)
    for name, days in (("OLD.json", 31), ("RECENT.json", 29)):
        (cache / name).write_text("{}", encoding="utf-8")
        t = time.time() - days * 86400
        os.utime(cache / name, (t, t))
    body = (FIXTURES / "fmp_eod.json").read_bytes()
    queries = []

    async def eod(request):
        queries.append(dict(request.query))
        return web.Response(body=body, content_type="application/json")

    health = Health(tmp_path, {})

    async def go():
        async with stub([web.get("/fmp", eod)]) as host:
            patch(fmp, host, monkeypatch)
            async with running(fmp, tmp_path, health):
                await until(lambda: "fmp" in health.last)

    asyncio.run(go())
    start = (datetime.now(UTC).date() - timedelta(days=60)).isoformat()
    assert queries == [{"symbol": "AAPL", "from": start, "apikey": KEY}]
    doc = json.loads((cache / "AAPL.json").read_bytes())
    assert doc["bars"] == json.loads(body)
    assert doc["sha256"] == hashlib.sha256(body).hexdigest()  # provable after expiry
    assert doc["licence"]["no_train"] is True
    assert sorted(p.name for p in cache.iterdir()) == ["AAPL.json", "RECENT.json"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["cache", "state", "watchlist.yaml"]
    assert [p.name for p in (tmp_path / "state").iterdir()] == ["fmp.json"]  # no tape


def test_fmp_keeps_to_its_daily_calls_and_skips_uncovered_symbols_across_restarts(
    tmp_path, monkeypatch
):
    setup(tmp_path, monkeypatch, fmp, ["MSFT", "AAPL"])
    monkeypatch.setattr(fmp, "DAILY_CALLS", 3)
    monkeypatch.setattr(fmp, "CHECK_S", 0.05)  # many checks in one day
    body = (FIXTURES / "fmp_eod.json").read_bytes()
    asked = []

    async def eod(request):
        asked.append(request.query["symbol"])
        if asked[-1] == "MSFT":
            return web.Response(status=402, text="Premium Query Parameter")
        return web.Response(body=body, content_type="application/json")

    async def go():
        async with stub([web.get("/fmp", eod)]) as host:
            patch(fmp, host, monkeypatch)
            async with running(fmp, tmp_path, Health(tmp_path, {})):
                await until(lambda: (tmp_path / "cache" / "fmp" / "AAPL.json").exists())
                await asyncio.sleep(0.3)
                assert asked == ["MSFT", "AAPL"]  # with a call to spare, MSFT isn't retried
                setup(tmp_path, monkeypatch, fmp, ["MSFT", "AAPL", "NVDA", "TSLA"])
                await asyncio.sleep(0.3)
            async with running(fmp, tmp_path, Health(tmp_path, {})):  # a restart, same day
                await asyncio.sleep(0.3)

    asyncio.run(go())
    # The third call was the last today, before and after the restart: TSLA waits, and
    # MSFT isn't asked again.
    assert asked == ["MSFT", "AAPL", "NVDA"]
    cached = sorted(p.name for p in (tmp_path / "cache" / "fmp").iterdir())
    assert cached == ["AAPL.json", "NVDA.json"]


def test_fred_tapes_every_vintage_of_each_observation(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, fred, watch=None)
    body = (FIXTURES / "fred.json").read_bytes()
    queries = []

    async def observations(request):
        queries.append(dict(request.query))
        return web.Response(body=body, content_type="application/json")

    cfg = {**load_feeds()["fred"], "symbols": ["CPIAUCSL"]}
    health = Health(tmp_path, {})

    async def go():
        async with stub([web.get("/fred", observations)]) as host:
            patch(fred, host, monkeypatch)
            async with running(fred, tmp_path, health, cfg):
                await until(lambda: "fred" in health.last)

    asyncio.run(go())
    start = (datetime.now(UTC).date() - timedelta(days=fred.HISTORY_DAYS)).isoformat()
    assert queries == [
        {
            "series_id": "CPIAUCSL",
            "api_key": KEY,
            "file_type": "json",
            "observation_start": start,
            "realtime_start": start,
            "realtime_end": "9999-12-31",
        }
    ]
    got = [
        (r["symbol"], r["source_ts"], r["payload"]["date"], r["payload"]["value"],
         r["payload"]["realtime_start"], r["payload"]["realtime_end"])
        for r in rows(tmp_path, "fred")
    ]
    assert got == [  # September as first published, then as revised
        ("CPIAUCSL", "2026-10-15", "2026-09-01", "325.100", "2026-10-15", "2026-11-12"),
        ("CPIAUCSL", "2026-11-13", "2026-09-01", "325.300", "2026-11-13", "9999-12-31"),
        ("CPIAUCSL", "2026-11-13", "2026-10-01", "326.000", "2026-11-13", "9999-12-31"),
        ("CPIAUCSL", "2026-11-13", "2026-11-01", ".", "2026-11-13", "9999-12-31"),
    ]
