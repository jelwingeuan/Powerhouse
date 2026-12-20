"""Today's render model on fixture data; the three goldens are the app's contract.

PH_WRITE_GOLDENS=1 rewrites app/src/contracts/today.*.json from these scenarios.
"""

import contextlib
import json
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from powerhouse import entries, render
from powerhouse.journal import Journal
from powerhouse.router import insert_alert, open_outbox
from powerhouse.tape import Tape

NOW = datetime(2026, 12, 1, 14, 42, tzinfo=UTC)  # Tuesday 09:42 in New York, regular session
CONTRACTS = Path(__file__).parents[2] / "app" / "src" / "contracts"
BANNED = re.compile(r"(?i)buy|sell|trade|send|execute|place")
ALLOWED = "5 of 5 inputs · by your posture rule · ceiling {0}% · band {0}"
NOT_ENOUGH = "3 of 5 inputs · macro regime: no data · market top: no data"


def ago(at=None, **kw) -> str:
    return ((at or NOW) - timedelta(**kw)).isoformat()


def feeds(data: Path, at=None, **states) -> None:
    """state/feeds.json as the watchdog writes it, 2 s before at (NOW).
    states: name=(age_s, limit_s, state)."""
    doc = {"ts": ago(at, seconds=2), "session": "regular", "feeds": {
        n: {"last_tick": ago(at, seconds=a + 2), "age_s": a, "limit_s": lim, "blind": s == "blind",
            "idle": s == "idle"} for n, (a, lim, s) in states.items()}}
    (data / "state").mkdir(parents=True, exist_ok=True)
    (data / "state" / "feeds.json").write_text(json.dumps(doc))


def plans(data: Path, *rows: str) -> None:
    (data / "plans.yaml").write_text("".join(f"- {r}\n" for r in rows))
    with contextlib.closing(Journal(data, now=lambda: NOW - timedelta(hours=1))) as j:
        j.sync_plans()


def ticks(data: Path, *rows) -> None:
    """(source, symbol, price, seconds old)"""
    tape = Tape(data)
    for source, symbol, price, old in rows:
        feed, field = {"coinbase": ("ticker", "price"), "finnhub": ("trade", "p")}[source]
        tape.append(source, feed, symbol, ago(seconds=old), {field: price}, ago(seconds=old))
    tape.close()


def posture(data: Path, verdict: str, why: str, when: datetime, price=None, close=None) -> None:
    with contextlib.closing(Journal(data, now=lambda: when)) as j:
        quote = {"source": "finnhub quote", "as_of": when.isoformat(),
                 "payload": {"symbol": "SPY", "price": price}}
        call = j.record_call("posture", "SPY", verdict, why, [quote], [], feed_flags={})
        if close is not None:
            j.add_outcome_slots(call, when.date())
            with j.db:
                j.db.execute("UPDATE outcomes SET value = ? WHERE call_id = ? AND horizon = 5",
                             (close, call))


def check(data: Path, plan: str, symbol: str, **failed) -> None:
    gates = [{"gate": g, "ok": g not in failed, "reason": failed.get(g, "ok")}
             for g in ("discipline", "drawdown", "earnings", "sizing")]
    with contextlib.closing(Journal(data, now=lambda: NOW - timedelta(minutes=30))) as j:
        j.record_call("rule_check", symbol, "rules", json.dumps(
            {"plan": plan, "version": 1, "gates": gates}), [], [], feed_flags={})


def alert(db, priority, kind, symbol, event, why, source, minutes, status=None) -> None:
    row = insert_alert(db, priority, kind, symbol, event, why, source, 4,
                       NOW - timedelta(minutes=minutes))
    if status:
        with db:
            db.execute("UPDATE outbox SET status = ? WHERE id = ?", (status, row))


