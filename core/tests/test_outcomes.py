from datetime import UTC, date, datetime

import pytest

from powerhouse.journal import Journal
from powerhouse.outcomes import fill_due
from powerhouse.tape import Tape

WED = datetime(2026, 11, 25, 15, tzinfo=UTC)  # the day before Thanksgiving


@pytest.fixture
def journal(tmp_path):
    j = Journal(tmp_path, now=lambda: WED)
    yield j
    j.close()


def call(journal, subject, crypto=False):
    call_id = journal.record_call("rule_check", subject, "green", "within your rules", [], [])
    journal.add_outcome_slots(call_id, WED.date(), crypto)
    return call_id


def slots(journal, call_id):
    rows = journal.db.execute(
        "SELECT horizon, due_day, value, note, filled_ts IS NOT NULL FROM outcomes"
        " WHERE call_id = ? ORDER BY horizon", (call_id,)
    )
    return {r[0]: tuple(r)[1:] for r in rows}


def tick(tape, source, feed, symbol, ts, payload):
    tape.append(source, feed, symbol, ts, payload, received_ts=ts)


def test_a_wednesday_crypto_call_fills_plus_1_on_thanksgiving_from_the_tape(journal, tmp_path):
    call_id = call(journal, "BTC-USD", crypto=True)  # 24/7: UTC days, no holiday skipped
    tape = Tape(tmp_path)
    tick(tape, "coinbase", "ticker", "BTC-USD", "2026-11-26T12:00:00+00:00", {"price": "59000"})
    tick(tape, "coinbase", "ticker", "BTC-USD", "2026-11-26T23:59:00+00:00", {"price": "59500.5"})
    tick(tape, "coinbase", "ticker", "BTC-USD", "2026-11-27T00:00:01+00:00", {"price": "60000"})
    tape.close()
    assert fill_due(journal, tmp_path, date(2026, 11, 27)) == 1
    found = slots(journal, call_id)
    assert found[1] == ("2026-11-26", 59500.5, "coinbase close 59500.5", True)  # Thursday's
    assert found[5] == ("2026-11-30", None, None, False)  # not due yet: untried


def test_a_4_to_1_split_moves_the_comparison_price(journal, tmp_path):
    call_id = call(journal, "EXMP")
    (tmp_path / "splits.yaml").write_text('EXMP: [{date: 2026-11-27, ratio: "4:1"}]\n')
    tape = Tape(tmp_path)
    tick(tape, "finnhub", "trade", "EXMP", "2026-11-27T15:00:00+00:00", {"p": 101, "s": "EXMP"})
    # 13:30 in New York: after the half-day close, so not the session's close.
    tick(tape, "finnhub", "trade", "EXMP", "2026-11-27T18:30:00+00:00", {"p": 99, "s": "EXMP"})
    tape.close()
    fill_due(journal, tmp_path, date(2026, 11, 28))
    expected = ("2026-11-27", 404.0, "finnhub close 101 · split x4", True)
    assert slots(journal, call_id)[1] == expected


def test_a_symbol_with_no_price_source_stays_pending(journal, tmp_path):
    call_id = call(journal, "ZZZZ")
    assert fill_due(journal, tmp_path, date(2026, 11, 28)) == 0
    assert slots(journal, call_id)[1] == ("2026-11-27", None, "no price source", False)
