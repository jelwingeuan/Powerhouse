"""Entries and exits: plan events, fills, derived positions and R, MAE/MFE at close, the
end-of-day sheet, and the write routes on the loopback API."""

import contextlib
import sqlite3
from datetime import UTC, date, datetime, timedelta

import pytest
from test_api import APP, writes

from powerhouse import entries, render
from powerhouse.clock import end_of_day
from powerhouse.journal import Journal
from powerhouse.tape import Tape

MON = datetime(2026, 11, 30, 14, 0, tzinfo=UTC)  # 09:00 New York, before the open
NVDA = "{id: P-12, symbol: NVDA, entry: [140, 141], stop: 137, target: 150}"
SHORT = "{id: P-14, symbol: TSLA, entry: [250, 252], stop: 258, target: 230}"
BTC = "{id: P-11, symbol: BTC-USD, entry: [95000, 96000], stop: 93000}"


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def j(tmp_path):
    clock = Clock(MON)
    j = Journal(tmp_path, now=clock)
    j.clock = clock
    (tmp_path / "plans.yaml").write_text(f"- {NVDA}\n- {SHORT}\n- {BTC}\n")
    j.sync_plans()
    yield j
    j.close()


def at(h, m=0, day=MON.date()) -> str:
    """An ISO time in New York on day."""
    return datetime(day.year, day.month, day.day, h, m,
                    tzinfo=render.NEW_YORK).isoformat()


def fill(j, plan, kind, qty, price, ts, side="LONG", fees=None, now=None):
    j.clock.t = now or datetime(2026, 12, 4, 22, tzinfo=UTC)
    body = {"kind": kind, "side": side, "qty": qty, "price": price, "ts": ts}
    if fees is not None:
        body["fees"] = fees
    return entries.took_it(j, plan, body)


def q(j):
    return lambda sql, args=(): j.db.execute(sql, args).fetchall()


def test_the_new_journal_tables_are_append_only(j):
    entries.copy(j, "P-12", {})
    fill(j, "P-12", "entry", 10, 140.5, at(10))
    fill(j, "P-12", "exit", 10, 145, at(15))
    entries.eod(j, {"day": "2026-12-04", "what": "held to the plan"})
    for t in ("plan_events", "fills", "excursions", "eod_answers"):
        assert j.db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] >= 1, t
        for sql in (f"UPDATE {t} SET ts = 'x'", f"DELETE FROM {t}",
                    f"INSERT OR REPLACE INTO {t} SELECT * FROM {t} WHERE id = 1"):
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                j.db.execute(sql)


def test_r_uses_the_stop_of_the_plan_version_in_force_at_entry(j, tmp_path):
    # Scale in at 140 and 141, out at 146 and 147, fees 2: avg 140.5, 1R 3.5 a share.
    fill(j, "P-12", "entry", 10, 140, at(10), fees=1)
    fill(j, "P-12", "entry", 10, 141, at(10, 30))
    (tmp_path / "plans.yaml").write_text(  # the stop raised after the entry
        f"- {NVDA.replace('stop: 137', 'stop: 139')}\n- {SHORT}\n- {BTC}\n")
    j.clock.t = datetime(2026, 12, 1, 14, tzinfo=UTC)
    j.sync_plans()
    fill(j, "P-12", "exit", 5, 146, at(11, day=date(2026, 12, 2)))
    (pos,) = fill(j, "P-12", "exit", 15, 147, at(12, day=date(2026, 12, 2)), fees=1)["positions"]
    assert (pos["state"], pos["stop"], pos["avg_entry"], pos["one_r"]) == (
        "closed", 137, 140.5, 3.5)
    pnl = 5 * 146 + 15 * 147 - 20 * 140.5 - 2
    assert pos["r"] == round(pnl / (3.5 * 20), 4) == 1.7571
    # A new entry after the close opens a second position on the plan's stop then (139).
    (_, second) = fill(j, "P-12", "entry", 4, 141, at(10, day=date(2026, 12, 3)))["positions"]
    assert (second["state"], second["open_qty"], second["stop"], second["r"]) == (
        "open", 4, 139, None)


