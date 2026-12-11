"""The outside judge for the desk's exit, size and risk maths, run locally only.

Upstream's trader-exit, trader-budget and trader-risk are imported from a local checkout
(PH_UPSTREAM_DIR) and compared with exits.py and gates.py: the reel, an ATR stop on their
TSLA fixture (Yahoo-derived, so never committed), a seeded random grid, and risk scenarios.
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
