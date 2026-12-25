"""Today's render model on fixture data; the goldens are the app's contract.

PH_WRITE_GOLDENS=1 rewrites app/src/contracts/today.*.json from these scenarios.
"""

import contextlib
import json
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from powerhouse import collectors, entries, render
from powerhouse.collectors.moomoo import LAST
from powerhouse.collectors.moomoo_history import DAILY, NEEDS
from powerhouse.health import NET
from powerhouse.journal import Journal
from powerhouse.router import insert_alert, open_outbox
from powerhouse.tape import Tape

NOW = datetime(2026, 12, 1, 14, 42, tzinfo=UTC)  # Tuesday 09:42 in New York, regular session
CONTRACTS = Path(__file__).parents[2] / "app" / "src" / "contracts"
BANNED = re.compile(r"(?i)buy|sell|trade|send|execute|place")
ALLOWED = "5 of 5 inputs · by your posture rule · ceiling {0}% · band {0}"
FIX = {"moomoo": "open OpenD and sign in"}
NOT_ENOUGH = "3 of 5 inputs · macro regime: no data · market top: no data"


def ago(at=None, **kw) -> str:
    return ((at or NOW) - timedelta(**kw)).isoformat()


def feeds(data: Path, at=None, **states) -> None:
    """state/feeds.json as the watchdog writes it, 2 s before at (NOW).
    states: name=(age_s, limit_s, state)."""
    doc = {"ts": ago(at, seconds=2), "session": "regular", "off": [], "feeds": {
        n: {"last_tick": None if s == "starting" else ago(at, seconds=a + 2), "age_s": a,
            "limit_s": lim, "blind": s == "blind", "idle": s == "idle",
            "starting": s == "starting", "fix": FIX.get(n, NET) if s == "blind" else None}
        for n, (a, lim, s) in states.items()}}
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


MINE = (("HK.00700", "TENCENT", 612.5, 605.0), ("AAPL", "Apple", 278.43, 281.2),
        ("NVDA", "NVIDIA", 182.9, 180.55), ("HK.09988", "BABA-W", 158.3, 158.3),
        ("VOO", "Vanguard S&P 500 ETF", 631.12, 628.4), ("MSFT", "Microsoft", 502.77, 499.0))


def connected(data: Path, opend="up") -> Path:
    """moomoo allowed, OpenD signed in and the owner's moomoo lists read; no file edited."""
    collectors.write_json(data / "state" / "moomoo_quota.json", {
        "ts": ago(minutes=1), "opend": opend})
    if opend == "up":
        collectors.write_json(data / "state" / "moomoo_watchlist.json", {
            "ts": ago(minutes=1), "symbols": [{"symbol": s, "name": n} for s, n, *_ in MINE]})
    (data / "watchlist.yaml").write_text("# Your watchlist\n")
    return data


def starting(data: Path) -> Path:
    """Just signed in: nothing has ticked yet, and nothing is wrong."""
    feeds(data, coinbase=(1, 600, "ok"), kraken=(2, 600, "ok"), halts=(20, 180, "starting"),
          moomoo=(20, 600, "starting"))
    return connected(data)


def firstday(data: Path) -> Path:
    """moomoo connected minutes ago: prices, its watchlist and a posture, no plan yet."""
    feeds(data, coinbase=(3, 600, "ok"), kraken=(5, 600, "ok"), halts=(40, 180, "ok"),
          moomoo=(12, 600, "ok"))
    posture(data, "new entries allowed", ALLOWED.format(60), NOW - timedelta(minutes=2))
    collectors.write_json(data / LAST, {"ts": ago(seconds=14), "refused": [], "rows": {
        s: {"price": price, "prev_close": prev, "name": n, "seen": ago(seconds=14),
            # Tencent's close came from Hong Kong's closing auction, at 16:08
            "ts": ago(hours=6, minutes=34) if s.startswith("HK.") else ago(seconds=15)}
        for s, n, price, prev in MINE}})
    for symbol in {s for need in NEEDS.values() for s in need}:
        collectors.write_json(data / DAILY / f"{symbol}.json", {"symbol": symbol, "bars": []})
    return connected(data)