def test_a_short_plan_counts_r_the_other_way(j):
    fill(j, "P-14", "entry", 10, 251, at(10), side="SHORT")
    (pos,) = fill(j, "P-14", "exit", 10, 244, at(15), side="SHORT")["positions"]
    assert (pos["one_r"], pos["r"]) == (7, 1.0)  # 258 - 251 = 7; made 7 a share


def test_an_entry_beyond_the_stop_has_no_r(j):
    fill(j, "P-12", "entry", 1, 136, at(10))
    (pos,) = fill(j, "P-12", "exit", 1, 140, at(11))["positions"]
    assert pos["r"] is None and "not beyond your entry" in pos["note"]


@pytest.mark.parametrize("body, why", [
    ({"kind": "exit", "side": "LONG", "qty": 1, "price": 140, "ts": at(10)}, "more than"),
    ({"kind": "entry", "side": "SHORT", "qty": 1, "price": 140, "ts": at(10)}, "side"),
    ({"kind": "entry", "side": "LONG", "qty": 0, "price": 140, "ts": at(10)}, "qty"),
    ({"kind": "entry", "side": "LONG", "qty": -1, "price": 140, "ts": at(10)}, "qty"),
    ({"kind": "entry", "side": "LONG", "qty": True, "price": 140, "ts": at(10)}, "qty"),
    ({"kind": "entry", "side": "LONG", "qty": 1, "price": "140", "ts": at(10)}, "price"),
    ({"kind": "entry", "side": "LONG", "qty": 1, "price": float("nan"), "ts": at(10)}, "price"),
    ({"kind": "entry", "side": "LONG", "qty": 10 ** 400, "price": 140, "ts": at(10)}, "qty"),
    ({"kind": "entry", "side": "LONG", "qty": 1, "price": 140, "ts": at(10), "fees": -1},
     "fees"),
    ({"kind": "entry", "side": "LONG", "qty": 1, "price": 140, "ts": "2026-11-30T10:00"},
     "offset"),
    ({"kind": "entry", "side": "LONG", "qty": 1, "price": 140,
      "ts": "2026-12-05T10:00:00+00:00"}, "future"),
    ({"kind": "order", "side": "LONG", "qty": 1, "price": 140, "ts": at(10)}, "kind"),
    ({"kind": "entry", "side": "LONG", "qty": 1, "price": 140, "ts": at(10), "broker": "x"},
     "Unknown"),
    ({"kind": "entry", "side": "LONG", "qty": 1, "price": 140}, "ts is required"),
])
def test_a_fill_is_validated_strictly_and_a_refused_one_leaves_nothing(j, body, why):
    j.clock.t = datetime(2026, 12, 4, 22, tzinfo=UTC)
    with pytest.raises(entries.Invalid, match=why):
        entries.took_it(j, "P-12", body)
    assert j.db.execute("SELECT count(*) FROM fills").fetchone()[0] == 0
    assert j.db.execute("SELECT count(*) FROM plan_events").fetchone()[0] == 0
    with pytest.raises(LookupError):
        entries.took_it(j, "P-99", body)