def regular(data: Path) -> Path:
    feeds(data, coinbase=(3, 600, "ok"), kraken=(5, 600, "ok"), finnhub=(4, 300, "ok"),
          halts=(40, 180, "ok"))
    for day in range(30):  # this band's record: 20 of 30 held
        posture(data, "new entries allowed", ALLOWED.format(60), NOW - timedelta(days=40 + day),
                100.0, 101.0 if day < 20 else 99.0)
    posture(data, "cash priority", ALLOWED.format(40), NOW - timedelta(days=1, hours=1))
    posture(data, "new entries allowed", ALLOWED.format(60), NOW - timedelta(hours=1, minutes=12))
    plans(data,
          "{id: P-11, symbol: BTC-USD, entry: [95000, 96000], stop: 93000, target: 100000,"
          " expiry_day: 2026-12-11}",
          "{id: P-12, symbol: NVDA, entry: [140.5, 141.2], stop: 137.8, target: 146.5,"
          " expiry_day: 2026-12-11}",
          "{id: P-13, symbol: ETH-USD, entry: 3600, stop: 3700, expiry_day: 2026-12-11}",
          "{id: P-14, symbol: TSLA, entry: [250, 252], stop: 258, target: 230,"
          " expiry_day: 2026-12-11}")
    ticks(data, ("coinbase", "BTC-USD", "96500.00", 3), ("finnhub", "NVDA", 141.88, 4),
          ("coinbase", "ETH-USD", "3580.10", 41))
    check(data, "P-11", "BTC-USD")
    check(data, "P-12", "NVDA", discipline="max trades per session reached")  # mapped
    check(data, "P-14", "TSLA", earnings="reports Thu 03 Dec · 2 trading days")
    db = open_outbox(data)
    alert(db, "P0", "plan", "AMD", "stop breached at 120", "your plan P-7", "Finnhub", 180,
          "acked")
    alert(db, "P2", "filing", "MSFT", "S-3", "on your watchlist", "SEC EDGAR", 6, "held")
    alert(db, "P1", "plan", "AMD", "near your entry", "your plan P-7", "Finnhub", 3,
          "suppressed")
    alert(db, "P1", "plan", "NVDA", "near your entry", "your plan P-12 · 0.5% · ATR warming up",
          "Finnhub", 2)
    alert(db, "P0", "plan", "AAPL", "stop breached at 189.4", "your plan P-9", "Finnhub", 4 / 60)
    db.close()
    with contextlib.closing(Journal(data, now=lambda: NOW)) as j:  # J-2 rated, J-4 not yet
        entries.rate(j, 2, {"rating": "noise"})
        entries.rate(j, 2, {"rating": "useful"})  # the newest counts
    return data


def quiet(data: Path) -> Path:
    """The owner's $0 setup: no keys, no plans, not enough data for a posture."""
    feeds(data, coinbase=(3, 600, "ok"), kraken=(5, 600, "ok"), halts=(40, 180, "ok"),
          edgar=(65, 180, "idle"))
    posture(data, "Posture: not enough data", NOT_ENOUGH, NOW - timedelta(hours=1, minutes=12))
    return data


def blind(data: Path) -> Path:
    feeds(data, coinbase=(3, 600, "ok"), kraken=(5, 600, "ok"), finnhub=(310, 300, "blind"))
    (data / "MODE").write_text("PAUSE_ALERTS+PAUSE_LLM")
    plans(data,
          "{id: P-11, symbol: BTC-USD, entry: [95000, 96000], stop: 93000, target: 100000,"
          " expiry_day: 2026-12-11}",
          "{id: P-12, symbol: NVDA, entry: [140.5, 141.2], stop: 137.8, target: 146.5,"
          " expiry_day: 2026-12-11}")
    ticks(data, ("coinbase", "BTC-USD", "96500.00", 3), ("finnhub", "NVDA", 141.88, 312))
    db = open_outbox(data)
    with db:  # as the watchdog queues it
        db.execute("INSERT INTO outbox(created_ts, priority, kind, text, dedupe_key)"
                   " VALUES (?, 'P0', 'blind', 'WATCHER BLIND: finnhub, last tick 5m 0s', 'b')",
                   (ago(seconds=12),))
    db.close()
    return data