SCENARIOS = {"regular": regular, "quiet": quiet, "blind": blind, "eod": eod,
             "starting": starting, "firstday": firstday}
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
    # An older core's feeds.json has no word on what to do.
    feeds(tmp_path, coinbase=(3, 600, "ok"), finnhub=(310, 300, "blind"))
    doc = json.loads((tmp_path / "state" / "feeds.json").read_bytes())
    doc["feeds"]["finnhub"] |= {"last_tick": None, "fix": None}
    (tmp_path / "state" / "feeds.json").write_text(json.dumps(doc))
    model = render.today(tmp_path, NOW)
    said = "Blind · Finnhub · last tick never · timing calls off"
    assert (model["banner"], model["tray"]["tooltip"]) == (said, said)
    assert model["tray"]["state"] == "blind" and model["needs_you"] == []


def test_a_real_outage_names_what_stopped_and_what_to_do(tmp_path):
    connected(tmp_path, "down")
    feeds(tmp_path, coinbase=(700, 600, "blind"), kraken=(700, 600, "blind"),
          moomoo=(700, 600, "blind"))
    model = render.today(tmp_path, NOW)
    assert model["banner"] == model["tray"]["tooltip"] == (
        "Coinbase, Kraken stopped: check your internet connection"
        " · moomoo stopped: open OpenD and sign in · timing calls off")
    assert model["blind"] == ["Coinbase", "Kraken", "moomoo"]


def test_a_starting_feed_is_not_blind_and_says_so(tmp_path):
    model = render.today(starting(tmp_path), NOW)
    assert (model["blind"], model["banner"], model["tray"]["state"]) == ([], None, "calm")
    assert model["quiet_line"] == "Nothing needs you · starting: Nasdaq halts, moomoo"
    assert {f["feed"]: f["state"] for f in model["feeds"]}["moomoo"] == "starting"
    assert [w["price"]["text"] for w in model["watch"]] == ["no price yet"] * len(MINE)


def test_the_first_day_has_prices_a_list_and_a_posture_and_invents_no_plan(tmp_path):
    model = render.today(firstday(tmp_path), NOW)
    assert model["closest"] == [] and model["verdict"]["text"] == "New entries allowed."
    assert [(w["symbol"], w["price"]["text"], w["price"]["age"], w["change"]["text"])
            for w in model["watch"][:3]] == [
        ("HK.00700", "612.50", "close · Tue", "+1.24%"), ("AAPL", "278.43", "15s", "−0.99%"),
        ("NVDA", "182.90", "15s", "+1.30%")]
    assert model["watch"][3]["change"] is None  # shut, and equal to the previous close: unknown
    steps = {s["id"]: s for s in model["setup"]["steps"]}
    assert [i for i, s in steps.items() if s["state"] != "done"] == ["plan"]
    assert model["setup"]["done"] is False and steps["plan"]["action"] == "Write your first plan."
    assert steps["watchlist"]["text"] == "Following 6 names from your moomoo watchlist."
    plans(tmp_path, "{id: P-1, symbol: NVDA, entry: [179, 180], stop: 176}")
    model = render.today(tmp_path, NOW)
    assert model["setup"]["done"] is True and "NVDA" not in [w["symbol"] for w in model["watch"]]
    assert model["closest"][0]["price"]["text"] == "182.90"  # the plan has its price at once


def steps(data: Path) -> dict:
    return {s["id"]: (s["state"], s["text"], s["action"])
            for s in render.today(data, NOW)["setup"]["steps"]}


