"""Rule checks against fixture skills and a tape on disk: no owner's skills, no network."""

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from powerhouse import collectors, gates, skills
from powerhouse.clock import add_trading_days
from powerhouse.collectors import moomoo_lists
from powerhouse.journal import Journal
from powerhouse.tape import Tape

FIXTURES = Path(__file__).parent / "fixtures" / "skills"
NOW = datetime(2026, 12, 1, 14, 0, tzinfo=UTC)  # Tuesday 09:00 in New York
TODAY = NOW.date()
RULES = {"account_size": 100000, "risk_pct": 1}


@pytest.fixture
def ctx(tmp_path):
    shutil.copytree(FIXTURES, tmp_path / "skills")
    (tmp_path / "plans.yaml").write_text(
        "- {id: P-1, symbol: EXMP, entry: [148, 150], stop: 140}\n"
        "- {id: P-2, symbol: EXMS, entry: [100, 102], stop: 110}\n"
        "- {id: P-3, symbol: BTC-USD, entry: 61000, stop: 57000}\n"
    )
    journal = Journal(tmp_path, now=lambda: NOW)
    journal.sync_plans()
    yield {"data_dir": tmp_path, "journal": journal, "rules": dict(RULES),
           "skills_dir": tmp_path / "skills", "now": NOW}
    journal.close()


def earnings(data_dir: Path, symbol: str, day) -> None:
    tape = Tape(data_dir)
    payload = {"date": day.isoformat(), "hour": "amc", "symbol": symbol}
    tape.append("finnhub", "earnings", symbol, None, payload, NOW.isoformat())
    tape.close()


def window(data_dir: Path, symbols: list[str]) -> None:
    tape = Tape(data_dir)
    payload = {"from": TODAY.isoformat(), "to": (TODAY + timedelta(days=30)).isoformat(),
               "symbols": symbols}
    tape.append("finnhub", "earnings_window", None, None, payload, NOW.isoformat())
    tape.close()


def by_gate(rows: list[dict]) -> dict:
    return {r["gate"]: (r["ok"], r["reason"]) for r in rows}


def test_a_blocking_discipline_gate_is_red_with_its_reason_and_journalled(ctx):
    journal = ctx["journal"]
    posture = journal.record_call("posture", "SPY", "cash priority", "5 of 5 inputs", [], [])
    rows = by_gate(gates.check_plan(journal.plan("P-1"), ctx))
    assert rows == {
        "discipline": (False, "market_regime recommendation is CASH_PRIORITY"),
        "drawdown": (True, "no drawdown limit hit · no closed positions on record"),
        "earnings": (False, "earnings date unknown"),
        "sizing": (True, "100 sh · worst case 1,000.00 · 1.00R"),  # (150 - 140) per share
    }
    call = journal.db.execute("SELECT * FROM calls WHERE kind = 'rule_check'").fetchone()
    assert (call["subject"], call["verdict"], call["prob_pct"]) == ("EXMP", "rules 1/3", None)
    assert json.loads(call["reasoning"])["plan"] == "P-1"
    sources = {r[0]: json.loads(r[1]) for r in journal.db.execute(
        "SELECT source, payload_json FROM inputs WHERE snapshot_id = ?", (call["snapshot_id"],))}
    assert sources.keys() == {"plan", "rules.yaml", "quote", "posture", "position-sizer",
                              "drawdown-circuit-breaker", "pre-trade-discipline-gate"}
    assert sources["quote"] == {"symbol": "EXMP", "price": None, "note": "no price source"}
    assert sources["posture"] == {"call_id": posture, "verdict": "cash priority"}
    # rules.yaml's defaults: daily loss -3R at 1% a trade, cool-down 60 min
    assert sources["drawdown-circuit-breaker"]["config"] == {
        "max_daily_loss_pct": 3.0, "cooldown_hours": 1.0}
    assert (ctx["data_dir"] / "runs" / call["snapshot_id"] / "position-sizer").is_dir()
    assert journal.db.execute("SELECT count(*) FROM outcomes").fetchone()[0] == 3


