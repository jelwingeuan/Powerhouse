"""moomoo snapshots as an equity price: HK names by the HKEX session, US names after Finnhub."""

import json
from datetime import UTC, date, datetime

from powerhouse import bars
from powerhouse.clock import session_state
from powerhouse.router import open_outbox
from powerhouse.tape import Tape
from powerhouse.watchers import Watchers

NOW = datetime(2026, 12, 1, 14, 42, tzinfo=UTC)
FRM, TO = date(2026, 11, 1), date(2026, 12, 1)


def snap(tape: Tape, symbol: str, at: str, price: float) -> dict:
    code = symbol if symbol.startswith("HK.") else f"US.{symbol}"
    return tape.append("moomoo", "snapshot", symbol, at, {"last_price": price, "code": code}, at)


def trade(tape: Tape, symbol: str, at: str, price: float) -> dict:
    return tape.append("finnhub", "trade", symbol, at, {"p": price, "s": symbol}, at)


def ohlc(b: dict) -> tuple:
    return b["day"], b["o"], b["h"], b["l"], b["c"], b["src"]


def test_the_hkex_session_has_a_lunch_break_and_no_post():
    def at(h, m):
        return session_state("hk_equity", datetime(2026, 11, 30, h, m, tzinfo=UTC))
    # 09:29, 09:30, 11:59, 12:00, 12:59, 13:00, 15:59, 16:00 in Hong Kong
    assert [at(1, 29), at(1, 30), at(3, 59), at(4, 0), at(4, 59), at(5, 0), at(7, 59),
            at(8, 0)] == ["closed", "regular", "regular", "closed", "closed", "regular",
                          "regular", "closed"]
    assert session_state("hk_equity", datetime(2026, 11, 28, 3, tzinfo=UTC)) == "closed"  # Sat


def test_an_hk_bar_is_the_hkex_session_by_hong_kong_day_without_the_lunch_break(tmp_path):
    tape = Tape(tmp_path)
    for at, p in (("2026-11-30T01:29:00+00:00", 90.0),   # 09:29 HKT: before the open
                  ("2026-11-30T01:35:00+00:00", 100.0),
                  ("2026-11-30T03:00:00+00:00", 105.0),
                  ("2026-11-30T04:30:00+00:00", 200.0),  # 12:30 HKT: lunch break
                  ("2026-11-30T05:10:00+00:00", 98.0),
                  ("2026-11-30T07:59:00+00:00", 101.0),
                  ("2026-11-30T08:05:00+00:00", 50.0),   # 16:05 HKT: after the close
                  ("2026-11-28T02:00:00+00:00", 70.0),   # a Saturday
                  ("2026-12-01T01:40:00+00:00", 102.0)):  # 1 Dec in Hong Kong, 30 Nov in NY
        snap(tape, "HK.00700", at, p)
    tape.close()
    got = bars.daily(tmp_path, "HK.00700", False, FRM, TO, NOW)
    assert [ohlc(b) for b in got] == [("2026-11-30", 100.0, 105.0, 98.0, 101.0, "moomoo"),
                                      ("2026-12-01", 102.0, 102.0, 102.0, 102.0, "moomoo")]
    assert got[0]["ref"].startswith("tape:moomoo:2026-11-30:")
    start, end = datetime(2026, 11, 30, tzinfo=UTC), datetime(2026, 11, 30, 23, tzinfo=UTC)
    assert bars.extremes(tmp_path, "HK.00700", False, start, end, NOW) == (98.0, 105.0, 4,
                                                                          "moomoo")


def test_a_us_name_with_only_moomoo_snapshots_gets_regular_session_bars(tmp_path):
    tape = Tape(tmp_path)
    snap(tape, "AAPL", "2026-11-30T13:00:00+00:00", 90.0)  # 08:00 ET: before the open
    snap(tape, "AAPL", "2026-11-30T14:31:00+00:00", 100.0)
    snap(tape, "AAPL", "2026-11-30T20:59:00+00:00", 101.0)
    tape.close()
    got = bars.daily(tmp_path, "AAPL", False, FRM, TO, NOW)
    assert [ohlc(b) for b in got] == [("2026-11-30", 100.0, 101.0, 100.0, 101.0, "moomoo")]


def test_finnhub_wins_a_us_day_both_have_and_moomoo_fills_one_it_missed(tmp_path):
    tape = Tape(tmp_path)
    trade(tape, "NVDA", "2026-11-30T15:00:00+00:00", 100.0)
    snap(tape, "NVDA", "2026-11-30T15:00:00+00:00", 500.0)
    snap(tape, "NVDA", "2026-11-27T15:00:00+00:00", 95.0)
    tape.close()
    got = bars.daily(tmp_path, "NVDA", False, FRM, TO, NOW)
    assert [ohlc(b) for b in got] == [("2026-11-27", 95.0, 95.0, 95.0, 95.0, "moomoo"),
                                      ("2026-11-30", 100.0, 100.0, 100.0, 100.0, "finnhub")]
    start, end = datetime(2026, 11, 30, tzinfo=UTC), datetime(2026, 11, 30, 23, tzinfo=UTC)
    assert bars.extremes(tmp_path, "NVDA", False, start, end, NOW) == (100.0, 100.0, 1,
                                                                       "finnhub")


def test_crypto_bars_ignore_moomoo(tmp_path):
    tape = Tape(tmp_path)
    tape.append("coinbase", "ticker", "BTC-USD", "2026-11-30T12:00:00Z", {"price": 100.0},
                "2026-11-30T12:00:00+00:00")
    snap(tape, "BTC-USD", "2026-11-30T12:30:00+00:00", 999.0)
    tape.close()
    got = bars.daily(tmp_path, "BTC-USD", True, FRM, TO, NOW)
    assert [ohlc(b) for b in got] == [("2026-11-30", 100.0, 100.0, 100.0, 100.0, "coinbase")]


def test_a_moomoo_snapshot_through_a_stop_alerts_with_its_label(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    (tmp_path / "watchlist.yaml").write_text(json.dumps(["HK.00700"]))
    db = open_outbox(tmp_path)
    try:
        tape = Tape(tmp_path)
        plan = {"id": "P-7", "symbol": "HK.00700", "entry": [400, 405], "stop": 390}
        tape.listeners.append(Watchers(tmp_path, db, [plan]))
        snap(tape, "HK.00700", "2026-11-30T02:00:00+00:00", 389.0)
        tape.close()
        [(priority, instrument, event, text)] = db.execute(
            "SELECT priority, instrument, event, text FROM outbox").fetchall()
    finally:
        db.close()
    assert (priority, instrument, event) == ("P0", "HK.00700", "stop breached at 390")
    assert "\nmoomoo · " in text