def test_setup_says_the_next_step_from_real_state_only(tmp_path):
    got = steps(tmp_path)  # nothing allowed, nothing read
    assert {k: v[0] for k, v in got.items()} == dict.fromkeys(
        ("allowed", "opend", "quotes", "history", "posture", "watchlist", "plan"), "todo")
    assert got["allowed"][2] == "Allow moomoo quotes."
    feeds(tmp_path, moomoo=(20, 600, "starting"))
    assert steps(tmp_path)["opend"][:2] == ("working", "Looking for OpenD.")  # no read yet
    for opend, text, action in (("down", "OpenD isn't open.", "Open OpenD and sign in."),
                                ("logged_out", "OpenD is open but signed out.",
                                 "Sign in to OpenD.")):
        connected(tmp_path, opend)
        assert steps(tmp_path)["opend"] == ("todo", text, action)
        assert steps(tmp_path)["quotes"][0] == "todo"
    connected(tmp_path)
    got = steps(tmp_path)
    assert got["quotes"] == ("working", "Waiting for the first prices.", None)
    assert got["history"][:2] == (
        "working", f"Daily history loaded: 0 of {len({s for n in NEEDS.values() for s in n})}"
        " market funds.")
    assert got["posture"][0] == "working"
    collectors.write_json(tmp_path / "state" / "moomoo_quota.json", {
        "ts": ago(), "opend": "up", "history": {"used": 100, "left": 0}})
    assert steps(tmp_path)["history"][1].endswith("is used up, so the rest come as it frees up.")
    feeds(tmp_path, moomoo=(12, 600, "ok"))
    collectors.write_json(tmp_path / LAST, {"ts": ago(), "refused": ["US"], "rows": {}})
    assert steps(tmp_path)["quotes"] == (
        "done", "moomoo prices are coming in. This account has no US prices.", None)
    (tmp_path / "watchlist.yaml").write_text("- NVDA\n")
    assert steps(tmp_path)["watchlist"][1] == "Following 1 name from watchlist.yaml."
    (tmp_path / "watchlist.yaml").write_text("")
    collectors.write_json(tmp_path / "state" / "moomoo_watchlist.json", {
        "symbols": [{"symbol": f"A{k}", "name": ""} for k in range(84)]})
    assert steps(tmp_path)["watchlist"][1] == (
        "Following the first 30 of 84 names from your moomoo watchlist.")
    a, b, c = ([{"symbol": s, "name": ""}] for s in ("AAPL", "NVDA", "HK.00700"))
    for groups, said in (
            ({"All": a}, "your moomoo watchlist."),
            ({"Tech": a, "Empty": [], "Chips": b}, "your moomoo lists Tech, Chips."),
            ({"T": a, "Trades": b, "HK": c, "New": None},
             "your moomoo lists T, HK and 1 more. 1 not read yet."),
            ({"Trades": a, "Empty": []}, "1 of your moomoo lists.")):
        held = [r for g in groups.values() for r in g or []]
        collectors.write_json(tmp_path / "state" / "moomoo_watchlist.json", {
            "symbols": held, "groups": [{"name": n, "symbols": g} for n, g in groups.items()]})
        assert steps(tmp_path)["watchlist"][1] == (
            f"Following {len(held)} name{'s' * (len(held) != 1)} from {said}")
    collectors.write_json(tmp_path / "state" / "moomoo_quota.json", {
        "ts": ago(minutes=16), "opend": "up"})  # too old to go by
    assert steps(tmp_path)["opend"][0] == "working"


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


def test_a_gate_row_names_every_gate_the_rule_check_failed(tmp_path):
    data = regular(tmp_path)
    check(data, "P-14", "TSLA", sizing="set 1R in Settings",
          earnings="reports Thu 03 Dec · 2 trading days")
    row = next(n for n in render.today(data, NOW)["needs_you"] if n["id"] == "gate:P-14")
    assert row["text"] == "TSLA · P-14 · sizing gate · set 1R in Settings · +1 more"
    assert row["failed"] == ["sizing gate · set 1R in Settings",
                             "earnings gate · reports Thu 03 Dec · 2 trading days"]


# --- "next": what to do now, best first ------------------------------------------------------

def nexts(data: Path, now=NOW) -> list[tuple]:
    return [(n["id"], n["text"]) for n in render.today(data, now)["next"]]


def ids(data: Path, now=NOW) -> list[str]:
    return [i for i, _ in nexts(data, now)]


def settled(data: Path, at=NOW) -> Path:
    """Nothing to do: moomoo works, a watchlist, one plan with weeks to go, its checks passed."""
    feeds(data, at, coinbase=(3, 600, "ok"), moomoo=(12, 600, "ok"))
    connected(data)
    collectors.write_json(data / "state" / "moomoo_quota.json", {
        "ts": ago(at, minutes=1), "opend": "up"})
    plans(data, "{id: P-1, symbol: MSFT, entry: 500, stop: 480, expiry_day: 2027-06-30}")
    return data


