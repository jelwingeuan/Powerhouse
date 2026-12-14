"""moomoo prices on Today, quotes and intraday bars: HK names by the HKEX session, US names
with Finnhub first."""

import contextlib
import json
from datetime import UTC, datetime, timedelta

from powerhouse import intraday, render
from powerhouse.journal import Journal
from powerhouse.outcomes import quote
from powerhouse.tape import Tape

HK_OPEN = datetime(2026, 12, 1, 2, tzinfo=UTC)  # Tuesday 10:00 in Hong Kong
HK_LUNCH = datetime(2026, 12, 1, 4, 30, tzinfo=UTC)  # 12:30 in Hong Kong
US_OPEN = datetime(2026, 12, 1, 14, 42, tzinfo=UTC)  # 09:42 in New York


def feeds(data, now, **states) -> None:
    """state/feeds.json; states: name=blind (bool)."""
    doc = {"ts": now.isoformat(), "session": "regular", "feeds": {
        n: {"last_tick": now.isoformat(), "age_s": 5, "limit_s": 600, "blind": b,
            "idle": False} for n, b in states.items()}}
    (data / "state").mkdir(parents=True, exist_ok=True)
    (data / "state" / "feeds.json").write_text(json.dumps(doc))


def plan(data, symbol: str) -> None:
    (data / "plans.yaml").write_text(
        f"- {{id: P-1, symbol: {symbol}, entry: [400, 405], stop: 390, expiry_day: 2026-12-11}}\n")
    with contextlib.closing(Journal(data, now=lambda: HK_OPEN - timedelta(hours=1))) as j:
        j.sync_plans()


def snap(tape: Tape, symbol: str, at: datetime, price: float) -> dict:
    return tape.append("moomoo", "snapshot", symbol, at.isoformat(), {"last_price": price},
                       at.isoformat())


def trade(tape: Tape, symbol: str, at: datetime, price: float) -> dict:
    return tape.append("finnhub", "trade", symbol, at.isoformat(), {"p": price}, at.isoformat())


def price(data, now) -> dict:
    (row,) = render.today(data, now)["closest"]
    return row["price"]


def test_an_hk_plan_reads_moomoo_on_the_hkex_session_while_finnhub_is_blind(tmp_path):
    plan(tmp_path, "HK.00700")
    feeds(tmp_path, HK_OPEN, finnhub=True, moomoo=False)
    assert (price(tmp_path, HK_OPEN)["source"], price(tmp_path, HK_OPEN)["blind"]) == (
        "moomoo", False)  # no tick yet: never labelled Finnhub
    tape = Tape(tmp_path)
    snap(tape, "HK.00700", HK_OPEN - timedelta(seconds=6), 402.4)
    tape.close()
    p = price(tmp_path, HK_OPEN)
    assert (p["value"], p["text"], p["source"], p["blind"], p["stale"]) == (
        402.4, "402.40", "moomoo", False, False)
    assert p["ring"] == 0.1  # the session is open: the age counts
    lunch = price(tmp_path, HK_LUNCH)
    assert (lunch["value"], lunch["age"], lunch["ring"]) == (402.4, "close · Tue", 0.0)
    feeds(tmp_path, HK_OPEN, finnhub=False, moomoo=True)
    assert price(tmp_path, HK_OPEN)["text"] == "feed blind"


def test_a_us_plan_is_blind_only_when_every_equity_source_is(tmp_path):
    plan(tmp_path, "NVDA")
    tape = Tape(tmp_path)
    snap(tape, "NVDA", US_OPEN - timedelta(seconds=3), 401.0)
    tape.close()
    feeds(tmp_path, US_OPEN, finnhub=True, moomoo=False)
    p = price(tmp_path, US_OPEN)
    assert (p["value"], p["source"], p["blind"]) == (401.0, "moomoo", False)
    feeds(tmp_path, US_OPEN, finnhub=True, moomoo=True)
    assert price(tmp_path, US_OPEN)["blind"] is True


def rec(source: str, symbol: str, at: datetime, price: float) -> dict:
    feed, field = {"finnhub": ("trade", "p"), "moomoo": ("snapshot", "last_price")}[source]
    return {"source": source, "feed": feed, "symbol": symbol, "source_ts": at.isoformat(),
            "payload": {field: price}}


def test_the_listener_keeps_finnhub_first_and_each_market_s_session():
    prices = render.Prices()
    prices(rec("moomoo", "AAPL", US_OPEN - timedelta(hours=2), 9.0))  # pre-market: dropped
    assert "AAPL" not in prices
    prices(rec("moomoo", "AAPL", US_OPEN, 10.0))  # none stored: it fills
    prices(rec("finnhub", "AAPL", US_OPEN + timedelta(seconds=1), 11.0))
    prices(rec("moomoo", "AAPL", US_OPEN + timedelta(seconds=2), 12.0))  # never over Finnhub
    assert prices["AAPL"][::2] == (11.0, "finnhub")
    prices(rec("moomoo", "HK.00700", HK_OPEN, 400.0))
    prices(rec("moomoo", "HK.00700", HK_LUNCH, 401.0))  # the lunch break: dropped
    prices(rec("moomoo", "HK.00700", HK_OPEN + timedelta(seconds=30), 402.0))
    assert prices["HK.00700"][::2] == (402.0, "moomoo")


