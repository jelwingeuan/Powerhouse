"""Practice mode (D6): replays of past sessions from a synthetic tape, practice fills and
positions, and that practice never reaches the real record. Two goldens are the app's
contract: PH_WRITE_GOLDENS=1 rewrites app/src/contracts/practice.*.json. No network."""

import contextlib
import json
import os
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from test_analysis import BANNED, CONTRACTS, strings
from test_api import APP, writes

from powerhouse import analysis, entries, gates, practice
from powerhouse.clock import NEW_YORK
from powerhouse.journal import Journal
from powerhouse.tape import Tape

NOW = datetime(2026, 12, 1, 14, 42, 7, tzinfo=UTC)  # Tuesday 09:42 in New York
DAY = date(2026, 11, 30)  # Monday, a full session
GAPPY = date(2026, 11, 25)


def price(k: int) -> float:
    return round(100 + 0.1 * k, 2)


def session(tape: Tape, day: date, skip=()) -> None:
    """One Finnhub print a minute, 09:30:30 to 15:59:30 New York, price 100 + 0.1 a minute."""
    open_ = datetime(day.year, day.month, day.day, 9, 30, 30, tzinfo=NEW_YORK)
    for k in range(390):
        if k in skip:
            continue
        ts = open_ + timedelta(minutes=k)
        tape.append("finnhub", "trade", "TSLA", ts.isoformat(),
                    {"p": price(k), "s": "TSLA", "v": 10}, ts.isoformat())


@pytest.fixture
def data(tmp_path) -> Path:
    t = Tape(tmp_path)
    session(t, DAY)
    session(t, GAPPY, skip=range(100, 105))  # no 11:10 bar
    t.close()
    t = Tape(tmp_path)  # today's session so far
    for k in range(12):
        ts = datetime(2026, 12, 1, 9, 30, 30, tzinfo=NEW_YORK) + timedelta(minutes=k)
        t.append("finnhub", "trade", "TSLA", ts.isoformat(), {"p": 50.0, "s": "TSLA", "v": 1},
                 ts.isoformat())
    t.close()
    return tmp_path


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        self.t += timedelta(seconds=1)
        return self.t


@pytest.fixture
def j(data):
    j = Journal(data, now=Clock(NOW))
    yield j
    j.close()


def go(j, **kw):
    return practice.start(j, {"symbol": "TSLA", "day": DAY.isoformat(), **kw})


def entry(j, sid, at, stop=100, side="LONG", qty=10, **kw):
    return practice.fill(j, sid, {"kind": "entry", "side": side, "qty": qty, "at": at,
                                  "stop": stop, **kw})


def leave(j, sid, at, qty=10, side="LONG"):
    return practice.fill(j, sid, {"kind": "exit", "side": side, "qty": qty, "at": at})


# --- the replay ----------------------------------------------------------------------------

def test_days_are_full_past_sessions_never_today(data):
    assert practice.days(data, "tsla", NOW) == [DAY.isoformat()]


def test_replay_serves_bars_closed_by_until_and_the_opening_range_once_formed(j):
    r = practice.replay(j, "TSLA", DAY.isoformat(), "09:40")
    assert [b["asof"][11:16] for b in r["bars"]] == ["14:35", "14:40"]
    assert r["opening_range"] is None  # 09:30 to 09:45 not formed yet
    r = practice.replay(j, "TSLA", DAY.isoformat(), "10:00")
    assert len(r["bars"]) == 6 and r["bars"][-1]["c"] == price(29)
    assert r["opening_range"] == {"high": price(14), "low": price(0), "minutes": 15}
    assert r["label"] == practice.LABEL and r["disclaimer"] == "Analysis and education, not" \
        " financial advice."
    one = practice.replay(j, "TSLA", DAY.isoformat(), "09:33", "1m")
    assert [b["c"] for b in one["bars"]] == [price(0), price(1), price(2)]
    assert practice.replay(j, "TSLA", DAY.isoformat())["bars"] == []  # the open