def answered(data: Path, day: str, at: datetime) -> None:
    with contextlib.closing(Journal(data, now=lambda: at)) as j:
        entries.eod(j, {"day": day, "what": "Watched.", "why": "No setup.", "feel": "calm"})


def test_next_puts_everything_in_order_and_the_next_one_moves_up(tmp_path):
    data = settled(tmp_path)
    collectors.write_json(data / "state" / "moomoo_quota.json", {
        "ts": ago(EOD, minutes=1), "opend": "down"})
    feeds(data, EOD, coinbase=(3, 600, "ok"), moomoo=(700, 600, "blind"))
    (data / "state" / "moomoo_watchlist.json").unlink()
    collectors.write_json(data / LAST, {"ts": ago(EOD, seconds=9), "refused": [], "rows": {
        s: {"price": price, "prev_close": price, "name": "", "seen": ago(EOD, seconds=9),
            "ts": ago(EOD, seconds=9)} for s, price in (("NVDA", 150.0), ("TSLA", 251.0))}})
    plans(data,
          "{id: P-2, symbol: NVDA, entry: [140, 141], stop: 137, expiry_day: 2026-12-02}",
          "{id: P-3, symbol: TSLA, entry: [250, 252], stop: 258, expiry_day: 2026-12-11}",
          "{id: P-4, symbol: AMD, entry: 120, stop: 110, expiry_day: 2026-12-03}",
          "{id: P-5, symbol: INTC, entry: 40, stop: 38, expiry_day: 2026-12-01}")
    check(data, "P-2", "NVDA", earnings=render.UNKNOWN, discipline="daily stop reached")
    check(data, "P-3", "TSLA", discipline="max trades per session reached")
    check(data, "P-4", "AMD", earnings=render.UNKNOWN)
    db = open_outbox(data)
    alert(db, "P1", "plan", "NVDA", "near your entry", "your plan P-2", "Finnhub", 2)
    alert(db, "P0", "plan", "AAPL", "stop breached at 189.4", "your plan P-9", "Finnhub", 5)
    want = [
        ("alert:2", "AAPL: stop breached at 189.4."),
        ("alert:1", "NVDA: near your entry."),
        ("feed", "moomoo stopped: open OpenD and sign in."),
        ("eod:2026-12-01", "The end-of-day questions for Tue 1 Dec are waiting."),
        ("gate:P-3", "TSLA is blocked: max entries per session reached."),  # inside its zone
        ("gate:P-2", "NVDA is blocked: daily stop reached."),  # not the unknown date
        ("plan:P-5", "Your INTC plan ends today."),
        ("plan:P-4", "Your AMD plan ends on Thu 3 Dec."),  # P-2, blocked, isn't said twice
        ("gate:P-4", "AMD can't be checked: earnings date unknown."),
        ("setup", "Your watchlist is empty. Add stocks to it in moomoo."),
    ]
    now = EOD
    assert nexts(data, now) == want

    def gone(n: int) -> None:
        assert nexts(data, now) == want[n:]

    with db:
        db.execute("UPDATE outbox SET status = 'acked' WHERE id = 2")
    gone(1)
    with db:
        db.execute("UPDATE outbox SET status = 'acked' WHERE id = 1")
    db.close()
    gone(2)
    feeds(data, EOD, coinbase=(3, 600, "ok"), moomoo=(12, 600, "ok"))
    collectors.write_json(data / "state" / "moomoo_quota.json", {
        "ts": ago(EOD, minutes=1), "opend": "up"})
    collectors.write_json(data / "state" / "moomoo_watchlist.json", {"symbols": []})
    gone(3)
    answered(data, "2026-12-01", EOD)
    gone(4)
    check(data, "P-3", "TSLA")
    gone(5)
    check(data, "P-2", "NVDA")
    want.insert(7, ("plan:P-2", "Your NVDA plan ends on Wed 2 Dec."))  # its own turn now
    gone(6)
    collectors.write_json(data / "state" / "moomoo_watchlist.json", {
        "symbols": [{"symbol": "MSFT", "name": ""}]})
    check(data, "P-4", "AMD")
    assert nexts(data, now) == want[6:9]
    plans(data, "{id: P-1, symbol: MSFT, entry: 500, stop: 480, expiry_day: 2027-06-30}")
    assert nexts(data, now) == [("calm", "Nothing needs you. This is a normal day.")]  # removed