def test_a_correction_is_a_new_row_and_the_newest_counts(j):
    first = fill(j, "P-12", "entry", 10, 104, at(10))["fill"]  # a typo for 140
    fixed = entries.correct(j, first, {"qty": 10, "price": 140, "ts": at(10)})
    again = entries.correct(j, fixed["fill"], {"qty": 10, "price": 140.2, "ts": at(10)})
    assert fixed["correction_of"] == again["correction_of"] == first  # always the first row
    rows = j.db.execute("SELECT id, price, correction_of FROM fills ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [(first, 104, None), (fixed["fill"], 140, first),
                                        (again["fill"], 140.2, first)]
    (pos,) = again["positions"]
    assert pos["avg_entry"] == 140.2 and pos["fill_ids"] == [again["fill"]]
    # A correction that would exit before the entry is refused, and nothing is added.
    out = fill(j, "P-12", "exit", 10, 145, at(15))["fill"]
    with pytest.raises(entries.Invalid, match="more than"):
        entries.correct(j, out, {"qty": 10, "price": 145, "ts": at(9)})
    with pytest.raises(LookupError):
        entries.correct(j, 999, {"qty": 1, "price": 1, "ts": at(9)})
    assert j.db.execute("SELECT count(*) FROM fills").fetchone()[0] == 4


def ticks(data, rows, source="finnhub", symbol="NVDA"):
    feed, field = {"coinbase": ("ticker", "price"), "finnhub": ("trade", "p"),
                   "moomoo": ("snapshot", "last_price")}[source]
    tape = Tape(data)
    for ts, price in rows:
        tape.append(source, feed, symbol, ts, {field: price}, ts)
    tape.close()


def test_mae_and_mfe_are_computed_once_at_close_from_the_tape_between_entry_and_exit(j, tmp_path):
    ticks(tmp_path, [(at(9, 45), 120.0),  # before the entry: not counted
                     (at(10, 5), 138.5), (at(11), 145.0), (at(13), 143.0),
                     (at(15, 30), 160.0),  # after the exit: not counted
                     (at(17), 130.0)])  # after hours: not a regular-session print
    fill(j, "P-12", "entry", 10, 140, at(10))
    assert j.db.execute("SELECT count(*) FROM excursions").fetchone()[0] == 0  # open: none
    pos = fill(j, "P-12", "exit", 10, 143, at(15))["positions"][0]
    ex = entries.excursion(q(j), pos)
    assert (ex["mae"], ex["mfe"], ex["mae_r"], ex["mfe_r"], ex["n"]) == (
        -1.5, 5.0, -0.5, 1.6667, 3)
    assert ex["source"] == "your tape, finnhub regular-session prints" and ex["note"] is None
    # Later ticks never change it: an unrelated write leaves the one row as it was.
    ticks(tmp_path, [(at(12), 100.0)])
    entries.copy(j, "P-12", {})
    fill(j, "P-12", "entry", 1, 140, at(10, day=date(2026, 12, 1)))
    assert j.db.execute("SELECT count(*) FROM excursions").fetchone()[0] == 1
    assert entries.excursion(q(j), pos)["mae"] == -1.5


def test_moomoo_only_excursions_say_snapshots(j, tmp_path):
    ticks(tmp_path, [(at(11), 145.0), (at(13), 138.0)], source="moomoo")
    fill(j, "P-12", "entry", 10, 140, at(10))
    pos = fill(j, "P-12", "exit", 10, 143, at(15))["positions"][0]
    ex = entries.excursion(q(j), pos)
    assert (ex["mae"], ex["mfe"], ex["n"], ex["source"]) == (
        -2.0, 5.0, 2, "your tape, moomoo snapshots")


def test_a_dip_between_two_moomoo_snapshots_is_the_worst_price(j, tmp_path):
    tape = Tape(tmp_path)
    for ts, low, high in ((at(11), 139.0, 141.0), (at(11, 1), 137.0, 146.0)):
        tape.append("moomoo", "snapshot", "NVDA", ts,
                    {"last_price": 140.5, "low_price": low, "high_price": high}, ts)
    tape.close()
    fill(j, "P-12", "entry", 10, 140, at(10))
    pos = fill(j, "P-12", "exit", 10, 143, at(15))["positions"][0]
    ex = entries.excursion(q(j), pos)
    assert (ex["mae"], ex["mfe"], ex["n"], ex["source"]) == (
        -3.0, 6.0, 2, "your tape, moomoo snapshots")


