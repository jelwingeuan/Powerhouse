"""moomoo against a fake quote context: no OpenD, no network."""

import asyncio
import json
import logging
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import yaml

from powerhouse import __main__ as core
from powerhouse.collectors import finnhub, moomoo
from powerhouse.feeds import load_feeds
from powerhouse.health import Health
from powerhouse.tape import Tape

HK = {"code": "HK.00700", "update_time": "2026-12-14 10:00:00", "last_price": 412.4,
      "pe_ratio": float("nan")}
US = {"code": "US.AAPL", "update_time": "2026-12-11 15:59:59.500", "last_price": 251.0,
      "pe_ratio": 31.2}


class Fake:
    """A quote context: answers per market, (0, rows) or (-1, text); a code in `bad` fails
    any call that asks for it, as OpenD does. Counts calls. sub and history are the quota
    answers, as the SDK returns them; quota_calls counts those. state is get_global_state's."""

    def __init__(self, answers, bad=None, sub=None, history=None, state=None):
        self.answers, self.bad, self.calls, self.closed = answers, bad or {}, [], False
        self.sub = sub or (0, {"total_used": 0, "own_used": 0, "remain": 300,
                               "sub_list": {}})
        self.history = history or (0, (1, 99, [{"code": "HK.00700", "name": "N/A",
                                                "request_time": "2026-12-14 10:00:00"}]))
        self.quota_calls = []
        self.state = state or (0, {"qot_logined": True})

    def get_global_state(self):
        return self.state

    def query_subscription(self, is_all_conn=True):
        self.quota_calls.append("query_subscription")
        return self.sub

    def get_history_kl_quota(self, get_detail=False):
        self.quota_calls.append("get_history_kl_quota")
        return self.history

    def get_market_snapshot(self, codes):
        self.calls.append(codes)
        if wrong := [c for c in codes if c in self.bad]:
            return -1, self.bad[wrong[0]]
        ret, rows = self.answers[codes[0][:2]]
        return ret, pd.DataFrame([r for r in rows if r["code"] in codes]) if ret == 0 else rows

    def close(self):
        self.closed = True


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def tape_rows(data_dir: Path) -> list[dict]:
    files = sorted((data_dir / "tape" / "moomoo").glob("*.jsonl"))
    return [json.loads(line) for p in files for line in p.read_text(encoding="utf-8").splitlines()]


def poll(tmp_path, monkeypatch, fake, watch, calls=1):
    """Runs the collector until it made `calls` snapshot calls; returns its Health."""
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(moomoo, "CONTEXT", lambda *a: fake)
    monkeypatch.setattr(moomoo, "POLL_S", 0.01)
    (tmp_path / "watchlist.yaml").write_text(yaml.safe_dump(watch), encoding="utf-8")
    cfg = load_feeds()["moomoo"]
    health = Health(tmp_path, {"moomoo": cfg["cadence"]},
                    now=Clock(datetime(2026, 12, 14, 15, tzinfo=UTC)))

    async def go():
        tape, stop = Tape(tmp_path, {"moomoo": cfg["licence"]}), asyncio.Event()
        task = asyncio.create_task(moomoo.run(None, tape, health, cfg, stop))
        async with asyncio.timeout(5):
            while len(fake.calls) < calls:
                await asyncio.sleep(0.005)
        stop.set()
        await task
        tape.close()

    asyncio.run(go())
    assert fake.closed
    return health


def test_snapshots_become_tape_records_in_utc(tmp_path, monkeypatch):
    fake = Fake({"HK": (0, [HK]), "US": (0, [US])})
    health = poll(tmp_path, monkeypatch, fake, ["HK.00700", "AAPL", "BTC-USD"], calls=4)
    assert sorted(fake.calls[:2]) == [["HK.00700"], ["US.AAPL"]]  # no crypto pair asked
    got = {r["symbol"]: r for r in tape_rows(tmp_path)}  # unchanged rows are taped once
    assert len(tape_rows(tmp_path)) == 2
    hk, us = got["HK.00700"], got["AAPL"]
    assert (hk["source"], hk["feed"]) == ("moomoo", "snapshot")
    assert hk["source_ts"] == "2026-12-14T02:00:00+00:00"  # Hong Kong, UTC+8
    assert us["source_ts"] == "2026-12-11T20:59:59.500000+00:00"  # New York, EST
    assert hk["payload"]["pe_ratio"] is None and us["payload"]["code"] == "US.AAPL"
    assert us["payload"]["last_price"] == 251.0
    assert hk["no_train"] and hk["purge_on_cancel"]
    assert "moomoo" in health.last


def test_a_market_without_quote_right_stops_only_that_market(tmp_path, monkeypatch, caplog):
    fake = Fake({"HK": (-1, "No right to get the quote"), "US": (0, [US])})
    with caplog.at_level(logging.WARNING):
        health = poll(tmp_path, monkeypatch, fake, ["HK.00700", "AAPL"], calls=4)
    assert [c for c in fake.calls if c[0].startswith("HK.")] == [["HK.00700"]]  # asked once
    assert [r["symbol"] for r in tape_rows(tmp_path)] == ["AAPL"]
    assert "moomoo" in health.last
    assert sum("off until restart" in r.message for r in caplog.records) == 1