def test_lookahead_probe_a_later_tick_never_appears_nor_changes_an_earlier_replay(data):
    j = Journal(data, now=lambda: NOW)
    before = {(u, i): practice.replay(j, "TSLA", DAY.isoformat(), u, i)
              for u in ("09:45", "10:00", "11:05") for i in ("1m", "5m")}
    t = Tape(data)
    late = datetime(2026, 11, 30, 14, 0, 10, tzinfo=NEW_YORK)  # the day's high, at 14:00
    t.append("finnhub", "trade", "TSLA", late.isoformat(), {"p": 999.0, "s": "TSLA", "v": 1},
             late.isoformat())
    early = datetime(2026, 11, 30, 9, 41, 10, tzinfo=NEW_YORK)  # stamped 09:41, seen at 11:30
    t.append("finnhub", "trade", "TSLA", early.isoformat(), {"p": 1.0, "s": "TSLA", "v": 1},
             (early + timedelta(hours=2)).isoformat())
    t.close()
    for (u, i), model in before.items():
        after = practice.replay(j, "TSLA", DAY.isoformat(), u, i)
        assert after == model
        assert "999" not in json.dumps(after) and min(b["l"] for b in after["bars"]) >= 100
    later = practice.replay(j, "TSLA", DAY.isoformat(), "14:05")
    assert max(b["h"] for b in later["bars"]) == 999.0  # the probe is live once it closed
    j.close()


def test_today_a_gappy_day_and_a_closed_day_are_refused_in_plain_words(j):
    for day, said in (("2026-12-01", "never today"), ("2026-12-02", "never today"),
                      (GAPPY.isoformat(), "does not hold every bar"),
                      ("2026-11-26", "not a trading day"), ("30/11/2026", "YYYY-MM-DD")):
        with pytest.raises(entries.Invalid, match=said):
            practice.replay(j, "TSLA", day, "10:00")
    for until in ("09:29", "16:05", "9:45", "10:00:00"):
        with pytest.raises(entries.Invalid, match="from 09:30 to 16:00"):
            practice.replay(j, "TSLA", DAY.isoformat(), until)
    with pytest.raises(entries.Invalid, match="1m or 5m"):
        practice.replay(j, "TSLA", DAY.isoformat(), "10:00", "15m")
    assert j.db.execute("SELECT count(*) FROM practice_seen").fetchone()[0] == 0


# --- fills and positions -------------------------------------------------------------------

def test_a_fill_is_priced_at_the_bar_close_and_never_typed(j):
    sid = go(j, setup="orb")["id"]
    out = entry(j, sid, "10:00", stop=101)
    assert out["price"] == price(29) and out["at"] == "2026-11-30T15:00:00+00:00"
    with pytest.raises(entries.Invalid, match="never typed"):
        entry(j, sid, "10:05", price=50)
    with pytest.raises(entries.Invalid, match="a bar's close"):
        entry(j, sid, "10:02")  # not a 5-minute close
    one = go(j, interval="1m")["id"]
    assert entry(j, one, "10:02", stop=101)["price"] == price(31)


def test_the_replay_clock_only_moves_forward(j):
    sid = go(j)["id"]
    entry(j, sid, "10:30")
    with pytest.raises(entries.Invalid, match="only moves forward"):
        leave(j, sid, "10:25")
    assert leave(j, sid, "10:30")["positions"][0]["state"] == "closed"  # the same bar is fine


def test_a_crypto_fill_at_the_day_end_reads_24_00(tmp_path):
    t = Tape(tmp_path)
    for k in range(24 * 60):
        ts = datetime(2026, 11, 29, 0, 0, 30, tzinfo=UTC) + timedelta(minutes=k)
        t.append("coinbase", "ticker", "BTC-USD", ts.isoformat(),
                 {"price": 100.0, "s": "BTC-USD"}, ts.isoformat())
    t.close()
    j = Journal(tmp_path, now=Clock(NOW))
    try:
        sid = practice.start(j, {"symbol": "BTC-USD", "day": "2026-11-29"})["id"]
        assert entry(j, sid, "24:00", stop=99)["time"] == "24:00"
        (s,) = practice.view(practice._q(j), NOW)["sessions"]
        assert s["time"] == s["seen"] == "24:00"
    finally:
        j.close()


