"""Intraday bars from the owner's tape, and the no-lookahead proof. Synthetic tape only."""

import os
import random
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from powerhouse import bars, intraday
from powerhouse.compact import compact_closed_days
from powerhouse.tape import Tape
from powerhouse.clock import NEW_YORK
from powerhouse.intraday import opening_range, split_sessions

FIELD = {"finnhub": ("trade", "p"), "coinbase": ("ticker", "price"), "kraken": ("ticker", "last")}


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def tick(tape: Tape, source: str, symbol: str, ts: str, price: float, size=None,
         received=None) -> dict:
    feed, field = FIELD[source]
    payload = {field: price, "s": symbol} | ({"v": size} if size is not None else {})
    return tape.append(source, feed, symbol, ts, payload, received or ts)


def ohlcvn(b: dict) -> tuple:
    return b["start_ny"][11:16], b["o"], b["h"], b["l"], b["c"], b["v"], b["n"]


def test_us_bars_start_stamped_with_ohlcv_and_only_the_regular_session(tmp_path):
    tape = Tape(tmp_path)
    for ts, p, v in (("2026-11-30T14:29:59+00:00", 90.0, 5),    # 09:29:59 ET: pre-market
                     ("2026-11-30T14:30:00+00:00", 100.0, 10),  # the open print
                     ("2026-11-30T14:32:10+00:00", 103.0, 20),
                     ("2026-11-30T14:31:00+00:00", 98.0, 5),    # written late, earlier stamp
                     ("2026-11-30T14:34:59+00:00", 101.0, 1),
                     ("2026-11-30T14:35:00+00:00", 102.0, 2),   # starts the 09:35 bar
                     ("2026-11-30T20:59:59+00:00", 110.0, 3),   # 15:59:59 ET: last bar
                     ("2026-11-30T21:00:00+00:00", 120.0, 4)):  # 16:00 ET: after the close
        tick(tape, "finnhub", "NVDA", ts, p, v)
    tick(tape, "finnhub", "AMD", "2026-11-30T14:31:00+00:00", 1.0, 1)
    tape.close()
    end = at("2026-11-30T22:00:00+00:00")
    got = intraday.bars_until(tmp_path, "NVDA", "5m", end)
    assert [ohlcvn(b) for b in got] == [("09:30", 100.0, 103.0, 98.0, 101.0, 36.0, 4),
                                        ("09:35", 102.0, 102.0, 102.0, 102.0, 2.0, 1),
                                        ("15:55", 110.0, 110.0, 110.0, 110.0, 3.0, 1)]
    first = got[0]
    assert (first["start"], first["asof"], first["src"]) == (
        "2026-11-30T14:30:00+00:00", "2026-11-30T14:35:00+00:00", "finnhub")
    assert set(first) == {"start", "start_ny", "o", "h", "l", "c", "v", "n", "asof", "src", "ref"}
    rec = bars.records(tmp_path, "finnhub", date(2026, 11, 30), sha=first["ref"].split(":")[-1])
    assert rec[0]["payload"]["p"] == 101.0  # ref is the close's print
    one = intraday.bars_until(tmp_path, "NVDA", "1m", end)
    assert [ohlcvn(b)[:5] for b in one[:3]] == [("09:30", 100.0, 100.0, 100.0, 100.0),
                                                ("09:31", 98.0, 98.0, 98.0, 98.0),
                                                ("09:32", 103.0, 103.0, 103.0, 103.0)]
    with pytest.raises(ValueError):
        intraday.bars_until(tmp_path, "NVDA", "15m", end)


def test_the_forming_bar_is_left_out_and_a_bar_counts_once_its_close_time_passes(tmp_path):
    tape = Tape(tmp_path)
    tick(tape, "finnhub", "NVDA", "2026-11-30T14:30:05+00:00", 100.0, 1)
    tick(tape, "finnhub", "NVDA", "2026-11-30T14:35:05+00:00", 101.0, 1)
    tape.close()
    starts = lambda until: [b["start_ny"][11:16] for b in intraday.bars_until(  # noqa: E731
        tmp_path, "NVDA", "5m", at(until))]
    assert starts("2026-11-30T14:34:59+00:00") == []  # the 09:30 bar is still forming
    assert starts("2026-11-30T14:35:00+00:00") == ["09:30"]  # it closes at 09:35:00
    assert starts("2026-11-30T14:39:59+00:00") == ["09:30"]
    assert starts("2026-11-30T14:40:00+00:00") == ["09:30", "09:35"]


