"""moomoo daily bars against a fake quote context: no OpenD, no network."""

import json
import logging
from datetime import UTC, date, datetime, timedelta

import pandas as pd
import pytest

from powerhouse.clock import add_trading_days
from powerhouse.collectors import moomoo_history as history

NOW = datetime(2026, 12, 23, 14, tzinfo=UTC)  # Wednesday 09:00 in New York
LAST = "2026-12-22"


@pytest.fixture(autouse=True)
def fresh():
    history._rest.clear()
    history._said.clear()


def sessions(last: date, n: int) -> list[str]:
    """The n weekdays up to last: near enough to sessions for bars."""
    days, d = [], last
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d.isoformat())
        d -= timedelta(days=1)
    return days[::-1]


class Bars:
    """A quote context's history calls, as the SDK answers them: a DataFrame a page and the
    next page's key. calls holds (code, start, end) of each first page."""

    def __init__(self, days, left=100, page=1000, price=None, bad=()):
        self.days, self.left, self.page, self.bad = days, left, page, dict(bad)
        self.price = price or (lambda code, i: 100 + i * 0.1)
        self.seen, self.calls, self.quota, self.pages = set(), [], 0, 0
        self.raw = []  # the same of the unadjusted reads, whose prices are 5 higher
        self.unprinted = ()  # days they lack

    def get_history_kl_quota(self, get_detail=False):
        self.quota += 1
        return 0, (len(self.seen), self.left, [
            {"code": c, "name": "N/A", "request_time": "2026-12-22 10:00:00"} for c in self.seen])

    def request_history_kline(self, code, start=None, end=None, ktype=None, autype=None,
                              max_count=1000, page_req_key=None):
        assert ktype == "K_DAY" and autype in ("qfq", "None")
        paid = 0 if autype == "qfq" else 5
        if page_req_key is None:
            (self.raw if paid else self.calls).append((code, start, end))
        self.pages += 1
        if code in self.bad:
            return -1, self.bad[code], None
        if code not in self.seen:
            self.seen.add(code)
            self.left -= 1
        rows = [{"code": code, "name": "N/A", "time_key": f"{d} 00:00:00",
                 "open": self.price(code, i) - 0.5, "close": self.price(code, i),
                 "high": self.price(code, i) + 1 + paid, "low": self.price(code, i) - 1 + paid,
                 "pe_ratio": 0.0, "volume": 1000 + i}
                for i, d in enumerate(self.days) if start <= d <= end
                and not (paid and d in self.unprinted)]
        at = page_req_key or 0
        more = at + self.page < len(rows)
        return 0, pd.DataFrame(rows[at:at + self.page]), at + self.page if more else None


def fill(ctx, data, now=NOW) -> list[bool]:
    """Steps a minute apart until one stores nothing."""
    out = [history.step(ctx, data, now)]
    while out[-1]:
        now += timedelta(minutes=1)
        out.append(history.step(ctx, data, now))
    return out


def test_every_symbol_is_stored_spy_and_qqq_first_a_few_a_step(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "PER_STEP", 8)
    ctx = Bars(sessions(date(2026, 12, 23), 800), page=300)  # three pages a symbol
    assert history.step(ctx, tmp_path, NOW) is True
    assert [c for c, _, _ in ctx.calls][:2] == ["US.SPY", "US.QQQ"]
    assert len(ctx.calls) == history.PER_STEP
    assert history.ready(tmp_path, NOW) == {"ftd-detector"}  # SPY and QQQ are in
    assert history.arrived(tmp_path, NOW) is None  # more are on their way
    assert history.arrived(tmp_path, NOW + history.QUIET) == NOW  # none came: this is it
    assert fill(ctx, tmp_path)[-2:] == [True, False]
    assert [c for c, _, _ in ctx.calls] == [f"US.{s}" for s in history.SYMBOLS]
    assert history.ready(tmp_path, NOW) == set(history.NEEDS)
    assert history.arrived(tmp_path, NOW) is not None
    doc = json.loads((tmp_path / "cache/moomoo/daily/SPY.json").read_text(encoding="utf-8"))
    assert set(doc) == {"symbol", "ts", "bars"} and doc["symbol"] == "SPY"
    days = [b["date"] for b in doc["bars"]]
    assert days == sorted(set(days)) and len(days) == history.KEEP
    assert days[-1] == LAST  # today's session is open: its bar isn't one yet
    assert set(doc["bars"][-1]) == {"date", "open", "high", "low", "close", "volume"}


def test_stored_days_are_never_asked_again_only_the_new_one_after_the_close(tmp_path):
    ctx = Bars(sessions(date(2026, 12, 23), 800))
    fill(ctx, tmp_path)
    ctx.calls.clear()
    ctx.quota = 0
    for hours in (1, 7, 7.5):  # 10:00, 16:00 and 16:30 in New York
        assert history.step(ctx, tmp_path, NOW + timedelta(hours=hours)) is False
    assert (ctx.calls, ctx.quota) == ([], 0)
    assert history.step(ctx, tmp_path, NOW + timedelta(hours=8)) is True  # 17:00
    assert ctx.calls[0] == ("US.SPY", LAST, "2026-12-23")  # one stored day, to compare
    bars = history.read(tmp_path, "SPY")["bars"]
    assert [b["date"] for b in bars[-2:]] == [LAST, "2026-12-23"] and len(bars) == history.KEEP