# --- how far a day has been watched ---------------------------------------------------------

def seen(j) -> list[str]:
    return [r[0] for r in j.db.execute("SELECT until FROM practice_seen ORDER BY id")]


def test_every_replay_of_a_day_journals_its_clock_once_further_and_the_days_list_nothing(j, data):
    practice.days(data, "TSLA", NOW)
    for until in (None, "10:00", "09:45", "10:00", "10:05"):
        practice.replay(j, "TSLA", DAY.isoformat(), until)
    assert seen(j) == [f"2026-11-30T{t}:00+00:00" for t in ("14:30", "15:00", "15:05")]


def test_a_peek_ahead_on_the_replay_refuses_an_earlier_fill_not_one_at_the_furthest_bar(j):
    sid = go(j)["id"]
    practice.replay(j, "TSLA", DAY.isoformat(), "11:00")
    with pytest.raises(entries.Invalid, match="already watched this day's replay to 11:00, so"
                                              " a practice fill is at 11:00 or later"):
        entry(j, sid, "10:00")
    assert entry(j, sid, "11:00", stop=101)["price"] == price(89)
    assert j.db.execute("SELECT count(*) FROM practice_fills").fetchone()[0] == 1


def test_a_new_session_on_a_watched_day_even_after_a_restart_cannot_fill_earlier(j, data):
    practice.replay(j, "TSLA", DAY.isoformat(), "12:00", "1m")
    with contextlib.closing(Journal(data, now=Clock(NOW))) as again:
        sid = go(again, interval="5m")["id"]
        with pytest.raises(entries.Invalid, match="watched this day's replay to 12:00"):
            entry(again, sid, "11:55")
        assert practice.view(practice._q(again), NOW)["sessions"][0]["seen"] == "12:00"
        assert entry(again, sid, "12:00", stop=101)["time"] == "12:00"


def test_a_correction_to_before_the_furthest_watched_bar_is_refused(j):
    sid = go(j)["id"]
    first = entry(j, sid, "10:00", stop=101)["fill"]
    practice.replay(j, "TSLA", DAY.isoformat(), "10:30")
    with pytest.raises(entries.Invalid, match="watched this day's replay to 10:30"):
        practice.correct(j, first, {"qty": 5, "at": "10:15", "stop": 101})
    assert practice.correct(j, first, {"qty": 5, "at": "10:30", "stop": 101})["price"] == price(59)


def test_a_later_fill_counts_as_watched_even_one_refused_after_telling_its_price(j):
    sid = go(j)["id"]
    entry(j, sid, "10:00", stop=101)
    leave(j, sid, "12:00")  # the 12:00 close, told by the fill
    other = go(j)["id"]
    with pytest.raises(entries.Invalid, match="watched this day's replay to 12:00"):
        entry(j, other, "11:00")
    with pytest.raises(entries.Invalid, match="120.9 at that bar's close"):
        entry(j, other, "13:00", stop=999)  # refused, but the 13:00 close was told
    with pytest.raises(entries.Invalid, match="watched this day's replay to 13:00"):
        entry(j, other, "12:30")
    assert seen(j)[-1] == "2026-11-30T18:00:00+00:00"


def test_a_replay_served_between_a_fills_check_and_its_write_still_refuses_it(j, monkeypatch):
    sid = go(j)["id"]
    checked = practice._priced

    def then_a_peek(*args):
        row = checked(*args)
        practice.replay(j, "TSLA", DAY.isoformat(), "11:00")
        return row

    monkeypatch.setattr(practice, "_priced", then_a_peek)
    with pytest.raises(entries.Invalid, match="watched this day's replay to 11:00"):
        entry(j, sid, "10:00", stop=101)
    assert j.db.execute("SELECT count(*) FROM practice_fills").fetchone()[0] == 0


