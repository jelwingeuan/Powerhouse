"""The outside judge for the desk's exit, size and risk maths, run locally only.

Upstream's trader-exit, trader-budget and trader-risk are imported from a local checkout
(PH_UPSTREAM_DIR) and compared with exits.py and gates.py: the reel, an ATR stop on their
TSLA fixture (Yahoo-derived, so never committed), a seeded random grid, and risk scenarios.
Their trader-entry and trader-timemachine are compared with triggers.py and timemachine.py.
Skipped everywhere else, CI included.
"""

import gzip
import importlib.util
import json
import os
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from powerhouse import exits, gates
from powerhouse.clock import NEW_YORK
from powerhouse.intraday import split_sessions
from powerhouse.journal import Journal

UPSTREAM = os.environ.get("PH_UPSTREAM_DIR")
pytestmark = pytest.mark.skipif(not UPSTREAM,
                                reason="set PH_UPSTREAM_DIR to a local day-trader-skill checkout")


def load(folder: str, name: str):
    spec = importlib.util.spec_from_file_location(f"upstream_{name}",
                                                  Path(UPSTREAM) / folder / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def up():
    return {"exit": load("trader-exit", "exit"), "size": load("trader-budget", "size"),
            "check": load("trader-risk", "check")}


def theirs(up, entry, stop, target, oh=None, ol=None, atr=None, n=None) -> dict:
    sr, sp = up["exit"].parse_stop(stop)
    tr, tp = up["exit"].parse_target(target)
    return up["exit"].compute(entry, sr, sp, tr, tp, oh, ol, atr, n)


def sized(up, p: dict, cfg: dict) -> dict:
    plan = {"symbol": "X", "entry": float(p["entry"]), "stop": float(p["stop"]),
            "target": float(p["target"])}
    return up["size"].size_trade(plan, {"min_reward_risk": 0, "min_order_usd": 0, **cfg})


def test_the_reel_matches_upstream(up):
    t = theirs(up, 364.18, "or-mid", "1R", 362.18, 354.47)
    o = exits.levels(364.18, "LONG", "or-mid", "1R", 362.18, 354.47)
    assert [o[k] for k in ("stop", "target", "risk", "reward_risk")] == [
        t[k] for k in ("stop", "target", "risk", "reward_risk")] == [
        Decimal("358.32"), Decimal("370.04"), Decimal("5.86"), Decimal("1.00")]
    s = sized(up, t, {"budget": 10000, "max_loss_per_trade_usd": 50})
    u = exits.units(o["entry"], o["stop"], {"budget": 10000, "max_loss_usd": 50,
                                            "max_position_pct": 75, "max_order_usd": 4000,
                                            "cash_buffer_pct": 10})
    assert (s["qty"], s["max_loss"], s["bound_by"]) == (u["units"], float(u["loss_at_stop"]),
                                                        u["limit"]) == (8, 46.88, "max loss")


def test_atr_stop_on_their_tsla_day_at_the_10_10_entry(up):
    path = Path(UPSTREAM) / "tests/fixtures/trader-timemachine/TSLA-60d5m.json.gz"
    r = json.loads(gzip.open(path).read())["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    bars = []
    for i, ts in enumerate(r["timestamp"]):
        if q["close"][i] is None:
            continue
        start = datetime.fromtimestamp(ts, UTC)
        bars.append({"start": start.isoformat(), "asof": (start + timedelta(minutes=5)).isoformat(),
                     "o": q["open"][i], "h": q["high"][i], "l": q["low"][i], "c": q["close"][i]})
    day = {s["day"]: s for s in split_sessions(bars)}["2026-10-19"]
    at = datetime(2026, 10, 19, 10, 15, tzinfo=NEW_YORK)  # the 10:10 bar closes at 10:15
    known = [b for b in day["bars"] if datetime.fromisoformat(b["asof"]) <= at]
    ours, n = exits.atr(known)
    assert (ours, n) == up["exit"].atr_of(known)
    assert n == 9
    o = exits.levels(364.18, "LONG", "atr:1.5", "2R", atr=ours, atr_bars=n)
    t = theirs(up, 364.18, "atr:1.5", "2R", atr=ours, n=n)
    assert o["stop"] == t["stop"] == Decimal("359.35")
    assert (o["target"], o["risk"]) == (t["target"], t["risk"])


def _case(rng: random.Random) -> tuple:
    entry = round(rng.uniform(5, 1500), rng.choice([2, 2, 4]))
    ol = entry * rng.uniform(0.9, 1.0)
    oh = ol + rng.uniform(0.01, entry * 0.05)
    atr = n = None
    kind = rng.choice(["or-mid", "or-low", "price", "pct", "atr"])
    if kind == "price":
        stop = f"price:{entry * rng.uniform(0.9, 1.001):.3f}"
    elif kind == "pct":
        stop = f"pct:{rng.uniform(0.01, 5):.2f}"
    elif kind == "atr":
        stop = f"atr:{rng.uniform(0.5, 3):.1f}"
        atr, n = rng.uniform(0.001, entry * 0.02), rng.randint(1, 14)
    else:
        stop = kind
    if rng.random() < 0.8:
        target = f"{rng.choice([1, 1.5, 2, 2.5, 3, round(rng.uniform(0.1, 4), 2)])}R"
    else:
        target = f"price:{entry * rng.uniform(0.99, 1.1):.2f}"
    cfg = {"budget": rng.randint(500, 50000), "max_loss_usd": round(rng.uniform(5, 500), 2),
           "max_position_pct": rng.choice([0, rng.randint(10, 100)]),
           "max_order_usd": rng.choice([0, rng.randint(200, 20000)]),
           "cash_buffer_pct": rng.randint(0, 50)}
    return entry, stop, target, oh, ol, atr, n, cfg


def test_a_seeded_grid_of_long_cases_matches_upstream_to_the_cent(up):
    rng = random.Random(2026)
    compared = refused = 0
    for i in range(3000):
        entry, stop, target, oh, ol, atr, n, cfg = _case(rng)
        try:
            t = theirs(up, entry, stop, target, oh, ol, atr, n)
        except up["exit"].PlanError:
            with pytest.raises(ValueError):
                exits.levels(entry, "LONG", stop, target, oh, ol, atr, n)
            refused += 1
            continue
        o = exits.levels(entry, "LONG", stop, target, oh, ol, atr, n)
        assert [o[k] for k in ("stop", "target", "risk", "reward_risk")] == [
            t[k] for k in ("stop", "target", "risk", "reward_risk")], (i, entry, stop, target)
        s = sized(up, t, {**cfg, "max_loss_per_trade_usd": cfg["max_loss_usd"]})
        u = exits.units(o["entry"], o["stop"], cfg)
        assert (s["qty"], s["max_loss"]) == (u["units"], float(u["loss_at_stop"])), (i, cfg)
        compared += 1
    assert compared >= 2000 and refused  # most are plans, some are refused on both sides


# Risk checks: upstream's check.py on an order of our units against our desk gates --------

RULE = {"loss": "max loss", "daily loss": "daily loss", "trades": "entries a day",
        "reward:risk": "reward:risk", "pdt": "pdt", "cash": "cash"}
DESK = {"budget": 10000, "max_loss_usd": 50, "max_daily_loss_usd": 150, "max_trades_per_day": 3,
        "min_reward_risk": 1, "max_position_pct": 75, "max_order_usd": 4000, "cash_buffer_pct": 10}
REEL = {"id": "T-1", "symbol": "TSLA", "side": "LONG", "entry_lo": 364.18, "entry_hi": 364.18,
        "stop": 358.32, "target": 370.04}
AT = datetime(2026, 12, 1, 15, 15, tzinfo=UTC)  # Tuesday 10:15 New York


def _scenarios():
    today = [("P-9", "entry", 10, 100.0, "2026-12-01T09:50:00-05:00")]  # 120 at the stop
    three = [(f"P-{8 - i}", "entry", 1, 100.0, f"2026-12-01T09:5{i}:00-05:00") for i in range(3)]
    trips = [("P-8", kind, 1, 100.0, f"2026-11-{d}T1{h}:00:00-05:00")
             for d in (24, 25, 30) for kind, h in (("entry", 0), ("exit", 1))]
    return [("green", {}, AT, []),
            ("reward:risk", {"min_reward_risk": 1.5}, AT, []),
            ("max loss", {"max_loss_usd": 5}, AT, []),
            ("cash", {"budget": 300}, AT, []),
            ("daily loss", {}, AT, today),
            ("trades", {}, AT, three),
            ("pdt", {"pdt_guard": True}, AT, trips)]


@pytest.mark.parametrize("name, rules, at, fills", _scenarios(), ids=[s[0] for s in _scenarios()])
def test_risk_scenarios_block_on_the_same_rules_as_upstream(up, tmp_path, name, rules, at, fills):
    from powerhouse import entries
    rules = {**DESK, **rules}
    (tmp_path / "plans.yaml").write_text("- {id: P-9, symbol: EXMP, entry: 100, stop: 88}\n"
                                         "- {id: P-8, symbol: EXMQ, entry: 100, stop: 99}\n"
                                         "- {id: P-7, symbol: EXMQ, entry: 100, stop: 99}\n"
                                         "- {id: P-6, symbol: EXMQ, entry: 100, stop: 99}\n")
    journal = Journal(tmp_path, now=lambda: at + timedelta(days=30))
    journal.sync_plans()
    state = {"orders": []}
    for pid, kind, qty, price, ts in fills:
        entries.took_it(journal, pid, {"kind": kind, "side": "LONG", "qty": qty, "price": price,
                                       "ts": ts})
        stop = 88.0 if pid == "P-9" else 99.0
        state["orders"].append({"status": "filled" if ts[:10] != "2026-12-01" else "placed",
                                "date": ts[:10], "symbol": "EXMP" if pid == "P-9" else "EXMQ",
                                "side": "buy" if kind == "entry" else "sell", "kind": kind,
                                "max_loss": qty * (price - stop)})
    ours = {g["gate"] for g in gates._desk(REEL, rules, journal, at, False) if not g["ok"]}
    journal.close()
    qty = max(int(exits.units(364.18, 358.32, rules)["units"]), 1)
    order = {"symbol": "TSLA", "side": "buy", "qty": str(qty), "type": "market",
             "time_in_force": "day", "order_class": "bracket",
             "take_profit_limit_price": "370.04", "stop_loss_stop_price": "358.32",
             "plan": {"entry": 364.18, "stop": 358.32, "target": 370.04}}
    cfg = {**rules, "max_loss_per_trade_usd": rules["max_loss_usd"], "max_orders_per_day": 0,
           "min_order_usd": 0}
    res = up["check"].check([order], cfg, state=state,
                            now=at.astimezone(UTC).replace(tzinfo=None))["results"][0]
    blocked = {RULE[k] for r in res["reasons"] for k in RULE if r.startswith(k + ":")}
    assert ours & set(RULE.values()) == blocked, (name, res["reasons"])
    assert (not blocked) == (name == "green")


# Triggers: upstream's trader-entry on their TSLA day against triggers.evaluate ------------

def _tsla_day():
    path = Path(UPSTREAM) / "tests/fixtures/trader-timemachine/TSLA-60d5m.json.gz"
    text = gzip.open(path).read().decode("utf-8")
    r = json.loads(text)["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    bars = []
    for i, ts in enumerate(r["timestamp"]):
        if q["close"][i] is None:
            continue
        start = datetime.fromtimestamp(ts, UTC)
        bars.append({"start": start.isoformat(), "asof": (start + timedelta(minutes=5)).isoformat(),
                     "o": q["open"][i], "h": q["high"][i], "l": q["low"][i], "c": q["close"][i],
                     "v": float(q["volume"][i] or 0), "ref": f"bar:{ts}"})
    day = {s["day"]: s for s in split_sessions(bars)}["2026-10-19"]
    return text, day


def _ours(day, now, rules=None, **trigger):
    from powerhouse import triggers
    from powerhouse.clock import regular_hours
    t = {"setup": "orb", "interval": "5m", "or_minutes": 15} | trigger
    known = [b for b in day["bars"] if datetime.fromisoformat(b["asof"]) <= now]
    return triggers.evaluate(known, now, t, "LONG", datetime(2026, 10, 19, tzinfo=NEW_YORK),
                             regular_hours(now.astimezone(NEW_YORK).date()), rules)


@pytest.mark.parametrize("when, kw, cfg, want", [
    ("10:15", {}, None, ("fired", "10:15", 364.18)),
    ("10:14", {}, None, ("waiting", None, None)),
    ("10:49", {"min_volume_x": 1}, None, ("fired", "10:35", 365.75)),
    ("10:16", {"min_volume_x": 1}, None, ("waiting", None, None)),
    ("10:30", {"setup": "level", "level": 365.5}, None, ("fired", "10:25", None)),
    ("10:30", {"setup": "level", "level": 350}, None, ("fired", "09:45", None)),
    ("10:49", {"or_minutes": 30}, None, ("fired", "10:15", None)),
    ("10:15", {}, {"no_entries_before": "09:45", "no_entries_after": "10:10"},
     ("expired", None, None)),
    ("10:30", {}, {"no_entries_before": "10:20", "no_entries_after": "15:30"},
     ("fired", "10:20", None)),
])
def test_tsla_triggers_match_upstream_entry(up, when, kw, cfg, want):
    entry = load("trader-entry", "entry")
    text, day = _tsla_day()
    now = datetime.fromisoformat(f"2026-10-19T{when}").replace(tzinfo=NEW_YORK)
    ours = _ours(day, now, cfg, **kw)
    theirs = entry.evaluate(entry.parse_chart(text, "TSLA"),
                            now.astimezone(UTC).replace(tzinfo=None), cfg=cfg, **kw)
    status = {"triggered": "fired"}.get(theirs["status"], theirs["status"])
    assert ours["status"] == status == want[0], (ours["why"], theirs["reason"])
    if status == "fired":
        assert ours["at_ny"][11:16] == theirs["trigger"]["close_time"] == want[1]
        assert ours["price"] == theirs["trigger"]["price"]
        assert want[2] is None or ours["price"] == want[2]


# The Time Machine: upstream's trader-timemachine on their TSLA reel against timemachine.py --

REEL_DAY = "2026-10-19"


@pytest.fixture(scope="module")
def reel_run():
    """Upstream's own parse and full sessions of their fixture, then both simulations."""
    from powerhouse import timemachine
    tm = load("trader-timemachine", "timemachine")
    text = gzip.open(Path(UPSTREAM) / "tests/fixtures/trader-timemachine/TSLA-60d5m.json.gz",
                     "rt", encoding="utf-8").read()
    _, bars, _ = tm.parse_bars(tm.chart_result(text, "TSLA"), tm.parse_now("2026-10-19 10:50"))
    days = tm.split_sessions(bars)
    full, _ = tm.full_sessions(days, REEL_DAY)
    theirs = tm.simulate(tm.build_pool(full), 364.18, 358.32, 370.04, 8, 77)
    ours = timemachine.simulate(timemachine.build_pool(full), 364.18, 358.32, 370.04, 8, 77)
    return tm, text, days, full, theirs, ours


def test_time_machine_matches_upstream_on_their_tsla_reel(reel_run):
    from powerhouse import timemachine
    tm, _, days, full, theirs, ours = reel_run
    assert {k: ours[k] for k in theirs} == theirs
    assert (ours["p_target"], ours["p_stop"], ours["p_neither"]) == (0.2938, 0.2548, 0.4514)
    assert timemachine.verdict(ours) == tm.verdict(theirs)
    assert timemachine.verdict_notes(ours) == tm.verdict_notes(theirs)
    plan = tm.normalize_plan({"symbol": "TSLA", "side": "buy", "date": REEL_DAY, "setup": "orb",
                              "entry": 364.18, "entry_time": "10:15 AM", "stop": 358.32,
                              "target": 370.04, "opening_range": {"minutes": 15}})
    rule = tm.resolve_rule(plan, days[REEL_DAY])
    mine, why = timemachine.history_rule({"setup": "orb", "or_minutes": 15, "interval": "5m"},
                                         days[REEL_DAY], 364.18, 358.32, 370.04, True)
    assert mine == rule and not why
    h = timemachine.history_replay(full, mine, 77)
    assert h == tm.history_replay(full, rule, 77)
    assert (h["sessions"], h["triggered"], h["target"], h["stop"], h["close"], h["avg_R"]) == (
        59, 33, 13, 15, 5, -0.062)


def test_time_machine_reads_their_bars_back_from_a_tape_to_the_same_pool(reel_run, tmp_path):
    """The fixture's bars written as prints into a scratch tape, read back through intraday:
    the same pool, the same replays and the same history."""
    from powerhouse import intraday, timemachine, triggers
    from powerhouse.tape import Tape
    tm, text, _, full, theirs, _ = reel_run
    r = json.loads(text)["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    tape = Tape(tmp_path)
    for i, ts in enumerate(r["timestamp"]):
        if ts % 300 or None in (q[k][i] for k in ("open", "high", "low", "close")):
            continue
        start = datetime.fromtimestamp(ts, UTC)
        for s, k in ((0, "open"), (60, "high"), (120, "low"), (299, "close")):
            at = start + timedelta(seconds=s)
            tape.append("finnhub", "trade", "TSLA", at.isoformat(), {"p": q[k][i], "s": "TSLA"},
                        (at + timedelta(milliseconds=500)).isoformat())
    tape.close()
    at = datetime(2026, 10, 19, 10, 15, tzinfo=NEW_YORK).astimezone(UTC)
    bars = intraday.bars_until(tmp_path, "TSLA", "5m", at)
    mine = [(s["day"], s["bars"]) for s in intraday.split_sessions(bars)
            if s["full"] and s["day"] < REEL_DAY]
    assert timemachine.build_pool(mine) == tm.build_pool(full)
    plan = {"symbol": "TSLA", "side": "LONG", "stop": 358.32, "target": 370.04, "flat_by": None,
            "trigger": triggers.parse({"setup": "orb", "or_minutes": 15, "interval": "5m"}, False)}
    doc, _ = timemachine.replay(tmp_path, plan, datetime(2026, 10, 19, 14, 50, tzinfo=UTC),
                                364.18, at)
    assert {k: doc["mc"][k] for k in theirs if k != "sample_paths"} == {
        k: v for k, v in theirs.items() if k != "sample_paths"}
    rule = {"setup": "orb", "or_minutes": 15, "stop_rule": "or_mid", "target_r": 1.0}
    assert doc["history"] == tm.history_replay(full, rule, 77)
    assert (doc["sessions"]["n"], doc["sessions"]["from"], doc["sessions"]["to"]) == (
        59, "2026-07-27", "2026-10-16")
