"""moomoo against a fake quote context: no OpenD, no network."""

import asyncio
import contextlib
import json
import logging
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest
import yaml

from powerhouse import __main__ as core
from powerhouse import collectors
from powerhouse.collectors import finnhub, moomoo, moomoo_history, moomoo_lists, moomoo_quota
from powerhouse.feeds import load_feeds
from powerhouse.health import Health
from powerhouse.journal import Journal
from powerhouse.tape import Tape

HK = {"code": "HK.00700", "update_time": "2026-12-14 10:00:00", "last_price": 412.4,
      "pe_ratio": float("nan")}
US = {"code": "US.AAPL", "update_time": "2026-12-11 15:59:59.500", "last_price": 251.0,
      "pe_ratio": 31.2}


class Fake:
    """A quote context: answers per market, (0, rows) or (-1, text); a code in `bad` fails
    any call that asks for it, as OpenD does. Counts calls. sub and history are the quota
    answers, as the SDK returns them; quota_calls counts those. state is get_global_state's.
    lists is {group: rows, or an error text}, or an error text for the groups themselves;
    calendar(market, begin, end) gives the earnings rows, or an error text."""

    def __init__(self, answers, bad=None, sub=None, history=None, state=None, lists=None,
                 calendar=None):
        self.answers, self.bad, self.calls, self.closed = answers, bad or {}, [], False
        self.sub = sub or (0, {"total_used": 0, "own_used": 0, "remain": 300,
                               "sub_list": {}})
        self.history = history or (0, (1, 99, [{"code": "HK.00700", "name": "N/A",
                                                "request_time": "2026-12-14 10:00:00"}]))
        self.quota_calls = []
        self.state = state or (0, {"qot_logined": True})
        self.lists, self.asked = lists if lists is not None else {}, []
        self.calendar, self.weeks = calendar or (lambda *a: []), []

    def get_user_security_group(self):
        if isinstance(self.lists, str):
            return -1, self.lists
        return 0, pd.DataFrame([{"group_name": n, "group_type": "SYSTEM"} for n in self.lists],
                               columns=["group_name", "group_type"])

    def get_user_security(self, group_name):
        self.asked.append(group_name)
        rows = self.lists[group_name]
        return (-1, rows) if isinstance(rows, str) else (0, pd.DataFrame(
            rows, columns=["code", "name", "stock_type", "delisting"]))

    def get_earnings_calendar(self, market, begin_date=None, end_date=None):
        self.weeks.append((market, begin_date, end_date))
        rows = self.calendar(market, begin_date, end_date)
        return (-1, rows) if isinstance(rows, str) else (0, pd.DataFrame(
            rows, columns=["security", "earnings_date"]))

    def get_global_state(self):
        return self.state

    def query_subscription(self, is_all_conn=True):
        self.quota_calls.append("query_subscription")
        return self.sub

    def get_history_kl_quota(self, get_detail=False):
        self.quota_calls.append("get_history_kl_quota")
        return self.history

    def get_market_snapshot(self, codes):
        self.calls.append(codes)
        if wrong := [c for c in codes if c in self.bad]:
            return -1, self.bad[wrong[0]]
        ret, rows = self.answers.get(codes[0][:2], (0, []))
        return ret, pd.DataFrame([r for r in rows if r["code"] in codes]) if ret == 0 else rows

    def close(self):
        self.closed = True


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def tape_rows(data_dir: Path) -> list[dict]:
    files = sorted((data_dir / "tape" / "moomoo").glob("*.jsonl"))
    return [json.loads(line) for p in files for line in p.read_text(encoding="utf-8").splitlines()]


def poll(tmp_path, monkeypatch, fake, watch, calls=1, always=(), history=None):
    """Runs the collector until it made `calls` snapshot calls; returns its Health. history
    stands in for the daily bars' step."""
    monkeypatch.setattr(moomoo, "ALWAYS", always)
    monkeypatch.setattr(moomoo, "_history", history or (lambda *a: None))
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(moomoo, "CONTEXT", lambda *a: fake)
    monkeypatch.setattr(moomoo, "POLL_S", 0.01)
    (tmp_path / "watchlist.yaml").write_text(yaml.safe_dump(watch), encoding="utf-8")
    cfg = load_feeds()["moomoo"]
    health = Health(tmp_path, {"moomoo": cfg["cadence"]},
                    now=Clock(datetime(2026, 12, 14, 15, tzinfo=UTC)))

    async def go():
        tape, stop = Tape(tmp_path, {"moomoo": cfg["licence"]}), asyncio.Event()
        task = asyncio.create_task(moomoo.run(None, tape, health, cfg, stop))
        async with asyncio.timeout(5):
            while len(fake.calls) < calls:
                await asyncio.sleep(0.005)
        stop.set()
        await task
        tape.close()

    asyncio.run(go())
    assert fake.closed
    return health