def test_an_entry_needs_a_stop_on_the_right_side_and_an_exit_none(j):
    sid = go(j)["id"]
    with pytest.raises(entries.Invalid, match="needs a stop"):
        practice.fill(j, sid, {"kind": "entry", "side": "LONG", "qty": 1, "at": "10:00"})
    with pytest.raises(entries.Invalid, match="stop goes under"):
        entry(j, sid, "10:00", stop=103)
    with pytest.raises(entries.Invalid, match="stop goes over"):
        entry(j, sid, "10:00", stop=102, side="SHORT")
    with pytest.raises(entries.Invalid, match="target goes over"):
        entry(j, sid, "10:00", stop=101, target=102)
    entry(j, sid, "10:00", stop=101, target=105)
    with pytest.raises(entries.Invalid, match="go on an entry"):
        practice.fill(j, sid, {"kind": "exit", "side": "LONG", "qty": 1, "at": "10:05",
                               "stop": 100})
    with pytest.raises(entries.Invalid, match="other side"):
        leave(j, sid, "10:05", side="SHORT")


def test_an_exit_over_what_is_open_is_refused_and_journals_nothing(j):
    sid = go(j)["id"]
    with pytest.raises(entries.Invalid, match="more than was open"):
        leave(j, sid, "10:00")
    entry(j, sid, "10:00")
    with pytest.raises(entries.Invalid, match="more than was open"):
        leave(j, sid, "10:05", qty=11)
    assert j.db.execute("SELECT count(*) FROM practice_fills").fetchone()[0] == 1


def test_positions_and_r_from_the_stop_at_the_first_entry(j):
    sid = go(j, setup="orb")["id"]
    entry(j, sid, "10:00", stop=price(29) - 2)  # 1R = 2.00
    entry(j, sid, "10:05", stop=90)  # a later stop does not move 1R's stop
    leave(j, sid, "10:30", qty=20)
    (p,) = practice.positions(lambda sql, a=(): j.db.execute(sql, a).fetchall())
    avg = (price(29) + price(34)) / 2
    assert p["practice"] is True and p["setup"] == "orb" and p["state"] == "closed"
    assert p["stop"] == price(29) - 2 and p["one_r"] == pytest.approx(avg - price(29) + 2)
    assert p["r"] == pytest.approx(round((price(59) - avg) / (avg - price(29) + 2), 4))
    short = go(j)["id"]
    entry(j, short, "11:00", stop=price(89) + 1, side="SHORT")
    out = leave(j, short, "11:10", side="SHORT")
    assert out["positions"][0]["r"] == pytest.approx(-1.0)  # 10 minutes up: 1.00 against


def test_a_correction_is_a_new_row_on_the_same_clock_the_newest_counting(j):
    sid = go(j)["id"]
    first = entry(j, sid, "10:00", stop=101)["fill"]
    with pytest.raises(entries.Invalid, match="only moves forward"):
        practice.correct(j, first, {"qty": 5, "at": "09:55", "stop": 101})
    one = practice.correct(j, first, {"qty": 5, "at": "10:00", "stop": 101})
    two = practice.correct(j, one["fill"], {"qty": 4, "at": "10:05", "stop": 101})
    assert one["correction_of"] == two["correction_of"] == first
    (p,) = two["positions"]
    assert (p["qty"], p["avg_entry"], p["fill_ids"]) == (4, price(34), [two["fill"]])
    with pytest.raises(LookupError):
        practice.correct(j, 999, {"qty": 1, "at": "10:05"})
    with pytest.raises(LookupError):
        entry(j, 999, "10:05")


def test_practice_rows_are_immutable(j):
    sid = go(j)["id"]
    entry(j, sid, "10:00")
    practice.replay(j, "TSLA", DAY.isoformat(), "10:30")
    for sql in ("UPDATE practice_fills SET price = 1", "DELETE FROM practice_fills",
                "UPDATE practice_sessions SET day = '2026-11-25'", "DELETE FROM practice_sessions",
                "UPDATE practice_seen SET until = '2026-11-30T14:35:00+00:00'",
                "DELETE FROM practice_seen",
                "REPLACE INTO practice_sessions(id, ts, symbol, day, interval) VALUES"
                " (1, 'x', 'TSLA', '2026-11-25', '5m')"):
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            with j.db:
                j.db.execute(sql)