def test_a_closed_position_with_no_ticks_journals_no_price_source(j):
    fill(j, "P-11", "entry", 0.5, 95500, at(10))
    pos = fill(j, "P-11", "exit", 0.5, 97000, at(15))["positions"][0]
    ex = entries.excursion(q(j), pos)
    assert (ex["mae"], ex["mfe"], ex["n"], ex["note"]) == (None, None, 0, "no price source")


def test_the_sheet_is_due_at_1615_and_1315_on_a_half_day():
    ny = render.NEW_YORK
    assert end_of_day(date(2026, 11, 30)) == datetime(2026, 11, 30, 16, 15, tzinfo=ny)
    assert end_of_day(date(2026, 11, 27)) == datetime(2026, 11, 27, 13, 15, tzinfo=ny)
    assert end_of_day(date(2026, 11, 26)) is None  # Thanksgiving
    assert end_of_day(date(2026, 11, 28)) is None  # a Saturday
    friday = datetime(2026, 11, 27, 13, 14, tzinfo=ny)
    assert entries.sheet_day(friday) == date(2026, 11, 25)
    assert entries.sheet_day(friday + timedelta(minutes=1)) == date(2026, 11, 27)
    assert entries.sheet_day(datetime(2026, 11, 30, 9, tzinfo=ny)) == date(2026, 11, 27)


def test_today_holds_the_sheet_until_the_app_answers_it(j, tmp_path):
    ny = render.NEW_YORK
    j.clock.t = datetime(2026, 11, 30, 10, 42, tzinfo=ny)
    entries.copy(j, "P-12", {})
    assert [n["id"] for n in render.today(tmp_path, datetime(2026, 11, 30, 16, 14, tzinfo=ny))[
        "needs_you"] if n["id"].startswith("eod:")] == []
    now = datetime(2026, 11, 30, 16, 20, tzinfo=ny)
    (row,) = render.today(tmp_path, now)["needs_you"]
    assert row["text"] == "End of day · Mon 30 Nov · did you enter NVDA? · then 3 questions"
    assert (row["glyph"], row["ack"], row["row"], row["age"]) == ("!", False, "16:15 sheet", "5m")
    assert row["sheet"]["plans"] == [{"plan_id": "P-12", "symbol": "NVDA",
                                      "copied": "2026-11-30T15:42:00+00:00", "copied_at": "10:42"}]
    # Telegram answers are journalled, never clear the sheet and stay out of Phase 2.
    j.clock.t = now
    entries.eod(j, {"day": "2026-11-30", "entered": {"P-12": "as_planned"}, "what": "w",
                    "why": "y", "feel": "calm"}, source="telegram")
    assert render.today(tmp_path, now)["needs_you"] == [row]
    assert entries.labels(q(j))["eod_answers"] == []
    reply = entries.eod(j, {"day": "2026-11-30", "what": "entered at my zone", "why": "the base",
                            "feel": "focused"})
    assert reply["answered"] is False  # NVDA still asks
    assert render.today(tmp_path, now)["needs_you"][0]["text"] == (
        "End of day · Mon 30 Nov · did you enter NVDA?")
    reply = entries.eod(j, {"day": "2026-11-30", "entered": {"P-12": "changed"}})
    assert reply == {"day": "2026-11-30", "journalled": 1, "answered": True}
    assert render.today(tmp_path, now)["needs_you"] == []
    assert {r["source"] for r in entries.labels(q(j))["eod_answers"]} == {"app"}
    # A plan copied after the sheet waits for the next one, on Tuesday at 16:15.
    j.clock.t = now
    entries.copy(j, "P-14", {})
    assert render.today(tmp_path, now + timedelta(hours=1))["needs_you"] == []
    tue = datetime(2026, 12, 1, 16, 15, tzinfo=ny)
    assert "did you enter TSLA?" in render.today(tmp_path, tue)["needs_you"][0]["text"]