def test_snapshots_become_tape_records_in_utc(tmp_path, monkeypatch):
    fake = Fake({"HK": (0, [HK]), "US": (0, [US])})
    health = poll(tmp_path, monkeypatch, fake, ["HK.00700", "AAPL", "BTC-USD"], calls=4)
    assert sorted(fake.calls[:2]) == [["HK.00700"], ["US.AAPL"]]  # no crypto pair asked
    got = {r["symbol"]: r for r in tape_rows(tmp_path)}  # unchanged rows are taped once
    assert len(tape_rows(tmp_path)) == 2
    hk, us = got["HK.00700"], got["AAPL"]
    assert (hk["source"], hk["feed"]) == ("moomoo", "snapshot")
    assert hk["source_ts"] == "2026-12-14T02:00:00+00:00"  # Hong Kong, UTC+8
    assert us["source_ts"] == "2026-12-11T20:59:59.500000+00:00"  # New York, EST
    assert set(hk["payload"]) == set(moomoo.KEEP) and us["payload"]["code"] == "US.AAPL"
    assert us["payload"]["last_price"] == 251.0
    assert hk["no_train"] and hk["purge_on_cancel"]
    assert "moomoo" in health.last


def test_a_market_without_quote_right_stops_only_that_market(tmp_path, monkeypatch, caplog):
    fake = Fake({"HK": (-1, "No right to get the quote"), "US": (0, [US])})
    with caplog.at_level(logging.WARNING):
        health = poll(tmp_path, monkeypatch, fake, ["HK.00700", "AAPL"], calls=4)
    assert [c for c in fake.calls if c[0].startswith("HK.")] == [["HK.00700"]]  # asked once
    assert [r["symbol"] for r in tape_rows(tmp_path)] == ["AAPL"]
    assert "moomoo" in health.last
    assert sum("off until restart" in r.message for r in caplog.records) == 1


def test_one_rejected_code_costs_only_itself(tmp_path, monkeypatch, caplog):
    fake = Fake({"HK": (0, [HK]), "US": (0, [US])}, bad={"HK.99999": "Unknown stock"})
    with caplog.at_level(logging.WARNING):
        poll(tmp_path, monkeypatch, fake, ["HK.00700", "HK.99999", "AAPL"], calls=6)
    hk = [c for c in fake.calls if c[0].startswith("HK.")]
    assert hk[:4] == [["HK.00700", "HK.99999"], ["HK.00700"], ["HK.99999"], ["HK.00700"]]
    assert sorted(r["symbol"] for r in tape_rows(tmp_path)) == ["AAPL", "HK.00700"]
    named = [r.message for r in caplog.records if "HK.99999" in r.message]
    assert named == ["moomoo HK.99999 skipped until restart: Unknown stock"]


def test_opend_down_is_not_asked_one_code_at_a_time(tmp_path, monkeypatch):
    fake = Fake({"HK": (-1, "Connect timeout")})
    poll(tmp_path, monkeypatch, fake, ["HK.00700", "HK.00005"], calls=2)
    assert fake.calls[:2] == [["HK.00700", "HK.00005"]] * 2


def test_a_repeating_unexplained_error_is_not_split_again(tmp_path, monkeypatch):
    fake = Fake({"HK": (-1, "Unknown error")})  # no code answers alone either
    poll(tmp_path, monkeypatch, fake, ["HK.00700", "HK.00005"], calls=4)
    pair = ["HK.00700", "HK.00005"]
    assert fake.calls[:4] == [pair, ["HK.00700"], ["HK.00005"], pair]


def test_no_quote_right_anywhere_fails_the_feed(tmp_path, monkeypatch):
    fake = Fake({"HK": (-1, "No right to get the quote")})
    health = poll(tmp_path, monkeypatch, fake, ["HK.00700"])
    assert "moomoo" in health.blind