def test_an_old_journal_gets_the_practice_tables_on_open(tmp_path):
    (tmp_path / "state").mkdir()
    db = sqlite3.connect(tmp_path / "state" / "journal.db")
    db.execute("CREATE TABLE calls(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, kind TEXT NOT NULL,"
               " subject TEXT, verdict TEXT, reasoning TEXT, prob_pct REAL, snapshot_id TEXT"
               " NOT NULL, skills_json TEXT, feed_flags_json TEXT)")
    db.close()
    with contextlib.closing(Journal(tmp_path)) as j:
        names = {r[0] for r in j.db.execute("SELECT name FROM sqlite_master")}
    assert {"practice_sessions", "practice_fills", "practice_fills_no_update", "practice_seen",
            "practice_seen_no_update"} <= names


# --- never the real record ------------------------------------------------------------------

def test_practice_never_reaches_the_desk_checks_scorecard_calibration_or_the_outbox(j, data):
    sids = [go(j, setup="breakout")["id"] for _ in range(35)]
    for sid in sids:  # every entry first: once a fill is at 11:00, none goes before it
        entry(j, sid, "10:00", stop=price(29) - 1)
    for sid in sids:
        leave(j, sid, "11:00")  # +6R every time
    assert gates._taken(j, date(2026, 11, 1)) == []  # daily loss, entries a day and pdt
    assert j.db.execute("SELECT count(*) FROM fills").fetchone()[0] == 0
    assert j.db.execute("SELECT count(*) FROM calls").fetchone()[0] == 0  # no forecast
    assert not (data / "state" / "state.db").exists()  # no outbox: no alert, no Telegram
    model = analysis.me(data, NOW)
    charts = {c["id"]: c for c in model["charts"]}
    assert model["rows"]["id"] == []
    for cid in ("me.equity", "me.setups", "me.calibration", "me.entry_time"):
        assert charts[cid]["n"] == 0 and charts[cid]["state"] == "empty"
    p = charts["me.practice"]
    assert p["n"] == 35 and p["headline"].startswith("Practice: mean +6.00R, 100% won, n 35")
    # The scorecard's own filter: tagged rows mixed in by mistake still show no edge.
    rows = [{"r": 3.0, "asof": "2026-11-30T16:00:00+00:00", "practice": True, "s": "x"}] * 35
    card = analysis._bars("x", "x", "setup", rows, lambda r: r["s"], "none", scorecard=True)
    assert card["series"][1]["edge"] == [False] and card["series"][1]["lo"] == [None]


def test_the_practice_line_shows_only_n_under_30(j, data):
    sid = go(j)["id"]
    entry(j, sid, "10:00", stop=price(29) - 1)
    leave(j, sid, "10:05")
    p = next(c for c in analysis.me(data, NOW)["charts"] if c["id"] == "me.practice")
    assert p["headline"].startswith("Practice: n 1, a value needs n 30")
    assert [s["v"] for s in p["series"]] == [[None], [None]] and p["series"][0]["n"] == [1]


# --- the API and the goldens ----------------------------------------------------------------