def test_a_half_day_closes_at_one_and_sessions_hold_only_ended_ones(tmp_path):
    tape = Tape(tmp_path)
    tick(tape, "finnhub", "NVDA", "2026-11-27T14:30:00+00:00", 95.0, 1)   # 09:30 ET
    tick(tape, "finnhub", "NVDA", "2026-11-27T17:59:30+00:00", 96.0, 1)   # 12:59:30 ET
    tick(tape, "finnhub", "NVDA", "2026-11-27T18:05:00+00:00", 80.0, 1)   # 13:05 ET: closed
    tick(tape, "finnhub", "NVDA", "2026-11-30T14:30:00+00:00", 100.0, 1)  # Monday, trading
    tape.close()
    got = intraday.bars_until(tmp_path, "NVDA", "5m", at("2026-11-30T15:00:00+00:00"))
    assert [b["start_ny"][:16] for b in got] == ["2026-11-27T09:30", "2026-11-27T12:55",
                                                 "2026-11-30T09:30"]
    past = intraday.sessions(tmp_path, "NVDA", "5m", at("2026-11-30T15:00:00+00:00"))
    assert [(s["day"], s["close"], s["slots"], s["full"], len(s["bars"])) for s in past] == [
        ("2026-11-27", "2026-11-27T18:00:00+00:00", 42, False, 2)]
    later = intraday.sessions(tmp_path, "NVDA", "1m", at("2026-11-30T21:00:00+00:00"))
    assert [(s["day"], s["slots"]) for s in later] == [("2026-11-27", 210), ("2026-11-30", 390)]


def test_crypto_bars_run_on_utc_days_coinbase_first_then_kraken(tmp_path):
    tape = Tape(tmp_path)
    tick(tape, "coinbase", "BTC-USD", "2026-11-29T23:58:10Z", 100.0)
    tick(tape, "coinbase", "BTC-USD", "2026-11-29T23:59:59.900000001Z", 103.0,
         received="2026-11-30T00:00:01+00:00")  # lands in the next day's file
    tick(tape, "kraken", "BTC/USD", "2026-11-29T23:59:30Z", 999.0)  # Coinbase has this bar
    tick(tape, "kraken", "BTC/USD", "2026-11-30T00:00:30Z", 104.0)  # Coinbase has none
    tape.close()
    got = intraday.bars_until(tmp_path, "btc-usd", "1m", at("2026-11-30T00:05:00+00:00"),
                              crypto=True)
    assert [(b["start"], b["o"], b["c"], b["v"], b["n"], b["src"]) for b in got] == [
        ("2026-11-29T23:58:00+00:00", 100.0, 100.0, None, 1, "coinbase"),
        ("2026-11-29T23:59:00+00:00", 103.0, 103.0, None, 1, "coinbase"),
        ("2026-11-30T00:00:00+00:00", 104.0, 104.0, None, 1, "kraken")]
    days = intraday.split_sessions(got, crypto=True)
    assert [(s["day"], s["open"], s["slots"], len(s["bars"])) for s in days] == [
        ("2026-11-29", "2026-11-29T00:00:00+00:00", 1440, 2),
        ("2026-11-30", "2026-11-30T00:00:00+00:00", 1440, 1)]
    assert intraday.bars_until(tmp_path, "NVDA", "1m", at("2026-11-30T00:05:00+00:00"),
                               crypto=True) == []


def test_parquet_history_and_todays_jsonl_mix_and_since_bounds_the_read(tmp_path):
    tape = Tape(tmp_path)
    tick(tape, "finnhub", "NVDA", "2026-11-27T14:30:00+00:00", 95.0, 1)
    tick(tape, "finnhub", "NVDA", "2026-11-27T14:31:00+00:00", 97.0, 2)
    tick(tape, "finnhub", "NVDA", "2026-11-27T14:32:00+00:00", 96.0, 3,
         received="2026-11-30T14:00:00+00:00")  # received days later: Monday's file
    tick(tape, "finnhub", "NVDA", "2026-11-30T14:30:00+00:00", 100.0, 4)
    tape.close()
    assert compact_closed_days(tmp_path, date(2026, 11, 30))
    # Spoil the compacted day's JSONL: only its Parquet can give the right bars now.
    (tmp_path / "tape" / "finnhub" / "2026-11-27.jsonl").write_text("not json\n")
    end = at("2026-11-30T15:00:00+00:00")
    got = intraday.bars_until(tmp_path, "NVDA", "5m", end)
    assert [ohlcvn(b) for b in got] == [("09:30", 95.0, 97.0, 95.0, 96.0, 6.0, 3),
                                        ("09:30", 100.0, 100.0, 100.0, 100.0, 4.0, 1)]
    assert got[0]["ref"].startswith("tape:finnhub:2026-11-30:")  # the late print's own file
    # Before Monday's file reached the tape, Friday's bar had two prints.
    friday = intraday.bars_until(tmp_path, "NVDA", "5m", at("2026-11-29T00:00:00+00:00"))
    assert [ohlcvn(b) for b in friday] == [("09:30", 95.0, 97.0, 95.0, 97.0, 3.0, 2)]
    recent = intraday.bars_until(tmp_path, "NVDA", "5m", end, since=at("2026-11-30T00:00Z"))
    assert [b["start"] for b in recent] == ["2026-11-30T14:30:00+00:00"]


# The no-lookahead proof ----------------------------------------------------------------

OPEN = at("2026-11-30T14:30:00+00:00")