def test_unreachable_opend_never_beats_and_logs_once(tmp_path, monkeypatch, caplog):
    fake = Fake({"US": (-1, "Connect timeout")})
    with caplog.at_level(logging.WARNING):
        health = poll(tmp_path, monkeypatch, fake, ["AAPL"], calls=3)
    assert "moomoo" not in health.last and "moomoo" not in health.blind  # the cadence decides
    assert tape_rows(tmp_path) == []
    assert sum("Connect timeout" in r.message for r in caplog.records) == 1


def row(code: str, price: float, prev: float | None = None, name: str = "") -> dict:
    return {"code": code, "update_time": "2026-12-14 09:40:00", "last_price": price,
            "prev_close_price": prev, "name": name}


def test_with_no_list_and_no_plan_the_market_itself_is_polled(tmp_path, monkeypatch):
    fake = Fake({"US": (0, [row("US.SPY", 690.5, 688.0, "SPDR S&P 500"), row("US.QQQ", 0)])})
    health = poll(tmp_path, monkeypatch, fake, [], calls=2, always=("SPY", "QQQ"))
    assert fake.calls[0] == ["US.SPY", "US.QQQ"] and "moomoo" in health.last
    assert [r["symbol"] for r in tape_rows(tmp_path)] == ["SPY"]  # no price: not a record
    doc = json.loads((tmp_path / moomoo.LAST).read_bytes())
    assert doc["refused"] == [] and set(doc["rows"]) == {"SPY"}
    kept = doc["rows"]["SPY"]
    assert (kept["price"], kept["prev_close"], kept["ts"], kept["name"]) == (
        690.5, 688.0, "2026-12-14T14:40:00+00:00", "SPDR S&P 500")
    assert kept["seen"] > kept["ts"]  # when OpenD last gave it, changed or not


def test_a_plans_symbol_is_polled_first_and_always(tmp_path, monkeypatch):
    (tmp_path / "plans.yaml").write_text(
        "- {id: P-1, symbol: HK.00005, entry: 90, stop: 80}\n"
        "- {id: P-2, symbol: NVDA, entry: 140, stop: 130}\n")
    with contextlib.closing(Journal(tmp_path)) as j:
        j.sync_plans()
    fake = Fake({})
    poll(tmp_path, monkeypatch, fake, ["AAPL", "NVDA"], calls=2, always=("SPY",))
    assert fake.calls[:2] == [["HK.00005"], ["US.NVDA", "US.SPY", "US.AAPL"]]


def stock(code: str, kind: str = "STOCK", delisting=False) -> dict:
    return {"code": code, "name": f"{code} name", "stock_type": kind, "delisting": delisting}


def symbols(data: Path) -> list[str]:
    return [r["symbol"] for r in collectors.moomoo_list(data)]


def test_the_owners_moomoo_lists_become_the_watchlist_when_the_file_is_empty(
        tmp_path, monkeypatch):
    rows = [stock("HK.00700"), stock("US.AAPL"), stock("US.SPY", "ETF"), stock("US.AAPL"),
            stock("US.BRK.B"), stock("US..DJI", "IDX"), stock("SH.600519"),
            stock("US.AAPL261218C250000", "DRVT"), stock("HK.12345", "WARRANT"),
            stock("US.GONE", delisting=True)]
    fake = Fake({"HK": (0, [HK]), "US": (0, [US])}, lists={"Starred": [], "All": rows})
    poll(tmp_path, monkeypatch, fake, [], calls=4)
    assert fake.asked == ["All"]  # it holds every list: one call
    assert symbols(tmp_path) == ["HK.00700", "AAPL", "SPY", "BRK.B"]
    assert fake.calls[:2] == [["HK.00700"], ["US.AAPL", "US.SPY", "US.BRK.B"]]
    assert collectors.watched(tmp_path) == (["HK.00700", "AAPL", "SPY", "BRK.B"], "moomoo")
    for text in ("", "# only a comment\n", "[]\n"):
        (tmp_path / "watchlist.yaml").write_text(text)
        assert collectors.watched(tmp_path)[1] == "moomoo"
    (tmp_path / "watchlist.yaml").write_text("- MSFT\n")  # the owner's file wins
    assert collectors.watched(tmp_path) == (["MSFT"], "watchlist.yaml")
    (tmp_path / "watchlist.yaml").write_text("- [MSFT\n")  # half saved: not the other list
    assert collectors.watched(tmp_path) == ([], "watchlist.yaml")