def test_a_missing_or_hung_skill_is_a_red_gate_not_a_crash(ctx, monkeypatch):
    shutil.rmtree(ctx["skills_dir"] / "pre-trade-discipline-gate")
    hung = ctx["skills_dir"] / "drawdown-circuit-breaker" / "scripts" / "check_circuit_breaker.py"
    hung.write_text("import time\ntime.sleep(30)")
    monkeypatch.setattr(skills, "TIMEOUT_S", 1)
    rows = by_gate(gates.check_plan(ctx["journal"].plan("P-1"), ctx))
    assert rows["discipline"] == (False, "skill not installed")
    assert rows["drawdown"] == (False, "no answer in 1 s")


@pytest.mark.parametrize("days, covered, ok, reason", [
    (3, True, False, "reports Fri 04 Dec · 3 trading days"),
    (8, True, True, "reports Fri 11 Dec · over 5 trading days"),
    (None, True, True, "no report before Thu 31 Dec"),  # the last poll covered it
    (None, False, False, "earnings date unknown"),
])
def test_earnings_inside_5_trading_days_or_unknown_is_red(ctx, days, covered, ok, reason):
    if days is not None:
        earnings(ctx["data_dir"], "EXMP", add_trading_days(TODAY, days))
    window(ctx["data_dir"], ["EXMP", "OTHR"] if covered else ["OTHR"])
    earnings(ctx["data_dir"], "OTHR", add_trading_days(TODAY, 1))  # another name's date
    assert gates._earnings(ctx["data_dir"], "EXMP", TODAY, 5)[0] == {
        "gate": "earnings", "ok": ok, "reason": reason}


def calendar(data_dir: Path, whole=True, ago=0, **dates) -> None:
    """moomoo's earnings calendar as its collector stores it; HK_00700 is HK.00700."""
    day = TODAY - timedelta(days=ago)
    dates = {s.replace("_", "."): d.isoformat() for s, d in dates.items()}
    collectors.write_json(data_dir / moomoo_lists.EARNINGS, {m: {
        "ts": NOW.isoformat(), "from": day.isoformat(), "to": (day + timedelta(days=30)).isoformat(),
        "whole": whole, "dates": dates, "undated": ["SOON"]} for m in ("US", "HK")})


def test_moomoos_calendar_answers_when_finnhub_has_nothing(ctx):
    data, soon = ctx["data_dir"], add_trading_days(TODAY, 3)

    def gate(symbol="EXMP") -> tuple:
        row, record = gates._earnings(data, symbol, TODAY, 5)
        return row["ok"], row["reason"], record and record["source"]

    calendar(data, EXMP=soon, HK_00700=soon)
    assert gate() == (False, "reports Fri 04 Dec · 3 trading days", "moomoo")
    assert gate("HK.00700") == (False, "reports Fri 04 Dec · 3 trading days", "moomoo")
    assert gate("NEW") == (  # none in its window, and whose word that is
        True, "no report before Thu 31 Dec in moomoo's calendar", "moomoo")
    assert gate("SOON") == (False, "earnings date unknown", None)  # listed without its day
    window(data, ["EXMP", "NEW"])  # Finnhub saw none, moomoo has a date: the date counts
    assert gate()[1:] == ("reports Fri 04 Dec · 3 trading days", "moomoo")
    assert gate("NEW")[2] == "finnhub"
    earnings(data, "EXMP", add_trading_days(TODAY, 8))  # Finnhub's own date comes first
    assert gate() == (True, "reports Fri 11 Dec · over 5 trading days", "finnhub")


def test_an_old_or_cut_calendar_never_says_no_report(ctx):
    data = ctx["data_dir"]
    unknown = {"gate": "earnings", "ok": False, "reason": "earnings date unknown"}
    for kw in ({"ago": 3}, {"whole": False}):
        calendar(data, **kw)
        assert gates._earnings(data, "EXMP", TODAY, 5) == (unknown, None)
    calendar(data, whole=False, EXMP=add_trading_days(TODAY, 3))  # a date it has still counts
    assert by_gate(gates.check_plan(ctx["journal"].plan("P-1"), ctx))["earnings"][0] is False
    [(payload,)] = ctx["journal"].db.execute(
        "SELECT payload_json FROM inputs WHERE source = 'moomoo earnings'").fetchall()
    assert json.loads(payload)["date"] == "2026-12-04"