EOD = datetime(2026, 12, 1, 21, 20, tzinfo=UTC)  # Tuesday 16:20 in New York


def eod(data: Path) -> Path:
    """After 16:15: NVDA's plan text copied at 10:42 and not answered yet, nor the questions."""
    feeds(data, EOD, coinbase=(3, 600, "ok"), kraken=(5, 600, "ok"), finnhub=(1200, 300, "idle"))
    plans(data, "{id: P-12, symbol: NVDA, entry: [140.5, 141.2], stop: 137.8, target: 146.5,"
          " expiry_day: 2026-12-11}")
    with contextlib.closing(Journal(data, now=lambda: NOW + timedelta(hours=1))) as j:
        entries.copy(j, "P-12", {})
    return data


SCENARIOS = {"regular": regular, "quiet": quiet, "blind": blind, "eod": eod}
WHEN = {"eod": EOD}


@pytest.mark.parametrize("name", SCENARIOS)
def test_goldens_round_trip(tmp_path, name):
    model = render.today(SCENARIOS[name](tmp_path), WHEN.get(name, NOW))
    text = json.dumps(model, indent=2, ensure_ascii=False) + "\n"
    path = CONTRACTS / f"today.{name}.json"
    if os.environ.get("PH_WRITE_GOLDENS") == "1":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    assert json.loads(text) == model
    assert json.loads(path.read_bytes()) == model


def test_no_surface_string_has_a_banned_verb():
    def strings(x):
        if isinstance(x, dict):
            return [s for v in x.values() for s in strings(v)]
        if isinstance(x, list):
            return [s for v in x for s in strings(v)]
        return [x] if isinstance(x, str) else []

    said = [s for name in SCENARIOS
            for s in strings(json.loads((CONTRACTS / f"today.{name}.json").read_bytes()))]
    # A skill's "trades" reason is mapped to the label, not withheld.
    assert "NVDA · P-12 · discipline gate · max entries per session reached" in said
    assert [s for s in said if BANNED.search(s)] == []


def test_a_stale_quote_has_no_value(tmp_path):
    plans(tmp_path, "{id: P-1, symbol: ETH-USD, entry: 3600, stop: 3700}")
    for old, value, text in ((29, 3580.1, "3,580.10"), (41, None, "stale 41s")):
        ticks(tmp_path, ("coinbase", "ETH-USD", "3580.10", old))
        (row,) = render.today(tmp_path, NOW)["closest"]
        assert (row["price"]["value"], row["price"]["text"]) == (value, text)
        assert row["price"]["stale"] is (value is None)
        assert (row["rail"]["pos"] is None) is (value is None)


def test_rails_place_stop_entry_target_and_price_for_long_and_short():
    # 0 is the stop, 1 the target, whichever way the plan points.
    assert render._rail("LONG", 100, 104, 106, 120, 110) == {
        "pos": 0.5, "entry_lo": 0.2, "entry_hi": 0.3}
    assert render._rail("SHORT", 120, 104, 106, 100, 110) == {
        "pos": 0.5, "entry_lo": 0.7, "entry_hi": 0.8}
    # No target: the rail ends one stop distance past the far edge of the zone.
    assert render._rail("LONG", 100, 104, 106, None, None) == {
        "pos": None, "entry_lo": 0.3333, "entry_hi": 0.5}
    assert render._rail("SHORT", 110, 100, 100, None, 95) == {
        "pos": 0.75, "entry_lo": 0.5, "entry_hi": 0.5}
    # Past the stop or the target the dot sits at the end.
    assert render._rail("LONG", 100, 104, 106, 120, 98)["pos"] == 0.0
    assert render._rail("SHORT", 120, 104, 106, 100, 90)["pos"] == 1.0