def test_only_the_first_names_of_a_long_moomoo_list_are_followed(tmp_path):
    fake = Fake({}, lists={"All": [stock(f"US.A{k}") for k in range(80)]})
    moomoo_lists.refresh(fake, tmp_path, datetime(2026, 12, 14, tzinfo=UTC), [])
    assert len(symbols(tmp_path)) == 80
    assert collectors.watchlist(tmp_path) == [f"A{k}" for k in range(collectors.MOOMOO_NAMES)]


def test_a_refused_list_keeps_the_last_one_and_an_empty_one_counts(tmp_path):
    now = datetime(2026, 12, 14, tzinfo=UTC)
    moomoo_lists.refresh(Fake({}, lists={"All": [stock("US.AAPL")]}), tmp_path, now, [])
    for lists in ("no answer", {"All": "failed due to high frequency"}, {"All": "not supported"}):
        with pytest.raises(moomoo_lists.Refused):
            moomoo_lists.refresh(Fake({}, lists=lists), tmp_path, now, [])
        assert symbols(tmp_path) == ["AAPL"]
    moomoo_lists.refresh(Fake({}, lists={"All": []}), tmp_path, now, [])  # the owner cleared it
    assert symbols(tmp_path) == [] and collectors.watched(tmp_path) == ([], None)


def test_many_groups_are_asked_a_few_a_step_and_a_refused_one_is_not_empty(tmp_path):
    """No group holds them all: OpenD takes 10 calls in 30 s, and refuses the 11th."""
    now, todo = datetime(2026, 12, 14, tzinfo=UTC), []
    lists = {f"G{k}": [stock(f"US.G{k}"), stock("US.AAPL")] for k in range(17)}
    lists |= {"Shared": "not supported", "Last": []}
    fake = Fake({}, lists=lists)

    def step() -> int:
        fake.asked.clear()
        moomoo_lists.refresh(fake, tmp_path, now, todo)
        return len(fake.asked)

    def names() -> dict:
        return {g["name"]: g["symbols"] and [r["symbol"] for r in g["symbols"]]
                for g in collectors.moomoo_list(tmp_path, "groups")}

    assert [step(), step(), step()] == [9, 9, 1] and todo == []
    assert symbols(tmp_path)[:3] == ["G0", "AAPL", "G1"] and len(symbols(tmp_path)) == 18
    assert list(names()) == list(lists) and names()["Shared"] is None and names()["Last"] == []

    lists |= {"G1": "failed due to high frequency", "G2": [], "G3": "not supported"}
    assert step() == 2 and todo[0] == "G1"  # refused as too many calls: the same one next
    assert "G1" in symbols(tmp_path) and "G2" in symbols(tmp_path)
    lists["G1"] = [stock("US.NEW")]
    assert [step(), step()] == [9, 9] and todo == []
    assert (names()["G1"], names()["G2"], names()["G3"]) == (["NEW"], [], ["G3", "AAPL"])
    lists.pop("G4")
    step()
    assert "G4" not in names()  # a list the owner removed


def test_the_collector_reads_a_long_round_a_pass_at_a_time_and_goes_on_polling(
        tmp_path, monkeypatch):
    fake = Fake({"US": (0, [US])}, lists={f"G{k}": [stock(f"US.G{k}")] for k in range(20)})
    poll(tmp_path, monkeypatch, fake, [], calls=5, always=("AAPL",))
    assert fake.asked == [f"G{k}" for k in range(20)]  # each once: the round is done
    assert [len(c) for c in fake.calls[:4]] == [10, 19, 21, 21]  # AAPL and what is read so far