def test_sizing_needs_an_account_size_then_uses_the_calculator(ctx):
    journal = ctx["journal"]
    journal.now = lambda: NOW - timedelta(days=1)
    journal.record_call("posture", "SPY", "cash priority", "5 of 5 inputs", [], [])  # yesterday's
    ctx["rules"] = {}
    rows = by_gate(gates.check_plan(journal.plan("P-1"), ctx))
    assert rows["sizing"] == (False, "set account_size and risk_pct in rules.yaml")
    assert rows["drawdown"] == (False, "set account_size in rules.yaml")
    assert "market_regime artifact not provided" in rows["discipline"][1]  # not yesterday's
    ctx["rules"] = dict(RULES)
    rows = by_gate(gates.check_plan(journal.plan("P-2"), ctx))  # a short: mirrored
    assert rows["sizing"] == (True, "100 sh · worst case 1,000.00 · 1.00R")  # 110 - 100
    ctx["rules"] = {"account_size": 500, "risk_pct": 1}  # 1R is 5, a share risks 10
    rows = by_gate(gates.check_plan(journal.plan("P-1"), ctx))
    assert rows["sizing"] == (False, "1R is under one unit at this stop")
    assert "size is not confirmed within plan" in rows["discipline"][1]


def test_a_hong_kong_plan_is_sized_in_hong_kong_dollars(ctx):
    (ctx["data_dir"] / "plans.yaml").write_text(
        "- {id: P-9, symbol: HK.00700, entry: [600, 610], stop: 590}\n")
    ctx["journal"].sync_plans()
    ctx["rules"] = {"account_size": 10000, "risk_pct": 1}  # 1R is $100: HK$775 at 7.75
    rows = by_gate(gates.check_plan(ctx["journal"].plan("P-9"), ctx))
    assert rows["sizing"] == (True, "38 sh · worst case HK$760.00 · 0.98R")  # 610 - 590 a share


def test_crypto_sizes_in_fractional_units_and_scores_on_utc_days(ctx):
    ctx["rules"] = {"account_size": 50000, "risk_pct": 1}
    rows = by_gate(gates.check_plan(ctx["journal"].plan("P-3"), ctx))
    assert rows["sizing"] == (True, "0.125 sh · worst case 500.00 · 1.00R")
    assert rows["earnings"] == (True, "no earnings: crypto")
    due = [r[0] for r in ctx["journal"].db.execute("SELECT due_day FROM outcomes ORDER BY horizon")]
    assert due == ["2026-12-02", "2026-12-06", "2026-12-21"]  # weekends count


# The desk's risk checks (rules.yaml "desk:") ---------------------------------------------

DESK = {"budget": 10000, "max_loss_usd": 50, "max_daily_loss_usd": 150, "max_trades_per_day": 3,
        "min_reward_risk": 1, "max_position_pct": 75, "max_order_usd": 4000, "cash_buffer_pct": 10,
        "pdt_guard": True}
REEL = {"id": "T-1", "symbol": "TSLA", "side": "LONG", "entry_lo": 364.18, "entry_hi": 364.18,
        "stop": 358.32, "target": 370.04}
AT = datetime(2026, 12, 1, 15, 15, tzinfo=UTC)  # Tuesday 10:15 in New York


def desk(ctx, plan=None, at=AT, crypto=False, **rules) -> dict:
    return by_gate(gates._desk(plan or REEL, {**DESK, **rules}, ctx["journal"], at, crypto))


def took(ctx, plan_id, kind, side, qty, price, ts):
    from powerhouse import entries
    ctx["journal"].now = lambda: AT
    entries.took_it(ctx["journal"], plan_id, {"kind": kind, "side": side, "qty": qty,
                                              "price": price, "ts": ts})