@pytest.mark.parametrize("closed,opens", [
    (datetime(2026, 12, 1, 21, 20, tzinfo=UTC), datetime(2026, 12, 2, 14, 30, tzinfo=UTC)),
    (datetime(2026, 12, 4, 21, 20, tzinfo=UTC), datetime(2026, 12, 7, 14, 30, tzinfo=UTC)),
    # Christmas Eve is a half day, Christmas a Friday: the next open is Monday's.
    (datetime(2026, 12, 24, 18, 20, tzinfo=UTC), datetime(2026, 12, 28, 14, 30, tzinfo=UTC)),
], ids=["a normal day", "a Friday", "before a holiday"])
def test_the_days_questions_lead_only_until_the_next_open(tmp_path, closed, opens):
    data = settled(tmp_path)
    plans(data, "{id: P-1, symbol: MSFT, entry: 500, stop: 480, expiry_day: 2027-06-30}",
          "{id: P-2, symbol: NVDA, entry: 140, stop: 137, expiry_day: 2027-06-30}")
    check(data, "P-2", "NVDA", discipline="max trades per session reached")
    day = f"eod:{closed.date()}"
    for at, first in ((closed, day), (opens - timedelta(minutes=1), day), (opens, "gate:P-2")):
        feeds(data, at, moomoo=(12, 600, "ok"))
        collectors.write_json(data / "state" / "moomoo_quota.json", {
            "ts": ago(at, minutes=1), "opend": "up"})
        got = ids(data, at)
        assert (got[0], sorted(got)) == (first, [day, "gate:P-2"])


def test_a_plan_is_named_in_its_last_two_trading_days(tmp_path):
    data = settled(tmp_path)
    friday = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
    feeds(data, friday, moomoo=(12, 600, "ok"))
    collectors.write_json(data / "state" / "moomoo_quota.json", {
        "ts": ago(friday, minutes=1), "opend": "up"})
    answered(data, "2026-12-03", friday)
    for ends, said in (("2026-12-04", "Your AMD plan ends today."),
                       ("2026-12-07", "Your AMD plan ends on Mon 7 Dec."),
                       ("2026-12-08", "Your AMD plan ends on Tue 8 Dec."),
                       ("2026-12-09", None)):  # three trading days
        plans(data, f"{{id: P-0201, symbol: AMD, entry: 120, stop: 110, expiry_day: {ends}}}")
        assert nexts(data, friday) == [
            ("plan:P-0201", said) if said else ("calm", "Nothing needs you. This is a normal day.")]
    # 20:30 on the 7th in New York is the 8th in UTC: still its last day but one.
    late = datetime(2026, 12, 8, 1, 30, tzinfo=UTC)
    plans(data, "{id: P-0201, symbol: AMD, entry: 120, stop: 110, expiry_day: 2026-12-08}")
    assert ("plan:P-0201", "Your AMD plan ends on Tue 8 Dec.") in nexts(data, late)


def test_a_stopped_feed_is_next_only_with_something_to_do(tmp_path):
    data = settled(tmp_path)
    answered(data, "2026-11-30", NOW)
    assert ids(data) == ["calm"]
    feeds(data, coinbase=(3, 600, "ok"), moomoo=(12, 600, "ok"), finnhub=(310, 300, "blind"))
    assert nexts(data) == [("feed", "Finnhub stopped: check your internet connection.")]
    doc = json.loads((data / "state" / "feeds.json").read_bytes())
    doc["feeds"]["finnhub"]["fix"] = None
    (data / "state" / "feeds.json").write_text(json.dumps(doc))
    model = render.today(data, NOW)
    assert model["next"] == [] and model["banner"].startswith("Blind · Finnhub")  # it says it


