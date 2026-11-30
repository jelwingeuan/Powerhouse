import asyncio
import contextlib
import json
import logging
import re
import types
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from powerhouse import collectors
from powerhouse.collectors import coinbase, edgar, halts, kraken
from powerhouse.feeds import load_feeds
from powerhouse.net import Net
from powerhouse.tape import Tape

FIXTURES = Path(__file__).parent / "fixtures"
GOLDEN = Path(__file__).parent / "golden"
RECEIVED_TS = re.compile(rb'"received_ts":"[^"]*"')
WS, HTTP = "ws://127.0.0.1:{port}/", "http://127.0.0.1:{port}/"


class Beats:
    def __init__(self):
        self.n = 0

    def beat(self, feed, ts=None):
        self.n += 1


def tape_bytes(data_dir: Path, source: str) -> bytes:
    return b"".join(p.read_bytes() for p in sorted((data_dir / "tape" / source).glob("*.jsonl")))


def assert_golden(data_dir: Path, source: str) -> None:
    got, want = tape_bytes(data_dir, source), (GOLDEN / f"{source}.jsonl").read_bytes()
    assert RECEIVED_TS.sub(b"", got) == RECEIVED_TS.sub(b"", want)


async def until(cond, timeout=5.0):
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


@contextlib.asynccontextmanager
async def collector(mod, data_dir, monkeypatch, handler, url):
    """Run one collector against a local stub until the block ends."""
    app = web.Application()
    app.add_routes([web.get("/", handler)])
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    monkeypatch.setattr(mod, "URL", url.format(port=server.port))
    net, tape, beats, stop = Net({"127.0.0.1"}), Tape(data_dir), Beats(), asyncio.Event()
    task = asyncio.create_task(mod.run(net, tape, beats, load_feeds()[mod.SOURCE], stop))
    try:
        yield beats
    finally:
        stop.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await net.close()
        tape.close()
        await server.close()


def ws_stub(sessions, subscribes):
    """Each connection reads its subscribe messages, sends its frames, then goes silent."""
    received, conns = [], []

    async def handler(request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        frames = sessions[len(conns)] if len(conns) < len(sessions) else []
        conns.append(ws)
        for _ in range(subscribes):
            received.append(json.loads((await ws.receive()).data))
        for frame in frames:
            await ws.send_str(frame)
        async for _ in ws:
            pass
        return ws

    return handler, received, conns


SUBSCRIBE = {
    coinbase: [
        {"type": "subscribe", "product_ids": ["BTC-USD", "ETH-USD"], "channel": "ticker_batch"},
        {"type": "subscribe", "channel": "heartbeats"},
    ],
    kraken: [
        {"method": "subscribe", "params": {"channel": "ticker", "symbol": ["BTC/USD", "ETH/USD"]}}
    ],
}


@pytest.mark.parametrize("mod", [coinbase, kraken], ids=lambda m: m.SOURCE)
def test_ws_frames_reach_the_tape_and_only_ticks_beat(mod, tmp_path, monkeypatch):
    frames = (FIXTURES / f"{mod.SOURCE}.jsonl").read_text(encoding="utf-8").splitlines()
    ticks = sum(json.loads(f).get("channel") in ("ticker", "ticker_batch") for f in frames)
    handler, received, conns = ws_stub([frames], len(SUBSCRIBE[mod]))

    async def go():
        async with collector(mod, tmp_path, monkeypatch, handler, WS) as beats:
            await until(lambda: beats.n == ticks)
            await asyncio.sleep(0.3)  # the stub is silent now
            assert beats.n == ticks < len(frames)  # heartbeats and replies don't beat
            assert len(conns) == 1

    asyncio.run(go())
    assert received == SUBSCRIBE[mod]
    assert_golden(tmp_path, mod.SOURCE)


def test_coinbase_sequence_gap_resubscribes(tmp_path, monkeypatch):
    monkeypatch.setattr(collectors, "RECONNECT_FLOOR_S", 0.01)
    frames = (FIXTURES / "coinbase.jsonl").read_text(encoding="utf-8").splitlines()
    gapped = [frames[0], frames[1], frames[4]]  # sequence_num 0, 1, 4
    handler, received, conns = ws_stub([gapped, frames[:1]], 2)

    async def go():
        async with collector(coinbase, tmp_path, monkeypatch, handler, WS) as beats:
            await until(lambda: len(conns) == 2 and beats.n == 3)

    asyncio.run(go())
    assert received == SUBSCRIBE[coinbase] * 2
    rows = [json.loads(line) for line in tape_bytes(tmp_path, "coinbase").splitlines()]
    # The frame after the gap is dropped; the snapshot after resubscribing restores state.
    assert [r["symbol"] for r in rows] == ["BTC-USD", "ETH-USD", "BTC-USD"]


def test_reconnect_delay_doubles_from_a_5s_floor():
    assert [collectors.reconnect_delay(n) for n in range(8)] == [5, 10, 20, 40, 80, 160, 300, 300]


@pytest.mark.parametrize(
    "mod, fixture", [(edgar, "edgar.atom"), (halts, "halts.rss")], ids=["edgar", "halts"]
)
def test_polled_feed_reaches_the_tape(mod, fixture, tmp_path, monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "powerhouse-tests")
    body = (FIXTURES / fixture).read_bytes()
    agents = []

    async def handler(request):
        agents.append(request.headers.get("User-Agent"))
        return web.Response(body=body, content_type="application/xml")

    async def go():
        async with collector(mod, tmp_path, monkeypatch, handler, HTTP) as beats:
            await until(lambda: beats.n == 1)

    asyncio.run(go())
    assert len(agents) == 1
    if mod is edgar:
        assert agents == ["powerhouse-tests"]
    assert_golden(tmp_path, mod.SOURCE)


def test_append_new_skips_what_the_last_poll_had():
    rows = []
    tape = types.SimpleNamespace(append=lambda *record: rows.append(record))
    first = [("A", None, {"n": 1}), ("B", None, {"n": 2})]
    seen = collectors.append_new(tape, "s", "f", first, set())
    collectors.append_new(tape, "s", "f", [("B", None, {"n": 2}), ("B", None, {"n": 3})], seen)
    assert [r[4] for r in rows] == [{"n": 1}, {"n": 2}, {"n": 3}]  # a changed item counts as new


def test_edgar_stays_off_without_user_agent(tmp_path, monkeypatch, caplog):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)

    class NoNet:
        async def get(self, *args, **kw):
            raise AssertionError("edgar polled without a User-Agent")

    caplog.set_level(logging.WARNING)
    cfg = load_feeds()["edgar"]
    run = edgar.run(NoNet(), Tape(tmp_path), Beats(), cfg, asyncio.Event())
    asyncio.run(asyncio.wait_for(run, 1))
    assert not (tmp_path / "tape").exists()
    assert len([r for r in caplog.records if "SEC_USER_AGENT" in r.getMessage()]) == 1