def test_desk_reel_is_green_on_every_rule(ctx):
    assert desk(ctx) == {
        "max loss": (True, "8 units x $5.86 = $46.88 at the stop · your max loss $50.00"),
        "daily loss": (True, "at 10:15 New York: $0.00 at the stop today plus $46.88 for this"
                             " one = $46.88, within your $150.00 daily limit"),
        "entries a day": (True, "at 10:15 New York: 0 of 3 entries today"),
        "reward:risk": (True, "1.00 (target $370.04, entry $364.18, stop $358.32) · your min 1"),
        "units": (True, "8 units, bound by max loss"),
        "cash": (True, "8 units x $364.18 = $2,913.44 of $9,000.00 available"),
        "pdt": (True, "at 10:15 New York: 0 same-day round trips in the last 5 business days"),
    }


def test_desk_a_short_sizes_at_its_worst_edge(ctx):
    short = {**REEL, "side": "SHORT", "entry_lo": 350.0, "entry_hi": 352.0, "stop": 358.33,
             "target": 341.67}
    rows = desk(ctx, short)
    assert rows["max loss"] == (True, "6 units x $8.33 = $49.98 at the stop · your max loss $50.00")
    assert rows["reward:risk"][0] is True
    assert desk(ctx, {**short, "target": 351.0})["reward:risk"] == (
        False, "the target $351.00 is not below the entry $350.00")


def test_desk_rules_go_red(ctx):
    rows = desk(ctx, max_loss_usd=5)
    assert rows["max loss"] == (False, "one unit risks $5.86, more than your $5.00 max loss")
    assert rows["units"][0] is False
    assert desk(ctx, {**REEL, "target": None})["reward:risk"] == (
        False, "no target to measure it against (min 1)")
    assert desk(ctx, {**REEL, "target": 366.0})["reward:risk"][0] is False  # 0.31R
    assert desk(ctx, budget=300)["cash"] == (
        False, "one unit costs $364.18, more than the $270.00 available (budget minus the cash buffer)")


def test_desk_refuses_a_stop_on_the_wrong_side_of_the_entry(ctx):
    rows = desk(ctx, {**REEL, "entry_lo": 100.0, "entry_hi": 100.0, "stop": 105.0, "target": 110.0})
    assert rows == {"units": (False, "the stop $105.00 is at or above the entry $100.00: a long's"
                                     " stop goes under the entry")}


def test_desk_daily_loss_and_entries_count_todays_took_it(ctx):
    took(ctx, "P-1", "entry", "LONG", 10, 149.0, "2026-12-01T09:50:00-05:00")  # 90 at the stop
    took(ctx, "P-1", "entry", "LONG", 1, 149.0, "2026-11-30T10:00:00-05:00")  # yesterday's
    rows = desk(ctx)
    assert rows["daily loss"] == (True, "at 10:15 New York: $90.00 at the stop today plus $46.88"
                                        " for this one = $136.88, within your $150.00 daily limit")
    assert rows["entries a day"] == (True, "at 10:15 New York: 1 of 3 entries today")
    took(ctx, "P-2", "entry", "SHORT", 5, 101.0, "2026-12-01T09:55:00-05:00")  # 45 at the stop
    took(ctx, "P-2", "exit", "SHORT", 5, 99.0, "2026-12-01T10:05:00-05:00")
    rows = desk(ctx, max_trades_per_day=2)
    assert rows["daily loss"][0] is False
    assert rows["entries a day"] == (False, "at 10:15 New York: 2 entries today: your limit is"
                                            " 2 a day")