def test_unfinished_setup_is_next_in_the_cards_words(tmp_path):
    data = settled(tmp_path)
    answered(data, "2026-11-30", NOW)
    connected(data, "logged_out")
    assert nexts(data)[0] == ("setup", "OpenD is open but signed out. Sign in to OpenD.")
    # Another feed's stop says nothing about OpenD, so both are named.
    feeds(data, moomoo=(12, 600, "ok"), finnhub=(310, 300, "blind"))
    assert ids(data)[:2] == ["feed", "setup"]
    feeds(data, coinbase=(3, 600, "ok"))
    assert nexts(data)[0] == ("connect", "Powerhouse isn't allowed to read moomoo quotes yet."
                              " Allow moomoo quotes.")


def test_no_plan_ever_written_and_nothing_is_calm_while_paused(tmp_path):
    data = firstday(tmp_path)
    assert nexts(data) == [("write", "You have no plan yet. Its levels are yours to write.")]
    (data / "MODE").write_text("PAUSE_ALERTS")
    assert ids(data) == ["write"]
    settled(data)
    answered(data, "2026-11-30", NOW)
    assert ids(data) == []
    (data / "MODE").write_text("RUN")
    assert ids(data) == ["calm"]
    # A plan taken out of plans.yaml is neither named nor "no plan yet".
    plans(data, "{id: P-2, symbol: AMD, entry: 120, stop: 110, expiry_day: 2026-12-01}")
    assert ids(data) == ["plan:P-2"]
    plans(data, "{id: P-1, symbol: MSFT, entry: 500, stop: 480, expiry_day: 2027-06-30}")
    assert ids(data) == ["calm"]


def test_next_withholds_a_banned_word_as_the_rows_do(tmp_path):
    data = settled(tmp_path)
    plans(data, "{id: P-2, symbol: NVDA, entry: 140, stop: 137, expiry_day: 2026-12-11}",
          "{id: P-3, symbol: SELL, entry: 10, stop: 9, expiry_day: 2026-12-02}")
    check(data, "P-2", "NVDA", discipline="do not buy the open")
    got = dict(nexts(data))
    assert got["gate:P-2"] == "NVDA is blocked: (withheld)."
    assert got["plan:P-3"] == "(withheld)"
    assert not [t for t in got.values() if BANNED.search(t)]


def test_the_tray_says_what_is_next(tmp_path):
    def tray(data=tmp_path):
        got = render.today(data, NOW)["tray"]
        return got["state"], got["tooltip"]

    feeds(tmp_path, coinbase=(3, 600, "ok"))
    assert tray() == ("calm", "Nothing needs you")  # connecting moomoo is your choice
    settled(tmp_path)
    answered(tmp_path, "2026-11-30", NOW)
    assert tray() == ("calm", "Nothing needs you. This is a normal day.")
    plans(tmp_path, "{id: P-2, symbol: AMD, entry: 120, stop: 110, expiry_day: 2026-12-01}")
    assert tray() == ("calm", "Your AMD plan ends today.")
    check(tmp_path, "P-2", "AMD", discipline="max trades per session reached")
    db = open_outbox(tmp_path)
    alert(db, "P1", "plan", "NVDA", "near your entry", "your plan P-12", "Finnhub", 2)
    db.close()
    assert tray() == ("attention", "2 need you: NVDA: near your entry.")
    (tmp_path / "MODE").write_text("PAUSE_ALERTS")
    assert tray() == ("paused", "Paused: alerts · watchers running")


def test_the_tray_counts_and_names_the_same_things(tmp_path):
    feeds(tmp_path, coinbase=(3, 600, "ok"))
    plans(tmp_path, "{id: P-2, symbol: AMD, entry: 120, stop: 110, expiry_day: 2026-12-11}")
    check(tmp_path, "P-2", "AMD", discipline="max trades per session reached")
    model = render.today(tmp_path, NOW)
    assert model["next"][0]["id"] == "connect"  # your choice, so not one that needs you
    assert model["tray"]["tooltip"] == (
        "1 needs you: AMD is blocked: max entries per session reached.")
