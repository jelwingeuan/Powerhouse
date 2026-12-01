"""Rule checks against fixture skills and a tape on disk: no owner's skills, no network."""

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from powerhouse import gates, skills
from powerhouse.clock import add_trading_days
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


def test_crypto_sizes_in_fractional_units_and_scores_on_utc_days(ctx):
    ctx["rules"] = {"account_size": 50000, "risk_pct": 1}
    rows = by_gate(gates.check_plan(ctx["journal"].plan("P-3"), ctx))
    assert rows["sizing"] == (True, "0.125 sh · worst case 500.00 · 1.00R")
    assert rows["earnings"] == (True, "no earnings: crypto")
    due = [r[0] for r in ctx["journal"].db.execute("SELECT due_day FROM outcomes ORDER BY horizon")]
    assert due == ["2026-12-02", "2026-12-06", "2026-12-21"]  # weekends count
