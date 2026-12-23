"""moomoo prices on Today, quotes and intraday bars: HK names by the HKEX session, a live US
price from moomoo first, a US day's bars from Finnhub first."""

import contextlib
import json
from datetime import UTC, datetime, timedelta

from powerhouse import collectors, intraday, render
from powerhouse.collectors import moomoo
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
    assert (lunch["value"], lunch["age"], lunch["ring"]) == (402.4, "last 09:59 · Tue", 0.0)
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


def test_the_listener_keeps_each_market_s_session():
    prices = render.Prices()
    prices(rec("moomoo", "AAPL", US_OPEN - timedelta(hours=2), 9.0))  # pre-market: dropped
    assert "AAPL" not in prices
    prices(rec("moomoo", "HK.00700", HK_OPEN, 400.0))
    prices(rec("moomoo", "HK.00700", HK_LUNCH, 401.0))  # the lunch break: dropped
    prices(rec("moomoo", "HK.00700", HK_OPEN + timedelta(seconds=30), 402.0))
    assert prices["HK.00700"][::2] == (402.0, "moomoo")


def test_a_us_price_is_moomoos_while_fresh_and_finnhubs_while_it_is_not():
    prices = render.Prices()

    def after(source: str, seconds: int, price: float) -> tuple:
        prices(rec(source, "AAPL", US_OPEN + timedelta(seconds=seconds), price))
        return prices["AAPL"][::2]

    assert after("finnhub", 0, 10.0) == (10.0, "finnhub")  # nothing from moomoo yet
    assert after("moomoo", 1, 11.0) == (11.0, "moomoo")
    assert after("finnhub", 40, 12.0) == (11.0, "moomoo")  # moomoo is still fresh
    assert after("finnhub", 61, 12.0) == (11.0, "moomoo")
    assert after("finnhub", 62, 13.0) == (13.0, "finnhub")  # OpenD went quiet: the backup
    assert after("finnhub", 90, 14.0) == (14.0, "finnhub")
    assert after("moomoo", 29, 11.5) == (14.0, "finnhub")  # an old one doesn't win it back
    assert after("moomoo", 91, 15.0) == (15.0, "moomoo")  # OpenD is back


def test_the_tape_is_read_in_the_same_order(tmp_path):
    tape = Tape(tmp_path)
    snap(tape, "AAPL", US_OPEN - timedelta(seconds=40), 11.0)
    trade(tape, "AAPL", US_OPEN - timedelta(seconds=5), 12.0)
    snap(tape, "MSFT", US_OPEN - timedelta(seconds=90), 21.0)
    trade(tape, "MSFT", US_OPEN - timedelta(seconds=5), 22.0)
    snap(tape, "HK.00700", HK_OPEN, 400.0)
    snap(tape, "HK.00700", HK_LUNCH, 401.0)  # the lunch break: not a session price
    tape.close()
    assert render._tick(tmp_path, "AAPL", US_OPEN, None)[::2] == (11.0, "moomoo")
    assert render._tick(tmp_path, "MSFT", US_OPEN, None)[::2] == (22.0, "finnhub")
    assert render._tick(tmp_path, "HK.00700", US_OPEN, None)[0] == 400.0
    assert quote(tmp_path, "HK.00700", US_OPEN)["payload"]["price"] == 400.0


def kept(data, now: datetime, refused=(), **rows) -> None:
    """cache/moomoo/last.json; rows: SYMBOL=(price, prev_close, its last trade's time)."""
    collectors.write_json(data / moomoo.LAST, {
        "ts": now.isoformat(), "refused": list(refused), "rows": {
            s.replace("_", "."): {"price": p, "prev_close": prev, "ts": ts.isoformat(),
                                  "seen": now.isoformat(), "name": f"{s} Inc"}
            for s, (p, prev, ts) in rows.items()}})


def watch(data, now, *names) -> list:
    (data / "watchlist.yaml").write_text(json.dumps(names))
    return render.today(data, now)["watch"]