def test_the_api_takes_the_token_origin_and_json_and_refuses_in_plain_words(data):
    async def go_(post, s, url, token):
        auth = {"Authorization": f"Bearer {token}"}
        async with s.get(f"{url}/replay/TSLA") as r:
            assert r.status == 401
        async with s.get(f"{url}/practice", headers={**auth, "Origin": "https://x.test"}) as r:
            assert r.status == 403
        async with s.get(f"{url}/replay/TSLA", headers={**auth, "Origin": APP}) as r:
            got = await r.json()
            assert r.status == 200 and DAY.isoformat() in got["days"]
            assert "2026-12-01" not in got["days"]
        async with s.get(f"{url}/replay/TSLA/{DAY}?until=10:00", headers=auth) as r:
            assert r.status == 200 and len((await r.json())["bars"]) == 6
        today = datetime.now(NEW_YORK).date()
        async with s.get(f"{url}/replay/TSLA/{today}", headers=auth) as r:
            assert r.status == 400 and "never today" in (await r.json())["error"]
        status, started, _ = await post("/practice", {"symbol": "TSLA", "day": str(DAY)},
                                        Origin=APP)
        assert status == 200 and started["fills"] == []
        sid = started["id"]
        status, out, _ = await post(f"/practice/{sid}/fill", {
            "kind": "entry", "side": "LONG", "qty": 1, "at": "10:00", "stop": 101})
        assert status == 200 and out["price"] == price(29)
        status, bad, _ = await post(f"/practice/{sid}/fill", {
            "kind": "exit", "side": "LONG", "qty": 1, "at": "09:55"})
        assert status == 400 and "only moves forward" in bad["error"]
        assert (await post(f"/practice/{out['fill']}x/fill", {}))[0] == 404
        assert (await post("/practice/fill/77/correct", {"qty": 1, "at": "10:05"}))[0] == 404
        status, fixed, _ = await post(f"/practice/fill/{out['fill']}/correct",
                                      {"qty": 2, "at": "10:05", "stop": 101})
        assert status == 200 and fixed["correction_of"] == out["fill"]
        async with s.get(f"{url}/replay/TSLA/{DAY}?until=11:00", headers=auth) as r:
            assert r.status == 200  # a look ahead, then a correction back to 10:30
        status, bad, _ = await post(f"/practice/fill/{fixed['fill']}/correct",
                                    {"qty": 2, "at": "10:30", "stop": 101})
        assert status == 400 and "watched this day's replay to 11:00" in bad["error"]
        async with s.post(f"{url}/practice", data="{}", headers=auth) as r:
            assert r.status == 415
        async with s.get(f"{url}/practice", headers=auth) as r:
            (sess,) = (await r.json())["sessions"]
            assert [f["qty"] for f in sess["fills"]] == [2] and sess["seen"] == "11:00"

    writes(data, go_)
    # the day's replays and the fills, never the days list (GET /replay/TSLA)
    with contextlib.closing(Journal(data)) as j:
        assert [t[11:16] for t in seen(j)] == ["15:00", "15:05", "16:00"]


def replay_golden(data: Path) -> dict:
    with contextlib.closing(Journal(data, now=lambda: NOW)) as j:
        return practice.replay(j, "TSLA", DAY.isoformat(), "10:00")


def sessions_golden(data: Path) -> dict:
    with contextlib.closing(Journal(data, now=Clock(NOW - timedelta(hours=1)))) as j:
        a = go(j, setup="orb", note="first try at the range")["id"]
        first = entry(j, a, "09:50", stop=101.5, target=106)["fill"]
        practice.correct(j, first, {"qty": 8, "at": "10:00", "stop": 101.5, "target": 106})
        leave(j, a, "10:40", qty=8)
        b = go(j, interval="1m")["id"]
        entry(j, b, "11:01", stop=price(91) + 1, side="SHORT", qty=3)
        q = lambda sql, args=(): j.db.execute(sql, args).fetchall()  # noqa: E731
        return practice.view(q, NOW)


GOLDENS = {"replay": replay_golden, "sessions": sessions_golden}


@pytest.mark.parametrize("name", GOLDENS)
def test_goldens_round_trip_and_say_no_banned_word(data, name):
    model = GOLDENS[name](data)
    text = json.dumps(model, indent=2, ensure_ascii=False) + "\n"
    path = CONTRACTS / f"practice.{name}.json"
    if os.environ.get("PH_WRITE_GOLDENS") == "1":
        path.write_bytes(text.encode("utf-8"))
    assert json.loads(path.read_bytes()) == json.loads(text)
    assert model["disclaimer"] == "Analysis and education, not financial advice."
    assert model["label"] == practice.LABEL
    assert not [s for s in strings(model) if BANNED.search(s)]  # keys included