@pytest.mark.parametrize("body, why", [
    ({"day": "2026-11-26", "what": "x"}, "not a trading day"),
    ({"day": "2026-12-01", "what": "x"}, "opens at 16:15"),
    ({"day": "30 Nov", "what": "x"}, "YYYY-MM-DD"),
    ({"day": "2026-11-30"}, "Nothing to journal"),
    ({"day": "2026-11-30", "feel": "happy"}, "feel is one of"),
    ({"day": "2026-11-30", "feel": []}, "feel is one of"),
    ({"day": "2026-11-30", "entered": {"P-12": []}}, "as_planned"),
    ({"day": "2026-11-30", "what": "   "}, "what is text"),
    ({"day": "2026-11-30", "what": "x" * 2001}, "what is text"),
    ({"day": "2026-11-30", "entered": {"P-14": "no"}}, "did not copy"),
    ({"day": "2026-11-30", "entered": {"P-12": "yes"}}, "as_planned"),
    ({"day": "2026-11-30", "mood": "calm"}, "Unknown"),
])
def test_sheet_answers_are_validated(j, body, why):
    ny = render.NEW_YORK
    j.clock.t = datetime(2026, 11, 30, 10, 42, tzinfo=ny)
    entries.copy(j, "P-12", {})
    j.clock.t = datetime(2026, 12, 1, 9, tzinfo=ny)
    with pytest.raises(entries.Invalid, match=why):
        entries.eod(j, body)
    assert j.db.execute("SELECT count(*) FROM eod_answers").fetchone()[0] == 0


def test_no_sheet_for_a_day_before_the_journal_began(tmp_path):
    ny = render.NEW_YORK
    with contextlib.closing(Journal(tmp_path, now=lambda: datetime(2026, 12, 1, 9,
                                                                   tzinfo=ny))) as j:
        (tmp_path / "plans.yaml").write_text(f"- {NVDA}\n")
        j.sync_plans()
    assert render.today(tmp_path, datetime(2026, 12, 1, 10, tzinfo=ny))["needs_you"] == []
    (row,) = render.today(tmp_path, datetime(2026, 12, 1, 16, 15, tzinfo=ny))["needs_you"]
    assert row["text"] == "End of day · Tue 1 Dec · 3 questions"


def test_the_write_routes_take_the_token_the_app_origin_and_json_only(tmp_path):
    with contextlib.closing(Journal(tmp_path)) as j:
        (tmp_path / "plans.yaml").write_text(f"- {NVDA}\n")
        j.sync_plans()
    past = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    good = {"kind": "entry", "side": "LONG", "qty": 10, "price": 140.5, "ts": past}

    async def go(post, s, url, token):
        for path in ("/plan/P-12/copy", "/plan/P-12/took-it", "/plan/P-12/skip",
                     "/fill/1/correct", "/eod"):
            async with s.post(url + path, json={}) as r:
                assert r.status == 401
            assert (await post(path, {}, Origin="https://example.com"))[0] == 403
            async with s.post(url + path, data="{}",
                              headers={"Authorization": f"Bearer {token}"}) as r:
                assert r.status == 415
        status, body, headers = await post("/plan/P-12/copy", {}, Origin=APP)
        assert status == 200 and body["plan_id"] == "P-12" and body["version"] == 1
        assert headers["Access-Control-Allow-Origin"] == APP
        assert (await post("/plan/P-99/copy", {}))[:2] == (404, {"error": "No such plan."})
        assert (await post("/plan/..%2Fx/copy", {}))[0] == 404
        assert (await post("/plan/P-12/order", {}))[0] in (404, 405)
        status, body, _ = await post("/plan/P-12/took-it", {**good, "qty": 0})
        assert status == 400 and "qty" in body["error"]
        status, body, _ = await post("/plan/P-12/took-it", {**good, "side": "SHORT"})
        assert status == 400 and "side" in body["error"]
        status, body, _ = await post("/plan/P-12/took-it", good)
        assert status == 200 and body["positions"][0]["open_qty"] == 10
        fid = body["fill"]
        status, body, _ = await post(f"/fill/{fid}/correct", {"qty": 10, "price": 140.25,
                                                              "ts": past})
        assert (status, body["correction_of"]) == (200, fid)
        assert (await post("/fill/999/correct", {"qty": 1, "price": 1, "ts": past}))[:2] == (
            404, {"error": "No such fill."})
        assert (await post("/plan/P-12/skip", {"reason": "earnings too close"}))[0] == 200
        assert (await post("/plan/P-12/skip", {"reason": 5}))[0] == 400
        assert (await post("/eod", {"day": "1999-01-01"}))[0] == 400
        assert (await post("/eod", ["what"]))[0] == 400

    writes(tmp_path, go)
    with contextlib.closing(sqlite3.connect(tmp_path / "state" / "journal.db")) as db:
        assert db.execute("SELECT kind, source FROM plan_events ORDER BY id").fetchall() == [
            ("copy", "app"), ("took_it", "app"), ("skip", "app")]
        assert db.execute("SELECT price, correction_of FROM fills ORDER BY id").fetchall() == [
            (140.5, None), (140.25, 1)]


