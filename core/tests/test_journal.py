import json
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime

import pytest

from powerhouse.journal import Journal

WED = datetime(2026, 11, 25, 15, tzinfo=UTC)  # 10:00 in New York, the day before Thanksgiving


@pytest.fixture
def journal(tmp_path):
    j = Journal(tmp_path, now=lambda: WED)
    yield j
    j.close()


def test_calls_and_inputs_cannot_be_updated_deleted_or_replaced(journal):
    quote = {"source": "finnhub quote", "fetched_at": WED.isoformat(), "as_of": WED.isoformat(),
             "payload": {"s": "EXMP", "p": 101.5}}
    journal.record_call("rule_check", "EXMP", "red", "earnings date unknown", [quote], [])
    sha, lic = journal.db.execute("SELECT sha256, licence_json FROM inputs").fetchone()
    assert json.loads(lic) == {"vendor": "finnhub", "adapter": "finnhub quote",
                               "no_train": True, "purge_on_cancel": True}  # feeds.yaml's
    for sql in ("UPDATE inputs SET payload_json = '{}'", "DELETE FROM inputs",
                "INSERT OR REPLACE INTO inputs(id, snapshot_id, source, sha256)"
                " VALUES (1, 's', 'x', 'y')",
                "UPDATE calls SET verdict = 'changed', prob_pct = 99", "DELETE FROM calls",
                "INSERT OR REPLACE INTO calls(id, ts, kind, snapshot_id)"
                " VALUES (1, 't', 'k', 's')"):
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            journal.db.execute(sql)
    assert journal.db.execute("SELECT sha256 FROM inputs").fetchone()[0] == sha
    assert journal.db.execute("SELECT verdict FROM calls").fetchone()[0] == "red"


def test_an_override_reason_under_20_characters_raises(journal):
    with pytest.raises(ValueError):
        journal.record_override("P-1", "earnings", "  felt lucky today  ")  # 16 once trimmed
    assert journal.db.execute("SELECT count(*) FROM overrides").fetchone()[0] == 0
    journal.record_override("P-1", "earnings", "guidance already out, reaction priced")
    assert journal.db.execute("SELECT count(*) FROM overrides").fetchone()[0] == 1


def test_a_changed_plan_is_a_new_version_and_the_old_one_stays(journal, tmp_path):
    plans = tmp_path / "plans.yaml"
    plans.write_text("- {id: P-1, symbol: exmp, entry: [140.5, 141.2], stop: 137.8}\n")
    assert journal.sync_plans() == ["P-1"]
    assert journal.sync_plans() == []  # unchanged: no new row
    plans.write_text("- {id: P-1, symbol: EXMP, entry: [140.5, 141.2], stop: 138.4, target: 150}\n")
    assert journal.sync_plans() == ["P-1"]
    rows = journal.db.execute(
        "SELECT version, symbol, side, stop, target, expiry_day, stage FROM plans ORDER BY version"
    ).fetchall()
    assert [tuple(r) for r in rows] == [  # expiry: 10 trading days on, Thanksgiving skipped
        (1, "EXMP", "LONG", 137.8, None, "2026-12-10", "watching"),
        (2, "EXMP", "LONG", 138.4, 150.0, "2026-12-10", "watching"),
    ]
    assert journal.plan("P-1")["version"] == 2
    plans.write_text("[]\n")  # removed: invalidated, a new row, not a rule check
    assert journal.sync_plans() == []
    assert (journal.plan("P-1")["version"], journal.plan("P-1")["stage"]) == (3, "invalidated")
    plans.write_text("- {id: P-1, symbol: EXMP, entry: [140.5, 141.2], stop: 138.4, target: 150}\n")
    assert journal.sync_plans() == ["P-1"]  # back: watching again
    assert (journal.plan("P-1")["version"], journal.plan("P-1")["stage"]) == (4, "watching")


WRITER = """
import sys
from powerhouse.journal import Journal
j = Journal(sys.argv[1])
for i in range(100):
    quote = {"source": "coinbase", "fetched_at": "t", "payload": {"i": i}}
    j.record_call("posture", "SPY", "Posture: not enough data", "2 inputs missing", [quote], [])
"""


def test_a_writer_and_a_reader_process_share_the_journal(tmp_path):
    cmd = [sys.executable, "-c", WRITER, str(tmp_path)]
    writer = subprocess.Popen(cmd, stderr=subprocess.PIPE, text=True)
    reader = Journal(tmp_path)  # migrates while the writer does
    try:
        seen = []
        while writer.poll() is None:
            seen.append(reader.db.execute("SELECT count(*) FROM calls").fetchone()[0])
        _, err = writer.communicate()
        assert writer.returncode == 0, err
        assert seen == sorted(seen)
        assert reader.db.execute("SELECT count(*) FROM calls").fetchone()[0] == 100
    finally:
        reader.close()
        if writer.poll() is None:
            writer.kill()