def test_a_newer_day_of_moomoo_replaces_an_old_finnhub_price():
    prices = render.Prices()
    prices(rec("finnhub", "AAPL", US_OPEN - timedelta(days=1), 11.0))  # Finnhub went quiet
    prices(rec("moomoo", "AAPL", US_OPEN, 12.0))
    assert prices["AAPL"][::2] == (12.0, "moomoo")


def test_tape_reads_take_finnhub_first_and_session_filter_moomoo(tmp_path):
    tape = Tape(tmp_path)
    trade(tape, "AAPL", US_OPEN - timedelta(seconds=10), 11.0)
    snap(tape, "AAPL", US_OPEN - timedelta(seconds=5), 12.0)  # newer, but Finnhub first
    snap(tape, "HK.00700", HK_OPEN, 400.0)
    snap(tape, "HK.00700", HK_LUNCH, 401.0)  # the lunch break: not a session price
    tape.close()
    tick = render._tick(tmp_path, "AAPL", US_OPEN, None)
    assert (tick[0], tick[2]) == (11.0, "finnhub")
    assert quote(tmp_path, "AAPL", US_OPEN)["payload"]["price"] == 11.0
    assert quote(tmp_path, "HK.00700", US_OPEN)["payload"]["price"] == 400.0
    assert render._tick(tmp_path, "HK.00700", US_OPEN, None)[0] == 400.0


def test_hk_five_minute_bars_skip_the_lunch_break_and_split_by_hong_kong_day(tmp_path):
    tape = Tape(tmp_path)
    for at, p in (("2026-12-01T01:29:00+00:00", 90.0),   # 09:29 HKT: before the open
                  ("2026-12-01T01:30:00+00:00", 100.0),  # the 09:30 bar
                  ("2026-12-01T01:32:00+00:00", 103.0),
                  ("2026-12-01T03:58:00+00:00", 104.0),  # the 11:55 bar
                  ("2026-12-01T04:30:00+00:00", 200.0),  # 12:30 HKT: lunch break
                  ("2026-12-01T05:01:00+00:00", 98.0),   # the 13:00 bar
                  ("2026-12-01T08:05:00+00:00", 50.0)):  # after the close
        snap(tape, "HK.00700", datetime.fromisoformat(at), p)
    tape.close()
    got = intraday.bars_until(tmp_path, "HK.00700", "5m", datetime(2026, 12, 1, 9, tzinfo=UTC))
    assert [(b["start"][11:16], b["o"], b["h"], b["c"], b["v"], b["src"]) for b in got] == [
        ("01:30", 100.0, 103.0, 103.0, None, "moomoo"),
        ("03:55", 104.0, 104.0, 104.0, None, "moomoo"),
        ("05:00", 98.0, 98.0, 98.0, None, "moomoo")]
    (day,) = intraday.split_sessions(got)
    assert (day["day"], day["open"], day["close"], day["slots"], len(day["bars"])) == (
        "2026-12-01", "2026-12-01T01:30:00+00:00", "2026-12-01T08:00:00+00:00", 66, 3)
    assert intraday.opening_range(day) is None  # 09:35 and 09:40 are missing


def test_us_intraday_takes_finnhub_s_day_and_moomoo_fills_one_it_missed(tmp_path):
    tape = Tape(tmp_path)
    trade(tape, "NVDA", datetime(2026, 11, 30, 14, 31, tzinfo=UTC), 100.0)
    snap(tape, "NVDA", datetime(2026, 11, 30, 14, 41, tzinfo=UTC), 500.0)  # Finnhub's day
    snap(tape, "NVDA", datetime(2026, 11, 27, 14, 31, tzinfo=UTC), 95.0)
    snap(tape, "NVDA", datetime(2026, 11, 27, 13, 31, tzinfo=UTC), 1.0)  # pre-market
    tape.close()
    got = intraday.bars_until(tmp_path, "NVDA", "5m", datetime(2026, 12, 1, tzinfo=UTC))
    assert [(b["start"], b["c"], b["src"]) for b in got] == [
        ("2026-11-27T14:30:00+00:00", 95.0, "moomoo"),
        ("2026-11-30T14:30:00+00:00", 100.0, "finnhub")]
    assert [s["day"] for s in intraday.split_sessions(got)] == ["2026-11-27", "2026-11-30"]
