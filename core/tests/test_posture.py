"""Posture against fixture skills: no owner's skills, no network."""

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from powerhouse import posture
from powerhouse.journal import Journal
from powerhouse.tape import Tape

FIXTURES = Path(__file__).parent / "fixtures" / "skills"
NOW = datetime(2026, 12, 1, 13, 30, tzinfo=UTC)  # 08:30 in New York, before the open


@pytest.fixture
def journal(tmp_path):
    shutil.copytree(FIXTURES, tmp_path / "skills")
    j = Journal(tmp_path, now=lambda: NOW)
    yield j
    j.close()


def fail(skills_dir: Path, name: str, script: str, code: int) -> None:
    (skills_dir / name / "scripts" / script).write_text(f"import sys\nsys.exit({code})")


def test_two_critical_inputs_missing_is_not_enough_data_and_not_scored(journal, tmp_path):
    # As on the $0 stack: no yfinance (exit 2) and no ^GSPC on FMP's free plan (exit 1).
    fail(tmp_path / "skills", "macro-regime-detector", "macro_regime_detector.py", 2)
    fail(tmp_path / "skills", "market-top-detector", "market_top_detector.py", 1)
    call = posture.run(tmp_path, journal, tmp_path / "skills", NOW)
    row = journal.db.execute("SELECT * FROM calls WHERE id = ?", (call,)).fetchone()
    assert (row["kind"], row["verdict"], row["prob_pct"]) == (
        "posture", "Posture: not enough data", None)
    assert row["reasoning"] == "3 of 5 inputs · macro regime: no data · market top: no data"
    assert journal.db.execute("SELECT count(*) FROM outcomes").fetchone()[0] == 0
    inputs = {r[0]: json.loads(r[1]) for r in journal.db.execute(
        "SELECT source, payload_json FROM inputs WHERE snapshot_id = ?", (row["snapshot_id"],))}
    assert inputs["macro-regime-detector"] == {"failed": "failed (exit 2)"}  # kept, not shown
    assert inputs["market-top-detector"] == {"failed": "failed (exit 1)"}
    assert inputs["quote"] == {"symbol": "SPY", "price": None, "note": "no price source"}


def test_all_inputs_map_exposure_coach_reduce_only_to_cash_priority(journal, tmp_path):
    (tmp_path / "rules.yaml").write_text("posture:\n  prob_pct: {cash priority 40: 62}\n")
    tape = Tape(tmp_path)  # Monday's last regular-session SPY trade, 15:59 in New York
    ts = "2026-11-30T20:59:00+00:00"
    tape.append("finnhub", "trade", "SPY", ts, {"p": 612.5, "s": "SPY"}, ts)
    tape.close()
    call = posture.run(tmp_path, journal, tmp_path / "skills", NOW)
    row = journal.db.execute("SELECT * FROM calls WHERE id = ?", (call,)).fetchone()
    assert (row["subject"], row["verdict"], row["prob_pct"]) == ("SPY", "cash priority", 62)
    assert row["reasoning"] == "5 of 5 inputs · by your posture rule · ceiling 43% · band 40"
    coach = journal.db.execute(
        "SELECT payload_json FROM inputs WHERE source = 'exposure-coach'").fetchone()[0]
    assert '"recommendation":"REDUCE_ONLY"' in coach
    assert '"inputs_provided":["regime","top_risk","breadth","uptrend","ftd"]' in coach
    assert journal.db.execute("SELECT count(*) FROM outcomes").fetchone()[0] == 3
    spy = journal.db.execute(
        "SELECT as_of, payload_json FROM inputs WHERE source = 'finnhub quote'").fetchone()
    assert (spy[0], json.loads(spy[1])) == (ts, {"symbol": "SPY", "price": 612.5})