def test_earnings_dates_come_a_week_at_a_time_for_thirty_days(tmp_path):
    def calendar(market, begin, end):
        return [{"security": "US.AAPL", "earnings_date": "2026-12-22"},
                {"security": "US.NONE", "earnings_date": "N/A"}] if begin == "2026-12-21" else []

    fake = Fake({}, calendar=calendar)
    now = datetime(2026, 12, 15, 3, tzinfo=UTC)  # still Monday the 14th in New York
    moomoo_lists.earnings(fake, tmp_path, "US", moomoo.ZONES["US"], now)
    moomoo_lists.earnings(fake, tmp_path, "HK", moomoo.ZONES["HK"], now)
    assert fake.weeks[:5] == [("US", "2026-12-14", "2026-12-20"), ("US", "2026-12-21", "2026-12-27"),
                              ("US", "2026-12-28", "2027-01-03"), ("US", "2027-01-04", "2027-01-10"),
                              ("US", "2027-01-11", "2027-01-13")]
    assert fake.weeks[5] == ("HK", "2026-12-15", "2026-12-21") and len(fake.weeks) == 10
    doc = json.loads((tmp_path / moomoo_lists.EARNINGS).read_bytes())
    assert doc["US"]["dates"] == {"AAPL": "2026-12-22"} and doc["US"]["whole"] is True
    assert doc["US"]["undated"] == ["NONE"]  # listed without its day: not "no report"
    assert set(doc) == {"US", "HK"}
    fake = Fake({}, calendar=lambda *a: [{"security": "US.X", "earnings_date": "N/A"}] * 100)
    moomoo_lists.earnings(fake, tmp_path, "US", moomoo.ZONES["US"], now)  # a full page: cut?
    assert json.loads((tmp_path / moomoo_lists.EARNINGS).read_bytes())["US"]["whole"] is False
    with pytest.raises(moomoo_lists.Refused):
        moomoo_lists.earnings(Fake({}, calendar=lambda *a: "too frequent"), tmp_path, "US",
                              moomoo.ZONES["US"], now)


def test_a_broken_extra_never_stops_the_prices(tmp_path, monkeypatch, caplog):
    def broken(*a):
        raise RuntimeError("history broke")

    monkeypatch.setattr(moomoo, "HISTORY_S", 0.0)
    fake = Fake({"US": (0, [US])}, lists="no lists", calendar=lambda *a: "no calendar")
    with caplog.at_level(logging.WARNING):
        health = poll(tmp_path, monkeypatch, fake, ["AAPL"], calls=5, history=broken)
    assert "moomoo" in health.last and len(tape_rows(tmp_path)) == 1
    for text in ("history broke", "no lists"):
        assert sum(text in r.message for r in caplog.records) == 1  # logged once
    assert len(fake.weeks) == 2  # each market once: the next try is an hour away


def test_a_daily_bar_step_runs_at_most_once_a_minute(tmp_path, monkeypatch):
    steps = []
    monkeypatch.setattr(moomoo_history, "step", lambda *a: steps.append(a))
    fake = Fake({"US": (0, [US])})
    poll(tmp_path, monkeypatch, fake, ["AAPL"], calls=5, history=moomoo._history)
    [(ctx, data, now, plans, watch)] = steps
    assert ctx is fake and data == tmp_path and now.tzinfo is UTC
    assert (plans, watch) == ([], ["AAPL"])


def test_signing_in_starts_everything_afresh(tmp_path, monkeypatch):
    """Signed out, OpenD refuses quotes with a text that reads like a missing right."""
    monkeypatch.setattr(moomoo_quota, "STATE_S", 0.0)

    class SignsIn(Fake):
        def get_global_state(self):
            return 0, {"qot_logined": len(self.calls) >= 3}

        def get_market_snapshot(self, codes):
            if len(self.calls) < 3:
                self.calls.append(codes)
                return -1, "No permission: not signed in"
            return super().get_market_snapshot(codes)

    fake = SignsIn({"US": (0, [US])}, lists={"All": [stock("US.AAPL")]})
    health = poll(tmp_path, monkeypatch, fake, [], calls=5, always=("SPY",))
    assert fake.calls[0] == ["US.SPY"] and fake.asked == ["All"]  # no list while signed out
    assert fake.calls[3] == ["US.SPY", "US.AAPL"]  # asked again at once, with the list
    assert "moomoo" in health.last and "moomoo" not in health.blind
    assert health.fix["moomoo"] == moomoo.FIX["up"]


def test_signed_out_a_moment_ago_is_not_a_missing_right(tmp_path, monkeypatch):
    """OpenD's state is read once a minute: the refusal can come first."""
    class SignsOut(Fake):
        def get_global_state(self):
            return 0, {"qot_logined": not self.calls}

        def get_market_snapshot(self, codes):
            self.calls.append(codes)
            return -1, "No permission: not signed in"

    fake = SignsOut({})
    health = poll(tmp_path, monkeypatch, fake, ["AAPL"], calls=3)
    assert "moomoo" not in health.blind and len(fake.calls) >= 3  # still asked