def test_a_dividend_that_moved_the_adjusted_past_reads_the_whole_range_again(tmp_path):
    days = sessions(date(2026, 12, 23), 800)
    fill(Bars(days), tmp_path)
    paid = Bars(days, price=lambda code, i: (100 + i * 0.1) * 0.997)
    history.step(paid, tmp_path, NOW + timedelta(hours=8))
    whole = (date(2026, 12, 23) - timedelta(days=history.KEEP * 3 // 2)).isoformat()
    assert [c[1] for c in paid.calls[:2]] == [LAST, whole]
    bars = history.read(tmp_path, "SPY")["bars"]
    assert len(bars) == history.KEEP and all(b["close"] == pytest.approx(
        (100 + days.index(b["date"]) * 0.1) * 0.997) for b in bars)


def test_a_plans_symbol_keeps_the_prices_that_printed(tmp_path):
    days = sessions(date(2026, 12, 23), 800)
    bars = lambda: history.read(tmp_path, "SPY")["bars"]  # noqa: E731
    right = lambda: all(b["printed"] == pytest.approx([b["high"] + 5, b["low"] + 5])  # noqa: E731
                        for b in bars())
    ctx = Bars(days)
    fill(ctx, tmp_path)
    assert ctx.raw == [] and "printed" not in bars()[-1]
    at = NOW + timedelta(minutes=9)  # SPY gets a plan: its whole range is read again, once
    assert history.step(ctx, tmp_path, at, ["SPY"]) is True and len(bars()) == history.KEEP
    assert [c for c, *_ in ctx.raw] == ["US.SPY"] and right()
    assert history.step(ctx, tmp_path, at + timedelta(minutes=1), ["SPY"]) is False
    assert history.step(ctx, tmp_path, NOW + timedelta(hours=8), ["SPY"]) is True
    assert ctx.raw[-1] == ("US.SPY", LAST, "2026-12-23") and right()  # then only the new day
    paid = Bars(sessions(date(2026, 12, 24), 801), price=lambda code, i: 90 + i * 0.1)
    history.step(paid, tmp_path, NOW + timedelta(hours=32))  # the plan ended, its page stays
    assert len(paid.raw) == 1 and right() and len(bars()) == history.KEEP


def test_printed_prices_that_came_in_part_are_asked_again_once_an_hour(tmp_path):
    ctx = Bars(sessions(date(2026, 12, 23), 800))
    ctx.unprinted = ctx.days[-20:]
    lacks = lambda: sum("printed" not in b for b in history.read(  # noqa: E731
        tmp_path, "NVDA")["bars"])

    def half_an_hour(at: datetime) -> None:
        for m in range(30):
            history.step(ctx, tmp_path, at + timedelta(minutes=m), ["NVDA"])

    half_an_hour(NOW)
    assert lacks() == 19 and len(ctx.raw) == 1  # to the 22nd
    ctx.unprinted = ()
    half_an_hour(NOW + timedelta(minutes=61))
    assert lacks() == 0 and len(ctx.raw) == 2


def test_a_used_up_quota_stops_with_one_line_and_what_was_asked_stays_free(tmp_path, caplog):
    ctx = Bars(sessions(date(2026, 12, 23), 800), left=3)
    with caplog.at_level(logging.WARNING):
        fill(ctx, tmp_path)
        history.step(ctx, tmp_path, NOW + timedelta(minutes=9))
    assert [c for c, _, _ in ctx.calls] == ["US.SPY", "US.QQQ", "US.RSP"]
    assert [r.getMessage() for r in caplog.records] == [
        "moomoo history: 7-day quota low on 2026-12-22: 32 of 35 symbols wait"]
    assert history.ready(tmp_path, NOW) == {"ftd-detector"}
    ctx.calls.clear()  # the next session's bar of a symbol already asked needs no quota
    assert history.step(ctx, tmp_path, NOW + timedelta(hours=8)) is True
    assert [c for c, _, _ in ctx.calls] == ["US.SPY", "US.QQQ", "US.RSP"]


def test_a_refused_symbol_rests_and_the_others_go_on(tmp_path, caplog):
    ctx = Bars(sessions(date(2026, 12, 23), 800), bad={"US.QQQ": "Unknown stock"})
    history.step(ctx, tmp_path, NOW)
    assert [c for c, _, _ in ctx.calls] == ["US.SPY", "US.QQQ"]
    history.step(ctx, tmp_path, NOW + timedelta(minutes=1))
    assert ctx.calls[2][0] == "US.RSP" and history.read(tmp_path, "QQQ") is None
    ctx.calls.clear()
    history.step(ctx, tmp_path, NOW + history.REST)
    assert ctx.calls[0][0] == "US.QQQ"
    assert caplog.text.count("QQQ: Unknown stock") == 1


def test_a_broken_answer_rests_its_symbol_and_too_many_calls_rest_none(tmp_path):
    class Odd(Bars):
        busy = True

        def request_history_kline(self, code, **k):
            ret, data, page = super().request_history_kline(code, **k)
            if code == "US.QQQ":
                return ret, data.drop(columns="close"), page
            if code == "US.RSP" and self.busy:
                self.busy = False
                return -1, "Get historical K-line failed due to high frequency", None
            return ret, data, page

    ctx = Odd(sessions(date(2026, 12, 23), 800))
    for k in range(3):
        history.step(ctx, tmp_path, NOW + timedelta(minutes=k))
    asked = [c for c, _, _ in ctx.calls]
    assert asked[:4] == ["US.SPY", "US.QQQ", "US.RSP", "US.RSP"]
    assert len(asked) == len(history.SYMBOLS) + 1 and history.read(tmp_path, "QQQ") is None


def test_a_day_without_a_price_is_missing_and_a_dead_symbol_is_no_arrival(tmp_path):
    days = sessions(date(2026, 12, 22), 800)
    late = Bars(days, price=lambda code, i: float("nan") if (code, i) == (
        "US.BOTZ", len(days) - 1) else 100 + i * 0.1)
    fill(late, tmp_path)
    assert history.read(tmp_path, "BOTZ")["bars"][-1]["date"] == "2026-12-21"
    assert history.arrived(tmp_path, NOW) is None
    for hours in (1, 2, 3):  # asked again each hour, with no new bar
        at = NOW + timedelta(hours=hours)
        assert history.step(late, tmp_path, at) is False
        assert history.read(tmp_path, "BOTZ")["ts"] == at.isoformat()
        assert history.arrived(tmp_path, at) == NOW


def test_the_plans_names_come_after_the_markets_each_by_its_own_exchange(tmp_path):
    ctx = Bars(sessions(date(2026, 12, 23), 260))
    now = datetime(2026, 12, 23, 9, 30, tzinfo=UTC)  # Hong Kong closed at 16:00, New York not open
    history.step(ctx, tmp_path, now, ["NVDA", "HK.00700", "SPY"])
    asked = [c for c, *_ in ctx.calls]
    assert asked == [*(f"US.{s}" for s in history.SYMBOLS), "US.NVDA", "HK.00700"]
    assert history.read(tmp_path, "NVDA")["bars"][-1]["date"] == LAST
    assert history.read(tmp_path, "HK.00700")["bars"][-1]["date"] == "2026-12-23"
    ctx.calls.clear()
    assert not history.step(ctx, tmp_path, now + timedelta(hours=2), ["NVDA", "HK.00700"])
    assert ctx.calls == []


def test_the_watchlist_never_takes_the_quota_kept_for_plans(tmp_path):
    days = sessions(date(2026, 12, 23), 260)
    ctx = Bars(days, left=len(history.SYMBOLS) + history.KEPT + 2)
    watch = [f"W{i}" for i in range(9)]
    fill_with = lambda at, **own: [history.step(ctx, tmp_path, at + timedelta(minutes=k), **own)  # noqa: E731
                                   for k in range(3)]
    fill_with(NOW, watch=watch)
    asked = {c for c, *_ in ctx.calls}
    assert {f"US.{s}" for s in history.SYMBOLS} < asked and ctx.left == history.KEPT
    assert asked & {f"US.{w}" for w in watch} == {"US.W0", "US.W1"}
    fill_with(NOW + timedelta(minutes=5), plans=["NVDA"], watch=watch)
    assert "US.NVDA" in {c for c, *_ in ctx.calls} and ctx.left == history.KEPT - 1


def test_opend_down_asks_nothing(tmp_path):
    class Down(Bars):
        def get_history_kl_quota(self, get_detail=False):
            return -1, "Connect timeout"

    ctx = Down([])
    assert history.step(ctx, tmp_path, NOW) is False and ctx.calls == []
    assert history.ready(tmp_path, NOW) == set() and history.arrived(tmp_path, NOW) is None


def test_a_session_counts_an_hour_after_its_close():
    at = lambda *a: history.session(datetime(*a, tzinfo=UTC)).isoformat()  # noqa: E731
    assert at(2026, 12, 23, 21, 59) == LAST and at(2026, 12, 23, 22) == "2026-12-23"
    assert at(2026, 12, 24, 19) == "2026-12-24"  # a half day closes at 13:00
    assert at(2026, 12, 25, 22) == at(2026, 12, 27, 22) == "2026-12-24"  # Christmas, Sunday
    assert add_trading_days(date(2026, 12, 25), 1) == date(2026, 12, 28)