def test_each_closest_row_carries_the_plans_two_entry_prices(tmp_path):
    plans(tmp_path, "{id: P-1, symbol: NVDA, entry: [140.5, 141.2], stop: 137.8}",
          "{id: P-2, symbol: ETH-USD, entry: 3600, stop: 3700}")
    zones = {r["plan_id"]: r["zone"] for r in render.today(tmp_path, NOW)["closest"]}
    assert zones == {"P-1": {"lo": 140.5, "hi": 141.2}, "P-2": {"lo": 3600.0, "hi": 3600.0}}


def test_quiet_line_only_when_nothing_needs_you_and_no_feed_is_blind(tmp_path):
    feeds(tmp_path, coinbase=(3, 600, "ok"))
    assert render.today(tmp_path, NOW)["quiet_line"] == (
        "Nothing needs you · all feeds checked 2s ago")
    feeds(tmp_path, coinbase=(3, 600, "ok"), finnhub=(310, 300, "blind"))
    assert render.today(tmp_path, NOW)["quiet_line"] is None
    feeds(tmp_path, coinbase=(3, 600, "ok"))
    db = open_outbox(tmp_path)
    alert(db, "P1", "plan", "NVDA", "near your entry", "your plan P-12", "Finnhub", 2)
    db.close()
    model = render.today(tmp_path, NOW)
    assert model["quiet_line"] is None and model["tray"]["state"] == "attention"


def test_a_blind_p0_never_pins_and_blindness_reads_the_same_everywhere(tmp_path):
    # A Coinbase blip 3 days ago, delivered with no ack possible ($0 stack), every feed ok now.
    feeds(tmp_path, coinbase=(3, 600, "ok"))
    db = open_outbox(tmp_path)
    with db:
        db.execute("INSERT INTO outbox(created_ts, priority, kind, text, dedupe_key, status)"
                   " VALUES (?, 'P0', 'blind', 'WATCHER BLIND: coinbase, last tick 10m 3s',"
                   " 'b', 'delivered')", (ago(hours=72),))
    db.close()
    model = render.today(tmp_path, NOW)
    assert (model["needs_you"], model["tray"]["state"], model["banner"]) == ([], "calm", None)
    # Blind now and never ticked: one line on the banner and the tray, never "last tick 5m".
    feeds(tmp_path, coinbase=(3, 600, "ok"), finnhub=(310, 300, "blind"))
    doc = json.loads((tmp_path / "state" / "feeds.json").read_bytes())
    doc["feeds"]["finnhub"]["last_tick"] = None
    (tmp_path / "state" / "feeds.json").write_text(json.dumps(doc))
    model = render.today(tmp_path, NOW)
    said = "Blind · Finnhub · last tick never · timing calls off"
    assert (model["banner"], model["tray"]["tooltip"]) == (said, said)
    assert model["tray"]["state"] == "blind" and model["needs_you"] == []


def test_alert_rows_take_an_ack_and_the_flyout_holds_the_panel_rows(tmp_path):
    db = open_outbox(regular(tmp_path))
    alert(db, "P0", "plan", "TSLA", "stop breached at 258", "your plan P-14", "Finnhub", 0)
    db.close()
    model = render.today(tmp_path, NOW)
    needs, flyout = model["needs_you"], model["flyout"]
    assert [(n["id"].split(":")[0], n["ack"]) for n in needs] == [
        ("alert", True)] * 3 + [("eod", False)] + [("gate", False)] * 2  # gates clear on a pass
    assert set(flyout) == {"verdict", "p0", "since", "closest", "next_event", "mode", "ai"}
    assert flyout["p0"] == needs[0] and flyout["p0"]["text"].startswith("TSLA")  # the newest
    assert flyout["closest"] == model["closest"][:2]
    assert flyout["since"] == len(model["since"]["items"]) == 2
    assert (flyout["verdict"], flyout["next_event"], flyout["mode"], flyout["ai"]) == (
        "New entries allowed.", None, "Running", "AI off")
