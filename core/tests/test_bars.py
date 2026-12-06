"""Daily bars from the owner's tape: US sessions, crypto UTC days, Parquet history, no backfill."""

import json
from datetime import UTC, date, datetime

from powerhouse import bars
from powerhouse.compact import compact_closed_days
from powerhouse.tape import Tape

NOW = datetime(2026, 12, 1, 14, 42, tzinfo=UTC)


def tick(tape: Tape, source: str, symbol: str, at: str, price: float, received=None) -> dict:
    feed, field = {"finnhub": ("trade", "p"), "coinbase": ("ticker", "price"),
                   "kraken": ("ticker", "last")}[source]
    return tape.append(source, feed, symbol, at, {field: price, "s": symbol},
                       received or at)


def ohlc(b: dict) -> tuple:
    return b["day"], b["o"], b["h"], b["l"], b["c"]


def test_a_us_bar_is_the_regular_session_and_a_half_day_ends_at_one(tmp_path):
    tape = Tape(tmp_path)
    for at, p in (("2026-11-30T13:00:00+00:00", 90.0),   # 08:00 ET: before the open
                  ("2026-11-30T14:31:00+00:00", 100.0),
                  ("2026-11-30T18:00:00+00:00", 104.0),
                  ("2026-11-30T16:00:00+00:00", 97.0),   # written late, still in order of time
                  ("2026-11-30T20:59:30+00:00", 101.5),
                  ("2026-11-30T21:30:00+00:00", 120.0),  # 16:30 ET: after the close
                  ("2026-11-27T14:35:00+00:00", 95.0),
                  ("2026-11-27T17:59:00+00:00", 96.0),
                  ("2026-11-27T18:05:00+00:00", 80.0)):  # 13:05 ET on the half day
        tick(tape, "finnhub", "NVDA", at, p)
    tick(tape, "finnhub", "AMD", "2026-11-30T15:00:00+00:00", 1.0)
    tape.close()
    got = bars.daily(tmp_path, "NVDA", False, date(2026, 11, 1), date(2026, 12, 1), NOW)
    assert [ohlc(b) for b in got] == [("2026-11-27", 95.0, 96.0, 95.0, 96.0),
                                      ("2026-11-30", 100.0, 104.0, 97.0, 101.5)]
    last = got[-1]
    assert (last["asof"], last["src"]) == ("2026-11-30T20:59:30+00:00", "finnhub")
    assert set(last) == {"day", "o", "h", "l", "c", "asof", "src", "ref"}  # no payload
    rec = bars.records(tmp_path, "finnhub", date(2026, 11, 30), sha=last["ref"].split(":")[-1])
    assert rec[0]["payload"]["p"] == 101.5


def test_a_crypto_day_is_utc_by_source_ts_and_kraken_fills_a_day_coinbase_missed(tmp_path):
    tape = Tape(tmp_path)
    tick(tape, "coinbase", "BTC-USD", "2026-11-29T00:00:05Z", 100.0)
    tick(tape, "coinbase", "BTC-USD", "2026-11-29T23:59:59.900000001Z", 103.0,
         "2026-11-30T00:00:01+00:00")  # lands in the next day's file
    tick(tape, "kraken", "BTC/USD", "2026-11-29T12:00:00Z", 999.0)  # Coinbase has the day
    tick(tape, "kraken", "BTC/USD", "2026-11-30T12:00:00Z", 104.0)
    tick(tape, "coinbase", "BTC-USD", "2026-12-01T14:42:30Z", 200.0)  # after now
    tape.close()
    got = bars.daily(tmp_path, "BTC-USD", True, date(2026, 11, 1), date(2026, 12, 1), NOW)
    assert [(*ohlc(b), b["src"]) for b in got] == [
        ("2026-11-29", 100.0, 103.0, 100.0, 103.0, "coinbase"),
        ("2026-11-30", 104.0, 104.0, 104.0, 104.0, "kraken")]
    assert got[0]["ref"].startswith("tape:coinbase:2026-11-30:")  # the file that holds it


def test_no_backfill_history_starts_with_the_tape_and_parquet_days_count(tmp_path):
    (tmp_path / "cache" / "fmp").mkdir(parents=True)
    (tmp_path / "cache" / "fmp" / "ETH-USD.json").write_text(json.dumps(
        {"bars": [{"date": "2026-10-01", "open": 1, "high": 1, "low": 1, "close": 1}]}))
    tape = Tape(tmp_path)
    for day, p in ((25, 10.0), (26, 11.0), (30, 12.0)):
        tick(tape, "coinbase", "ETH-USD", f"2026-11-{day}T10:00:00Z", p)
    tape.close()
    compact_closed_days(tmp_path, date(2026, 11, 28))
    (tmp_path / "tape" / "coinbase" / "2026-11-25.jsonl").write_text("")  # Parquet only now
    got = bars.daily(tmp_path, "ETH-USD", True, date(2025, 12, 1), date(2026, 12, 1), NOW)
    assert [b["day"] for b in got] == ["2026-11-25", "2026-11-26", "2026-11-30"]
    assert bars.daily(tmp_path, "SOL-USD", True, date(2025, 12, 1), date(2026, 12, 1), NOW) == []


def test_a_tick_received_after_now_is_not_in_a_bar(tmp_path):
    tape = Tape(tmp_path)
    tick(tape, "coinbase", "BTC-USD", "2026-12-01T14:00:00Z", 100.0)
    tick(tape, "coinbase", "BTC-USD", "2026-12-01T14:40:00Z", 150.0,
         "2026-12-01T14:50:00+00:00")  # before now by source_ts, received after it
    tape.close()
    got = bars.daily(tmp_path, "BTC-USD", True, date(2026, 11, 1), date(2026, 12, 1), NOW)
    assert [ohlc(b) for b in got] == [("2026-12-01", 100.0, 100.0, 100.0, 100.0)]