def test_the_journal_list_is_newest_first_with_refs_the_record_route_serves(j, tmp_path):
    from powerhouse import analysis

    j.clock.t = datetime(2026, 11, 30, 15, 42, tzinfo=UTC)
    entries.copy(j, "P-12", {})
    fid = fill(j, "P-12", "entry", 10, 140, at(10), fees=1)["fill"]
    entries.correct(j, fid, {"qty": 10, "price": 140.25, "ts": at(10)})
    fill(j, "P-12", "exit", 10, 143, at(15))
    entries.skip(j, "P-14", {"reason": "earnings too close"})
    entries.eod(j, {"day": "2026-12-04", "entered": {"P-12": "as_planned"}, "feel": "fomo",
                    "what": "I will sell it at the open"})
    model = entries.journal(q(j), datetime(2026, 12, 4, 22, 5, tzinfo=UTC))
    got = [(e["kind"], e["text"]) for e in model["entries"]]
    assert ("correction", "NVDA · P-12 · entry 10 at 140.25 · Mon 30 Nov 10:00 ET · corrects"
            f" fill:{fid}") in got
    assert ("end of day", "Fri 4 Dec · How did you feel? FOMO") in got
    assert ("end of day", "Fri 4 Dec · did you enter NVDA? As planned") in got
    assert ("end of day", "(withheld)") in got  # your words pass the same guard
    assert ("MAE/MFE", "NVDA · P-12 · closed · no price source") in got
    assert ("copy", "NVDA · P-12 · plan text copied") in got
    assert got[-1][0] == "plan" and model["entries"][0]["age"] == "5m"
    for e in model["entries"]:
        assert analysis.REF.fullmatch(e["ref"]), e["ref"]
        rec = analysis.record(tmp_path, e["ref"])
        assert rec and rec["source"] == "your journal" and rec["licence"]["personal_ok"]
    assert analysis.record(tmp_path, "fill:999") is None


def test_the_journal_list_takes_the_token_and_the_app_origin(tmp_path):
    async def go(post, s, url, token):
        auth = {"Authorization": f"Bearer {token}"}
        async with s.get(f"{url}/journal") as r:
            assert r.status == 401
        async with s.get(f"{url}/journal", headers={**auth, "Origin": "https://example.com"}) as r:
            assert r.status == 403
        async with s.get(f"{url}/journal", headers={**auth, "Origin": APP}) as r:
            assert r.status == 200 and (await r.json())["entries"] == []  # no journal yet
            assert r.headers["Access-Control-Allow-Origin"] == APP
        await post("/plan/P-1/copy", {})  # 404: still no plan
        async with s.get(f"{url}/journal", headers=auth) as r:
            assert (await r.json())["entries"] == []

    writes(tmp_path, go)