def test_one_rejected_code_costs_only_itself(tmp_path, monkeypatch, caplog):
    fake = Fake({"HK": (0, [HK]), "US": (0, [US])}, bad={"HK.99999": "Unknown stock"})
    with caplog.at_level(logging.WARNING):
        poll(tmp_path, monkeypatch, fake, ["HK.00700", "HK.99999", "AAPL"], calls=6)
    hk = [c for c in fake.calls if c[0].startswith("HK.")]
    assert hk[:4] == [["HK.00700", "HK.99999"], ["HK.00700"], ["HK.99999"], ["HK.00700"]]
    assert sorted(r["symbol"] for r in tape_rows(tmp_path)) == ["AAPL", "HK.00700"]
    named = [r.message for r in caplog.records if "HK.99999" in r.message]
    assert named == ["moomoo HK.99999 skipped until restart: Unknown stock"]


def test_opend_down_is_not_asked_one_code_at_a_time(tmp_path, monkeypatch):
    fake = Fake({"HK": (-1, "Connect timeout")})
    poll(tmp_path, monkeypatch, fake, ["HK.00700", "HK.00005"], calls=2)
    assert fake.calls[:2] == [["HK.00700", "HK.00005"]] * 2


def test_a_repeating_unexplained_error_is_not_split_again(tmp_path, monkeypatch):
    fake = Fake({"HK": (-1, "Unknown error")})  # no code answers alone either
    poll(tmp_path, monkeypatch, fake, ["HK.00700", "HK.00005"], calls=4)
    pair = ["HK.00700", "HK.00005"]
    assert fake.calls[:4] == [pair, ["HK.00700"], ["HK.00005"], pair]


def test_no_quote_right_anywhere_fails_the_feed(tmp_path, monkeypatch):
    fake = Fake({"HK": (-1, "No right to get the quote")})
    health = poll(tmp_path, monkeypatch, fake, ["HK.00700"])
    assert "moomoo" in health.blind


def test_unreachable_opend_never_beats_and_logs_once(tmp_path, monkeypatch, caplog):
    fake = Fake({"US": (-1, "Connect timeout")})
    with caplog.at_level(logging.WARNING):
        health = poll(tmp_path, monkeypatch, fake, ["AAPL"], calls=3)
    assert "moomoo" not in health.last and "moomoo" not in health.blind  # the cadence decides
    assert tape_rows(tmp_path) == []
    assert sum("Connect timeout" in r.message for r in caplog.records) == 1


def test_an_empty_watchlist_idles(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))  # no watchlist.yaml
    fake = Fake({})
    monkeypatch.setattr(moomoo, "CONTEXT", lambda *a: fake)
    cfg = load_feeds()["moomoo"]
    health = Health(tmp_path, {"moomoo": cfg["cadence"]})

    async def once(stop, seconds):  # one pass, then out
        return True

    monkeypatch.setattr(moomoo.collectors, "wait", once)
    asyncio.run(moomoo.run(None, None, health, cfg, asyncio.Event()))
    assert "moomoo" in health.idling and fake.calls == [] and fake.closed


def test_the_feed_starts_only_with_a_grant(tmp_path, monkeypatch, caplog):
    monkeypatch.delenv("PH_FEEDS", raising=False)
    with caplog.at_level(logging.INFO):
        assert "moomoo" not in core.pick_feeds(tmp_path)  # no exceptions.yaml
    assert "moomoo off: no exception granted" in caplog.text
    (tmp_path / "exceptions.yaml").write_text("")
    assert "moomoo" not in core.pick_feeds(tmp_path)
    (tmp_path / "exceptions.yaml").write_text("other: {granted: '2026-12-14T00:00:00Z'}\n")
    assert "moomoo" not in core.pick_feeds(tmp_path)
    monkeypatch.setenv("PH_FEEDS", "moomoo,halts")  # naming it doesn't bypass the grant
    assert list(core.pick_feeds(tmp_path)) == ["halts"]
    (tmp_path / "exceptions.yaml").write_text("moomoo: {granted: '2026-12-14T00:00:00Z'}\n")
    assert list(core.pick_feeds(tmp_path)) == ["moomoo", "halts"]
    monkeypatch.delenv("PH_FEEDS")
    assert "moomoo" in core.pick_feeds(tmp_path) and "finnhub" in core.pick_feeds(tmp_path)


def test_finnhub_never_subscribes_hk_symbols(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    (tmp_path / "watchlist.yaml").write_text("[HK.00700, AAPL]", encoding="utf-8")
    sent = []

    class Ws:
        async def send_json(self, m):
            sent.append(m)

    assert asyncio.run(finnhub._sync(Ws(), [])) == ["AAPL"]
    assert sent == [{"type": "subscribe", "symbol": "AAPL"}]


def test_the_sdk_logs_under_the_data_dir_and_never_to_the_console(tmp_path, monkeypatch, capfd):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(moomoo, "PORT", 1)  # nothing listens: it only retries in the background
    before, out = set(threading.enumerate()), []
    t = threading.Thread(target=lambda: out.append(moomoo._open(tmp_path / "data", "127.0.0.1")))
    t.start()
    t.join()
    time.sleep(3)  # its reconnect warnings come about every 3 s
    out[0].close()
    assert capfd.readouterr() == ("", "")  # stdout isn't redacted; stderr is phd.log
    from futu import SysConfig

    assert SysConfig.get_all_thread_daemon()
    assert all(t.daemon for t in set(threading.enumerate()) - before)  # none holds up the exit
    assert list((tmp_path / "data" / "logs" / "moomoo").rglob("*.log"))
    assert not home.exists()
