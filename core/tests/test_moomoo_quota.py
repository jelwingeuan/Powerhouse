"""moomoo quota: who would get OpenD's push quota, against a fake quote context."""

import json
from datetime import UTC, datetime, timedelta

import yaml
from test_moomoo import HK, US, Fake, poll

from powerhouse.collectors import moomoo_quota
from powerhouse.collectors.moomoo_quota import DOWN, HELD, SUBTYPES, allocate, report, wanted
from powerhouse.journal import Journal

NOW = datetime(2026, 12, 14, 15, tzinfo=UTC)


def plans(tmp_path, monkeypatch, items, watch):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    (tmp_path / "watchlist.yaml").write_text(yaml.safe_dump(watch), encoding="utf-8")
    (tmp_path / "plans.yaml").write_text(yaml.safe_dump(items), encoding="utf-8")
    j = Journal(tmp_path, now=lambda: NOW)
    j.sync_plans()
    return j


def test_open_plans_come_first_closest_to_their_entry_zone_then_the_watchlist(
        tmp_path, monkeypatch):
    items = [
        {"id": "P-1", "symbol": "NVDA", "entry": [140, 141], "stop": 137},
        {"id": "P-2", "symbol": "TSLA", "entry": 364, "stop": 358,
         "trigger": {"setup": "level", "level": 365}},
        {"id": "P-3", "symbol": "MSFT", "entry": 400, "stop": 390},  # no price yet
        {"id": "P-4", "symbol": "AMD", "entry": 100, "stop": 95, "expiry_day": "2026-12-01"},
        {"id": "P-5", "symbol": "META", "entry": 600, "stop": 590},
    ]
    j = plans(tmp_path, monkeypatch, items, ["AAPL", "HK.00700", "BTC-USD", "NVDA"])
    (tmp_path / "plans.yaml").write_text(yaml.safe_dump(items[:4]), encoding="utf-8")  # P-5 gone
    j.sync_plans()
    j.close()
    want = wanted(tmp_path, {"BTC-USD"}, {"NVDA": 150.0, "TSLA": 365.0}, NOW)
    got, missed = allocate(want, 300, {}, NOW)
    assert [(a["symbol"], a["why"]) for a in got] == [
        ("TSLA", "trigger P-2"), ("NVDA", "plan P-1"), ("MSFT", "plan P-3"),
        ("AAPL", "watchlist 1"), ("HK.00700", "watchlist 2")]  # NVDA once, no crypto
    assert all(a["subtypes"] == SUBTYPES for a in got) and missed == []


def test_a_symbol_gets_all_three_subtypes_or_none(tmp_path):
    want = [("AAPL", "watchlist 1", None), ("MSFT", "watchlist 2", None),
            ("NVDA", "watchlist 3", None)]
    got, missed = allocate(want, 7, {}, NOW)
    assert [a["symbol"] for a in got] == ["AAPL", "MSFT"]
    assert missed == [{"symbol": "NVDA", "why": "no room: needs 3 subscriptions, 1 left"}]


def test_a_slot_is_held_a_minute(tmp_path):
    want = [("TSLA", "plan P-1", 0.01), ("AAPL", "watchlist 1", None)]
    got, missed = allocate(want, 3, {"AAPL": NOW - timedelta(seconds=30)}, NOW)
    assert [(a["symbol"], a["why"]) for a in got] == [("AAPL", "watchlist 1")]
    assert [m["symbol"] for m in missed] == ["TSLA"]
    got, missed = allocate(want, 3, {"AAPL": NOW - timedelta(seconds=61)}, NOW)
    assert [a["symbol"] for a in got] == ["TSLA"] and [m["symbol"] for m in missed] == ["AAPL"]
    got, _ = allocate([], 6, {"AAPL": NOW - timedelta(seconds=10)}, NOW)  # no longer wanted
    assert got == [{"symbol": "AAPL", "subtypes": SUBTYPES, "why": HELD}]


def test_opend_down_writes_null_blocks_and_misses_everything(tmp_path, monkeypatch):
    plans(tmp_path, monkeypatch, [], ["AAPL"])
    fake = Fake({}, sub=(-1, "Connect timeout"))
    held = {"AAPL": NOW - timedelta(seconds=5)}
    doc = report(fake, tmp_path, set(), {}, held, NOW)
    assert (doc["opend"], doc["subscription"], doc["history"]) == ("down", None, None)
    assert doc["allocation"] == [] and doc["missed"] == [{"symbol": "AAPL", "why": DOWN}]
    assert held == {} and fake.quota_calls == ["query_subscription"]


def test_a_history_error_is_a_null_block_only(tmp_path, monkeypatch):
    plans(tmp_path, monkeypatch, [], ["AAPL"])
    doc = report(Fake({}, history=(-1, "busy")), tmp_path, set(), {}, {}, NOW)
    assert doc["opend"] == "up" and doc["history"] is None
    assert doc["subscription"] == {"used": 0, "left": 300}
    assert [a["symbol"] for a in doc["allocation"]] == ["AAPL"]


def test_the_collector_writes_the_file_atomically_once_per_five_minutes(tmp_path, monkeypatch):
    moves = []
    real = moomoo_quota.os.replace
    monkeypatch.setattr(moomoo_quota.os, "replace", lambda a, b: (moves.append((a, b)),
                                                                   real(a, b)))
    fake = Fake({"HK": (0, [HK]), "US": (0, [US])})
    poll(tmp_path, monkeypatch, fake, ["HK.00700", "AAPL", "BTC-USD"], calls=6)
    path = tmp_path / "state" / "moomoo_quota.json"
    assert moves == [(path.with_name("moomoo_quota.json.tmp"), path)]  # first pass only
    assert fake.quota_calls == ["query_subscription", "get_history_kl_quota"]
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert set(doc) == {"ts", "opend", "subscription", "history", "allocation", "missed"}
    assert datetime.fromisoformat(doc["ts"]).tzinfo is not None and doc["opend"] == "up"
    assert doc["subscription"] == {"used": 0, "left": 300}
    assert doc["history"] == {"used": 1, "left": 99, "symbols": [
        {"code": "HK.00700", "ts": "2026-12-14T02:00:00+00:00"}]}
    assert doc["allocation"] == [
        {"symbol": "HK.00700", "subtypes": ["K_1M", "QUOTE", "TICKER"], "why": "watchlist 1"},
        {"symbol": "AAPL", "subtypes": ["K_1M", "QUOTE", "TICKER"], "why": "watchlist 2"}]
    assert doc["missed"] == []