def test_desk_a_recheck_leaves_out_the_plans_own_entries(ctx):
    plan = {"id": "P-1", "symbol": "EXMP", "side": "LONG", "entry_lo": 149.0, "entry_hi": 149.0,
            "stop": 140.0, "target": 170.0}
    took(ctx, "P-1", "entry", "LONG", 3, 149.0, "2026-12-01T09:50:00-05:00")
    took(ctx, "P-1", "entry", "LONG", 2, 149.0, "2026-12-01T09:52:00-05:00")  # a scale-in
    rows = desk(ctx, plan=plan, max_trades_per_day=1)
    assert rows["entries a day"] == (True, "at 10:15 New York: 0 of 1 entries today")
    assert rows["daily loss"][1].startswith("at 10:15 New York: $0.00 at the stop today")
    took(ctx, "P-2", "entry", "SHORT", 1, 101.0, "2026-12-01T09:55:00-05:00")
    took(ctx, "P-2", "entry", "SHORT", 1, 101.0, "2026-12-01T09:56:00-05:00")
    assert desk(ctx, max_trades_per_day=3)["entries a day"] == (
        True, "at 10:15 New York: 2 of 3 entries today")  # one each for P-1 and P-2


def test_desk_pdt_counts_round_trips_in_5_business_days(ctx):
    for day in ("2026-11-24", "2026-11-25"):  # two round trips, then today's entry
        took(ctx, "P-1", "entry", "LONG", 1, 149.0, f"{day}T10:00:00-05:00")
        took(ctx, "P-1", "exit", "LONG", 1, 150.0, f"{day}T11:00:00-05:00")
    took(ctx, "P-1", "entry", "LONG", 1, 149.0, "2026-11-20T10:00:00-05:00")  # over 5 days back
    took(ctx, "P-1", "exit", "LONG", 1, 150.0, "2026-11-20T11:00:00-05:00")
    assert desk(ctx)["pdt"][0] is True
    took(ctx, "P-1", "entry", "LONG", 1, 149.0, "2026-12-01T10:00:00-05:00")
    assert desk(ctx)["pdt"] == (False, "at 10:15 New York: 3 same-day round trips in the last 5"
                                       " business days (Tue 01 Dec EXMP, Tue 24 Nov EXMP, Wed 25"
                                       " Nov EXMP): a 4th trips the pattern day rule")
    assert "pdt" not in desk(ctx, pdt_guard=False)


def test_desk_pdt_is_for_equities_only(ctx):
    for day in ("2026-11-24", "2026-11-25"):  # two BTC-USD round trips and one equity trip
        took(ctx, "P-3", "entry", "LONG", 1, 61000.0, f"{day}T10:00:00-05:00")
        took(ctx, "P-3", "exit", "LONG", 1, 62000.0, f"{day}T11:00:00-05:00")
    took(ctx, "P-1", "entry", "LONG", 1, 149.0, "2026-11-30T10:00:00-05:00")
    took(ctx, "P-1", "exit", "LONG", 1, 150.0, "2026-11-30T11:00:00-05:00")
    assert desk(ctx)["pdt"][1].startswith("at 10:15 New York: 1 same-day round trips")
    btc = {**REEL, "symbol": "BTC-USD", "entry_lo": 90000.0, "entry_hi": 90000.0,
           "stop": 89000.0, "target": 92000.0}
    assert "pdt" not in desk(ctx, btc, crypto=True)


def test_desk_rules_left_out_are_not_checked_and_no_block_changes_nothing(ctx):
    rows = by_gate(gates._desk(REEL, {"max_loss_usd": 50}, ctx["journal"], AT, False))
    assert list(rows) == ["max loss", "units"]
    journal = ctx["journal"]
    assert list(by_gate(gates.check_plan(journal.plan("P-1"), ctx))) == [
        "discipline", "drawdown", "earnings", "sizing"]
    ctx["rules"] = {**RULES, "desk": {"max_loss_usd": 50, "min_reward_risk": 1}}
    rows = gates.check_plan(journal.plan("P-1"), ctx)  # 150 - 140: 5 units, no target
    assert [r["gate"] for r in rows] == ["discipline", "drawdown", "earnings", "max loss",
                                         "reward:risk", "units", "sizing"]
    call = journal.db.execute("SELECT verdict, reasoning FROM calls WHERE kind = 'rule_check'"
                              " ORDER BY id DESC").fetchone()
    assert call["verdict"] == "rules 3/6"  # discipline, earnings and reward:risk are red
    assert json.loads(call["reasoning"])["gates"] == rows