def test_with_the_markets_shut_the_last_price_shows_with_its_time(tmp_path):
    saturday = datetime(2026, 12, 5, 15, tzinfo=UTC)
    # Prints after each close: HK's closing auction, New York's late prints. OpenD is shut now.
    kept(tmp_path, datetime(2026, 12, 4, 22, tzinfo=UTC),
         HK_00700=(402.4, 400.0, datetime(2026, 12, 4, 8, 8, tzinfo=UTC)),
         AAPL=(250.0, 255.0, datetime(2026, 12, 4, 21, 0, 2, tzinfo=UTC)))
    feeds(tmp_path, saturday, moomoo=True)
    plan(tmp_path, "HK.00700")
    p = price(tmp_path, saturday)
    assert (p["value"], p["text"], p["age"], p["blind"]) == (402.4, "402.40", "close · Fri", False)
    (us,) = watch(tmp_path, saturday, "AAPL", "HK.00700")  # HK.00700 is in closest
    assert (us["symbol"], us["name"], us["price"]["text"], us["price"]["age"]) == (
        "AAPL", "AAPL Inc", "250.00", "close · Fri")
    assert us["change"] == {"value": -1.96, "text": "−1.96%", "of": "previous close"}


def test_a_shut_market_says_when_a_price_is_not_the_close(tmp_path):
    morning = datetime(2026, 12, 7, 12, tzinfo=UTC)  # Monday 07:00 in New York
    ten = datetime(2026, 12, 4, 15, 2, tzinfo=UTC)
    kept(tmp_path, ten, AAPL=(250.0, 255.0, ten),  # OpenD was closed at 10:02 on Friday
         OLD=(3.0, 2.0, datetime(2026, 11, 20, 20, tzinfo=UTC)))
    assert [w["price"]["age"] for w in watch(tmp_path, morning, "AAPL", "OLD")] == [
        "last 10:02 · Fri", "close · 20 Nov"]
    kept(tmp_path, morning, AAPL=(250.0, 255.0, morning - timedelta(minutes=1)),
         NEXT=(250.0, 250.0, morning - timedelta(minutes=1)))
    a, b = watch(tmp_path, morning, "AAPL", "NEXT")
    assert a["price"]["age"] == "close · Fri"  # a pre-market poll still gives Friday's close
    assert a["change"]["text"] == "−1.96%"
    assert b["change"] is None  # the previous close moved on already: nothing to compare


def test_a_quiet_name_opend_keeps_confirming_is_not_stale(tmp_path):
    def at(trade_age: int, seen_age: int) -> dict:
        kept(tmp_path, US_OPEN - timedelta(seconds=seen_age),
             AAPL=(250.0, 249.0, US_OPEN - timedelta(seconds=trade_age)))
        (row,) = watch(tmp_path, US_OPEN, "AAPL")
        return row

    row = at(300, 15)
    assert (row["price"]["value"], row["price"]["age"], row["price"]["ring"]) == (250.0, "5m", 0.25)
    assert row["change"]["text"] == "+0.40%"
    for row in (at(300, 61), at(901, 15)):  # OpenD stopped confirming, or it's too old anyway
        assert (row["price"]["value"], row["price"]["stale"], row["change"]) == (None, True, None)


def test_watch_holds_twelve_names_and_no_banned_word(tmp_path):
    names = [f"A{k}" for k in range(14)]
    kept(tmp_path, US_OPEN, A0=(5.0, 5.0, US_OPEN), A1=(5.0, None, US_OPEN))
    doc = json.loads((tmp_path / moomoo.LAST).read_bytes())
    doc["rows"]["A0"]["name"] = "The Trade Desk"
    collectors.write_json(tmp_path / moomoo.LAST, doc)
    rows = watch(tmp_path, US_OPEN, *names)
    assert [r["symbol"] for r in rows] == names[:render.WATCH]
    assert (rows[0]["name"], rows[0]["change"]["text"], rows[1]["change"]) == ("", "0.00%", None)
    assert rows[2]["price"]["text"] == "no price source" and rows[2]["change"] is None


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