def _tape(rng: random.Random) -> list[tuple]:
    """A seeded session of prints: (source_ts, received_ts, price, size). One in five is
    received late, up to 7 minutes after its stamp, so late prints stamped earlier exist."""
    out, price = [], 100.0
    for _ in range(250):
        ts = OPEN + timedelta(seconds=rng.uniform(0, 45 * 60))
        late = rng.uniform(60, 420) if rng.random() < 0.2 else rng.uniform(0, 2)
        price = round(price + rng.gauss(0, 0.2), 2)
        out.append((ts, ts + timedelta(seconds=late), price, rng.randint(1, 500)))
    return out


def _write(folder: Path, prints: list[tuple]) -> Path:
    tape = Tape(folder)
    for ts, got, price, size in sorted(prints, key=lambda p: p[1]):  # in arrival order
        tick(tape, "finnhub", "NVDA", ts.isoformat(), price, size, got.isoformat())
    tape.close()
    return folder


def _cuts(prints: list[tuple], rng: random.Random) -> list[datetime]:
    cuts = [OPEN + timedelta(seconds=rng.uniform(0, 55 * 60)) for _ in range(20)]
    cuts += [OPEN + timedelta(minutes=m) for m in range(0, 56, 5)]  # exactly at bar closes
    cuts += [p[0] for p in prints[:10]] + [p[1] for p in prints[10:20]]  # exactly on stamps
    return cuts


def _lookahead_free(tmp_path: Path, seed: int) -> list[str]:
    """Cuts where bars_until differs between the whole tape and only what was seen by the
    cut: any difference means a future tick leaked into the past."""
    rng = random.Random(seed)
    prints = _tape(rng)
    whole = _write(tmp_path / "whole", prints)
    leaks = []
    for i, cut in enumerate(_cuts(prints, rng)):
        seen = [p for p in prints if p[0] <= cut and p[1] <= cut]
        known = _write(tmp_path / f"cut{i}", seen)
        for interval in intraday.STEP:
            if (intraday.bars_until(whole, "NVDA", interval, cut)
                    != intraday.bars_until(known, "NVDA", interval, cut)):
                leaks.append(f"{interval} at {cut.isoformat()}")
    return leaks


def test_no_lookahead_ticks_after_the_cut_never_change_the_bars(tmp_path):
    assert _lookahead_free(tmp_path, seed=7) == []


@pytest.mark.parametrize("naive", [lambda ts, received, until: True,  # no guard at all
                                   lambda ts, received, until: ts <= until])  # ignores arrival
def test_the_proof_catches_a_naive_build_without_the_guard(tmp_path, monkeypatch, naive):
    monkeypatch.setattr(intraday, "_seen", naive)
    assert _lookahead_free(tmp_path, seed=7)  # the planted future ticks leak


def test_a_late_print_stamped_earlier_is_not_seen_until_it_arrives(tmp_path):
    tape = Tape(tmp_path)
    tick(tape, "finnhub", "NVDA", "2026-11-30T14:30:10+00:00", 100.0, 1)
    tick(tape, "finnhub", "NVDA", "2026-11-30T14:34:50+00:00", 90.0, 1,
         received="2026-11-30T14:36:00+00:00")  # stamped in the 09:30 bar, arrives 09:36
    tape.close()
    lows = lambda until: [b["l"] for b in intraday.bars_until(  # noqa: E731
        tmp_path, "NVDA", "5m", at(until))]
    assert lows("2026-11-30T14:35:30+00:00") == [100.0]
    assert lows("2026-11-30T14:36:00+00:00") == [90.0]



def test_daylight_saving_moves_the_open_in_utc(tmp_path):
    tape = Tape(tmp_path)
    tick(tape, "finnhub", "NVDA", "2026-10-30T13:30:00+00:00", 100.0, 1)  # 09:30 EDT
    tick(tape, "finnhub", "NVDA", "2026-11-02T13:30:00+00:00", 90.0, 1)   # 08:30 EST: pre-market
    for minute in (30, 35, 40):
        tick(tape, "finnhub", "NVDA", f"2026-11-02T14:{minute}:00+00:00", 101.0, 1)  # from 09:30 EST
    tape.close()
    got = intraday.sessions(tmp_path, "NVDA", "5m", at("2026-11-03T00:00:00+00:00"))
    assert [(s["day"], s["bars"][0]["start_ny"][11:16]) for s in got] == [
        ("2026-10-30", "09:30"), ("2026-11-02", "09:30")]
    assert len(got[1]["bars"]) == 3  # the 08:30 print is dropped
    assert intraday.opening_range(got[1], 15) == (101.0, 101.0)


UPSTREAM = os.environ.get("PH_UPSTREAM_DIR")


@pytest.mark.skipif(not UPSTREAM, reason="set PH_UPSTREAM_DIR to a local day-trader-skill checkout")
def test_upstream_tsla_opening_range_matches_to_the_cent():
    """The outside judge, run locally only: their fixture is Yahoo-derived and never committed."""
    import gzip
    import json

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
    high, low = opening_range(day, minutes=15)
    assert (round(low, 2), round(high, 2)) == (354.47, 362.18)
    ten_ten = next(b for b in day["bars"]
                   if datetime.fromisoformat(b["start"]).astimezone(NEW_YORK).strftime("%H:%M") == "10:10")
    assert round(ten_ten["c"], 2) == 364.18