def test_one_row_without_a_time_costs_no_other_and_a_failed_report_ends_nothing(
        tmp_path, monkeypatch):
    odd = {**US, "code": "US.ODD", "update_time": "N/A"}
    poll(tmp_path, monkeypatch, Fake({"US": (0, [odd, US])}), ["ODD", "AAPL"], calls=2)
    assert set(json.loads((tmp_path / moomoo.LAST).read_bytes())["rows"]) == {"AAPL"}

    def locked(*a):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(Health, "_queue_p0", locked)
    fake = Fake({"HK": (-1, "No right to get the quote"), "US": (0, [US])})
    health = poll(tmp_path, monkeypatch, fake, ["HK.00700"])  # it ends with the test, not before
    assert "moomoo" in health.blind


def test_earnings_dates_are_read_once_a_day_of_their_market(tmp_path, monkeypatch):
    class Clocked(datetime):
        t = datetime(2026, 12, 14, 15, tzinfo=UTC)

        @classmethod
        def now(cls, tz=None):
            return cls.t.astimezone(tz)

    monkeypatch.setattr(moomoo, "datetime", Clocked)

    class Sleeps(Fake):
        def get_market_snapshot(self, codes):
            if len(self.calls) == 5:  # the lid was shut for a day: no timer ran
                self.read = len(self.weeks)
                Clocked.t = datetime(2026, 12, 15, 15, tzinfo=UTC)
            return super().get_market_snapshot(codes)

    fake = Sleeps({"US": (0, [US])})
    poll(tmp_path, monkeypatch, fake, ["AAPL"], calls=10)
    assert fake.read == 10 and len(fake.weeks) == 20  # both markets, five weeks each, a day
    assert json.loads((tmp_path / moomoo_lists.EARNINGS).read_bytes())["US"]["from"] == "2026-12-15"


def test_the_feed_starts_only_with_a_grant(tmp_path, monkeypatch, caplog):
    monkeypatch.delenv("PH_FEEDS", raising=False)
    with caplog.at_level(logging.INFO):
        assert "moomoo" not in core.pick_feeds(tmp_path)  # no exceptions.yaml
    assert "moomoo off: no exception granted" in caplog.text
    (tmp_path / "exceptions.yaml").write_text("")
    assert "moomoo" not in core.pick_feeds(tmp_path)
    (tmp_path / "exceptions.yaml").write_text("other: {granted: '2026-12-14T00:00:00Z'}\n")
    assert "moomoo" not in core.pick_feeds(tmp_path)
    monkeypatch.setenv("PH_FEEDS", "moomoo,halts")  # naming it doesn't bypass the grant
    assert list(core.pick_feeds(tmp_path)) == ["halts"]
    (tmp_path / "exceptions.yaml").write_text("moomoo: {granted: '2026-12-14T00:00:00Z'}\n")
    assert list(core.pick_feeds(tmp_path)) == ["moomoo", "halts"]
    monkeypatch.delenv("PH_FEEDS")
    assert "moomoo" in core.pick_feeds(tmp_path) and "finnhub" in core.pick_feeds(tmp_path)


def test_finnhub_never_subscribes_hk_symbols(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    (tmp_path / "watchlist.yaml").write_text("[HK.00700, AAPL]", encoding="utf-8")
    sent = []

    class Ws:
        async def send_json(self, m):
            sent.append(m)

    assert asyncio.run(finnhub._sync(Ws(), [])) == ["AAPL"]
    assert sent == [{"type": "subscribe", "symbol": "AAPL"}]


def test_the_sdk_logs_under_the_data_dir_and_never_to_the_console(tmp_path, monkeypatch, capfd):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(moomoo, "PORT", 1)  # nothing listens: it only retries in the background
    before, out = set(threading.enumerate()), []
    t = threading.Thread(target=lambda: out.append(moomoo._open(tmp_path / "data", "127.0.0.1")))
    t.start()
    t.join()
    time.sleep(3)  # its reconnect warnings come about every 3 s
    out[0].close()
    assert capfd.readouterr() == ("", "")  # stdout isn't redacted; stderr is phd.log
    from futu import SysConfig

    assert SysConfig.get_all_thread_daemon()
    assert all(t.daemon for t in set(threading.enumerate()) - before)  # none holds up the exit
    assert list((tmp_path / "data" / "work" / "moomoo").rglob("*.log"))
    assert not home.exists()
