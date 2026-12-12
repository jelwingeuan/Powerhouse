"""The Time Machine on synthetic tapes: the replay, the refusals, the journalled call and the
view. Three goldens are the app's contract: PH_WRITE_GOLDENS=1 rewrites
app/src/contracts/analysis.timemachine.*.json.
"""

import contextlib
import json
import os
import random
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from powerhouse import analysis, api, timemachine
from powerhouse.clock import NEW_YORK, add_trading_days
from powerhouse.journal import Journal
from powerhouse.tape import Tape
from test_analysis import APP, BANNED, CONTRACTS, serve, strings

DAY = date(2026, 12, 1)  # a Tuesday; the Friday before (27 Nov) is a 1 p.m. half day
NOW = datetime(2026, 12, 1, 16, 0, tzinfo=UTC)  # 11:00 New York
AT = datetime(2026, 12, 1, 10, 15, tzinfo=NEW_YORK)  # the 10:10 bar's close: bar 8


class Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz)


def walk(rnd: random.Random, n: int, p: float) -> list:
    out = []
    for _ in range(n):
        o, c = p, round(p * (1 + rnd.gauss(0, 0.003)), 2)
        out.append((o, round(max(o, c) * (1 + abs(rnd.gauss(0, 0.0015))), 2),
                    round(min(o, c) * (1 - abs(rnd.gauss(0, 0.0015))), 2), c))
        p = c
    return out


def tape(data: Path, sessions: int, symbol="EXMP", seed=7, today_bars=12) -> dict:
    """`sessions` trading days of 5-minute bars before DAY (a half day has 42), then DAY's
    first today_bars. Four prints a bar, each received half a second after its stamp."""
    rnd = random.Random(seed)
    t = Tape(data)
    days = [add_trading_days(DAY, -k) for k in range(sessions, 0, -1)] + [DAY]
    out, p = {}, 100.0
    for d in days:
        n = today_bars if d == DAY else 42 if d == date(2026, 11, 27) else 78
        bars = out[d] = walk(rnd, n, p)
        p = bars[-1][3]
        open_ = datetime.combine(d, datetime.min.time().replace(hour=9, minute=30), NEW_YORK)
        for i, bar in enumerate(bars):
            for s, price in zip((0, 60, 120, 299), bar):
                ts = open_ + timedelta(minutes=5 * i, seconds=s)
                t.append("finnhub", "trade", symbol, ts.isoformat(), {"p": price, "s": symbol,
                                                                        "v": 100},
                         (ts + timedelta(milliseconds=500)).isoformat())
    t.close()
    return out


def crypto_tape(data: Path, days: int, symbol="BTC-USD", seed=3) -> None:
    """One Coinbase tick a five-minute bar, `days` whole UTC days before DAY and DAY to 12:00."""
    rnd = random.Random(seed)
    t, p = Tape(data), 60000.0
    start = datetime.combine(DAY - timedelta(days=days), datetime.min.time(), UTC)
    for i in range(days * 288 + 144):
        ts = start + timedelta(minutes=5 * i, seconds=30)
        p = round(p * (1 + rnd.gauss(0, 0.002)), 2)
        t.append("coinbase", "ticker", symbol, ts.isoformat(), {"price": p},
                 (ts + timedelta(milliseconds=500)).isoformat())
    t.close()


def plan(data: Path, written=datetime(2026, 11, 30, 13, 0, tzinfo=UTC), **p) -> dict:
    with contextlib.closing(Journal(data, now=lambda: written)) as j:
        (data / "plans.yaml").write_text(json.dumps([{"id": "T-1", "symbol": "EXMP", **p}]))
        j.sync_plans()
        return j.plan(p.get("id", "T-1"))


def reel(data: Path, sessions=22, **extra) -> dict:
    """The tape and a LONG plan entering at the 10:10 bar's close, 1R either side."""
    bars = tape(data, sessions)
    entry = bars[DAY][8][3]
    return plan(data, entry=entry, stop=round(entry - 0.6, 2), target=round(entry + 0.6, 2),
                trigger={"setup": "orb", "or_minutes": 15, "interval": "5m"}, **extra)


def run(data, p, entry=None, at=AT, now=NOW, **kw):
    return timemachine.replay(data, p, now, entry or p["entry_lo"], at.astimezone(UTC),
                              **{"replays": 400, **kw})


def test_same_seed_same_numbers_and_another_seed_others(tmp_path):
    p = reel(tmp_path)
    a, used = run(tmp_path, p)
    assert run(tmp_path, p)[0] == a
    assert run(tmp_path, p, seed=7)[0]["mc"]["bands"] != a["mc"]["bands"]
    m = a["mc"]
    assert (m["replays"], m["seed"], m["window"], m["until"], m["bars_left"]) == (
        400, 19, 2, "16:00", 69)
    assert m["p_target"] + m["p_stop"] + m["p_neither"] == pytest.approx(1)
    assert m["bands"][0] == [p["entry_lo"]] * 5 and len(m["bands"]) == len(m["band_times"]) == 70
    assert m["band_times"][0] == AT.astimezone(UTC).isoformat()
    assert a["verdict"] == timemachine.verdict(m) and a["history"]["rule"]["setup"] == "orb"
    assert [u[0] for u in used].count("pool") == a["sessions"]["n"] == 21  # 22 less the half day


def test_a_bar_touching_both_counts_as_the_stop_long_and_short():
    pool = [[(1.0, 1.1, 0.9, 1.0)]] * 78
    for side, stop, target in (("LONG", 95, 105), ("SHORT", 105, 95)):
        mc = timemachine.simulate(pool, 100, stop, target, 8, 77, 50, side=side)
        assert (mc["p_stop"], mc["p_target"], mc["avg_R"]) == (1.0, 0.0, -1.0)


def test_a_short_mirrors_the_long():
    down = [[(1.0, 1.0, 0.99, 0.99)]] * 78  # every bar falls 1%
    short = timemachine.simulate(down, 100, 101, 98, 8, 77, 50, side="SHORT")
    long = timemachine.simulate(down, 100, 98, 101, 8, 77, 50, side="LONG")
    assert (short["p_target"], short["r_at_target"], long["p_stop"]) == (1.0, 2.0, 1.0)
    assert timemachine.verdict(short).startswith("Strongly toward the target")
    rows = [{"o": 10, "h": 10.2, "l": 9.8, "c": 10}] * 3 + [{"o": 10, "h": 10, "l": 9.6,
                                                              "c": 9.7}] * 75
    rule = {"setup": "orb", "or_minutes": 15, "stop_rule": "or_high", "target_r": 1.0}
    h = timemachine.history_replay([("2026-11-30", rows)], rule, 77, "SHORT")
    assert h["trades"][0] == {"date": "2026-11-30", "time": "9:50 AM", "entry": 9.7,
                                   "stop": 10.2, "target": 9.2, "outcome": "close", "R": 0.0}


def test_fewer_than_20_full_sessions_is_refused(tmp_path):
    p = reel(tmp_path, sessions=6)  # the half day is one of them
    with pytest.raises(timemachine.Refused) as e:
        run(tmp_path, p)
    assert str(e.value) == ("the Time Machine needs 20 full sessions of your own recorded bars;"
                            " you have 5 for EXMP before 2026-12-01")


def test_the_entry_bar_must_be_on_the_tape_and_closed_by_now(tmp_path):
    p = reel(tmp_path)
    late = datetime(2026, 12, 1, 10, 30, tzinfo=NEW_YORK)  # today's tape stops at the 10:25 bar
    for at, now in ((late + timedelta(minutes=5), NOW), (AT, AT - timedelta(seconds=1))):
        with pytest.raises(timemachine.Refused, match="the entry is not in the data"):
            run(tmp_path, p, at=at, now=now)
    with pytest.raises(timemachine.Refused, match="not the close of a 5-minute bar"):
        run(tmp_path, p, at=AT + timedelta(minutes=2))


def test_half_days_are_left_out_and_later_bars_are_never_read(tmp_path):
    p = reel(tmp_path)
    doc, used = run(tmp_path, p)
    assert "2026-11-27" in doc["sessions"]["left_out"]
    assert "2026-11-27" not in [u[1] for u in used]
    assert doc["sessions"]["to"] == "2026-11-30"
    assert used[-1][0] == "entry" and used[-1][2][0]["asof"] == AT.astimezone(UTC).isoformat()
    # the bars after the entry are on the tape but change nothing
    other = tmp_path / "cut"
    other.mkdir()
    tape(other, 22, today_bars=9)
    assert run(other, p)[0] == doc


def test_until_is_flat_by(tmp_path):
    p = reel(tmp_path, flat_by="15:55")
    m = run(tmp_path, p)[0]["mc"]
    assert (m["until"], m["bars_left"], m["band_times"][-1]) == (
        "15:55", 68, "2026-12-01T20:55:00+00:00")


def test_crypto_replays_utc_days_of_288_bars(tmp_path):
    crypto_tape(tmp_path, 21)
    p = plan(tmp_path, symbol="BTC-USD", entry=61000, stop=60500, target=61500,
             trigger={"setup": "level", "level": 60000, "interval": "5m"})
    entry = 61000.0
    doc, _ = timemachine.replay(tmp_path, p, NOW, entry, datetime(2026, 12, 1, 12, tzinfo=UTC),
                                replays=100)
    m = doc["mc"]
    assert (m["until"], m["bars_left"], doc["sessions"]["n"]) == ("24:00", 144, 21)
    assert doc["sessions"]["srcs"] == ["coinbase"]
    assert (doc["history"]["rule"], doc["history"]["note"]) == (
        None, "a level is this day's price: past sessions are not replayed against it")
    assert "the end of the UTC day" in timemachine.verdict(m | {"p_target": 0, "p_stop": 0})


def test_a_crypto_run_is_shown_on_the_utc_clock(tmp_path):
    crypto_tape(tmp_path, 21)
    plan(tmp_path, symbol="BTC-USD", entry=61000, stop=60500, target=61500)
    p = plan(tmp_path, id="T-2", symbol="BTC-USD", entry=61000, stop=60500, target=61500)
    with contextlib.closing(Journal(tmp_path, now=lambda: NOW)) as j:
        timemachine.record(j, tmp_path, p, timemachine.options(
            {"entry": 61000, "at": "2026-12-01T12:00", "replays": 100}), NOW)
    model = analysis.timemachine(tmp_path, NOW, plan_id="T-2")
    assert model["tz"] == "UTC" and model["timemachine"]["state"] == "ok"
    assert model["charts"][1]["title"] == "Price at the end of the UTC day"


def test_the_history_keeps_to_the_entry_window_and_min_volume_x():
    rows = [{"o": 10, "h": 10.2, "l": 9.8, "c": 10, "v": 100}] + [
        {"o": 10, "h": 10.5, "l": 10, "c": 10.4, "v": 50}] * 3 + [
        {"o": 10.4, "h": 10.6, "l": 10.3, "c": 10.5, "v": 300}] * 74
    rule = {"setup": "orb", "or_minutes": 5, "stop_rule": "or_low", "target_r": 1.0}
    day = [("2026-11-30", rows)]
    assert timemachine.history_replay(day, rule, 77)["trades"][0]["time"] == "9:40 AM"
    window = timemachine.entry_slots({}, DAY)
    assert window == (2, 71)
    assert timemachine.history_replay(day, rule, 77, window=window)["trades"][0]["time"] == (
        "9:45 AM")
    loud = timemachine.history_replay(day, rule | {"min_volume_x": 2}, 77, window=window)
    assert loud["trades"][0]["time"] == "9:55 AM"  # 3x the range bar's volume
    assert timemachine.entry_slots({"no_entries_after": "10:00"}, DAY) == (2, 5)


def test_no_trigger_block_no_history(tmp_path):
    bars = tape(tmp_path, 22)
    e = bars[DAY][8][3]
    p = plan(tmp_path, entry=e, stop=round(e - 0.6, 2), target=round(e + 0.6, 2))
    h = run(tmp_path, p)[0]["history"]
    assert (h["rule"], h["note"]) == (None, "the history replay needs a trigger block in the plan")


def journalled(data: Path) -> list:
    with contextlib.closing(sqlite3.connect(data / "state" / "journal.db")) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) | {"inputs": [dict(i) for i in db.execute(
            "SELECT source, payload_json, licence_json FROM inputs WHERE snapshot_id = ?",
            (r["snapshot_id"],))]} for r in db.execute(
            "SELECT * FROM calls WHERE kind = 'timemachine' ORDER BY id")]


def test_the_api_journals_one_call_and_serves_it_with_an_etag(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "datetime", Frozen)
    p = reel(tmp_path)

    async def go(s, url, auth):
        post = f"{url}/timemachine/T-1"
        async with s.post(post, json={}, headers={**auth, "Origin": "https://example.com"}) as r:
            assert r.status == 403
        async with s.post(post, data="{}", headers=auth) as r:
            assert r.status == 415
        for body in ({"entry": 1}, {"replays": 20001}, {"seed": True}, {"size": 1}):
            async with s.post(post, json=body, headers=auth) as r:
                assert r.status == 400, body
        async with s.post(f"{url}/timemachine/T-9", json={}, headers=auth) as r:
            assert r.status == 404
        async with s.post(post, json={}, headers=auth) as r:  # no fired trigger, no entry
            assert r.status == 200
            refused = await r.json()
        async with s.post(post, json={"entry": p["entry_lo"], "at": "2026-12-01T10:15",
                                      "replays": 500}, headers={**auth, "Origin": APP}) as r:
            assert r.status == 200 and r.headers["Access-Control-Allow-Origin"] == APP
            ran = await r.json()
        get = f"{url}/analysis/timemachine/T-1"
        async with s.get(get, headers=auth) as r:
            assert r.status == 200 and await r.json() == ran
            etag = r.headers["ETag"]
        async with s.get(get, headers={**auth, "If-None-Match": etag}) as r:
            assert r.status == 304
        return refused, ran

    refused, ran = serve(tmp_path, go)
    assert refused["timemachine"]["state"] == "refused"
    assert refused["timemachine"]["refusal"] == (
        "the plan's trigger has not fired: give the entry and its time")
    assert ran["timemachine"]["state"] == "ok" and ran["timemachine"]["replays"] == 500
    calls = journalled(tmp_path)
    assert [c["verdict"] for c in calls] == ["refused", ran["timemachine"]["verdict"]]
    c = calls[1]
    r = json.loads(c["reasoning"])
    n = r["counts"]
    assert c["subject"] == "EXMP" and c["prob_pct"] == round(
        100 * n["target"] / (n["target"] + n["stop"]), 2)
    assert r["prob_event"] == {"what": "target before stop of replays that hit one",
                               "stop_first_in_bar": True, "until": "2026-12-01T21:00:00+00:00"}
    assert (r["plan"], r["version"], r["seed"], r["window"], r["origin"]) == ("T-1", 1, 19, 2,
                                                                               "you")
    sources = [i["source"] for i in c["inputs"]]
    assert sources[:2] == ["plan", "rules.yaml"] and sources.count("finnhub 5m session") == 21
    assert sources[-1] == "finnhub 5m bar"
    pool = [json.loads(i["payload_json"]) for i in c["inputs"] if i["source"].endswith("session")]
    assert pool[0]["day"] == r["sessions"]["from"] and pool[0]["bars"] == 78
    assert pool[0]["first_ref"].startswith("tape:finnhub:")
    assert json.loads(c["inputs"][2]["licence_json"])["vendor"] == "finnhub"


def test_a_fired_trigger_is_the_entry(tmp_path):
    p = reel(tmp_path)
    with contextlib.closing(Journal(tmp_path, now=lambda: NOW)) as j:
        j.record_call("trigger", "EXMP", "fired", json.dumps(
            {"plan": "T-1", "version": 1, "trigger": p["trigger"], "day": "2026-12-01",
             "status": "fired", "at": AT.astimezone(UTC).isoformat(), "price": p["entry_lo"]}),
            [], [])
        timemachine.record(j, tmp_path, p, timemachine.options({"replays": 200}), NOW)
    r = json.loads(journalled(tmp_path)[0]["reasoning"])
    assert (r["status"], r["origin"], r["entry"], r["at"]) == (
        "ok", "trigger", p["entry_lo"], AT.astimezone(UTC).isoformat())


def test_one_forecast_an_entry_and_none_after_until(tmp_path):
    p = reel(tmp_path)
    opts = timemachine.options({"entry": p["entry_lo"], "at": "2026-12-01T10:15",
                                "replays": 100})
    late = datetime(2026, 12, 1, 21, 0, tzinfo=UTC)
    with contextlib.closing(Journal(tmp_path, now=lambda: NOW)) as j:
        timemachine.record(j, tmp_path, p, opts, late)  # after until: the outcome is known
        timemachine.record(j, tmp_path, p, opts, NOW)
        timemachine.record(j, tmp_path, p, opts | {"seed": 7}, NOW)  # the same entry again
    calls = journalled(tmp_path)
    assert [c["prob_pct"] is None for c in calls] == [True, False, True]
    assert [c["verdict"] != "refused" for c in calls] == [True] * 3


def test_a_1m_trigger_is_not_the_entry(tmp_path):
    bars = tape(tmp_path, 22)
    e = bars[DAY][8][3]
    p = plan(tmp_path, entry=e, stop=round(e - 0.6, 2), target=round(e + 0.6, 2),
             trigger={"setup": "orb", "or_minutes": 15, "interval": "1m"})
    with contextlib.closing(Journal(tmp_path, now=lambda: NOW)) as j:
        j.record_call("trigger", "EXMP", "fired", json.dumps(
            {"plan": "T-1", "version": 1, "trigger": p["trigger"], "day": "2026-12-01",
             "status": "fired", "at": "2026-12-01T15:17:00+00:00", "price": e}), [], [])
        timemachine.record(j, tmp_path, p, timemachine.options({}), NOW)
    r = json.loads(journalled(tmp_path)[0]["reasoning"])
    assert r["refusal"] == ("the Time Machine replays 5-minute bars and this trigger watches "
                            "1-minute bars: give the entry and its 5-minute bar's close")


# --- the view and its goldens -------------------------------------------------------------

def never(data: Path) -> str:
    reel(data, sessions=2)
    return "T-1"


def refused(data: Path) -> str:
    p = reel(data, sessions=8)
    with contextlib.closing(Journal(data, now=lambda: NOW)) as j:
        timemachine.record(j, data, p, timemachine.options(
            {"entry": p["entry_lo"], "at": "2026-12-01T10:15"}), NOW)
    return "T-1"


def regular(data: Path) -> str:
    p = reel(data, flat_by="15:55")
    with contextlib.closing(Journal(data, now=lambda: NOW)) as j:
        timemachine.record(j, data, p, timemachine.options(
            {"entry": p["entry_lo"], "at": "2026-12-01T10:15", "replays": 2000}), NOW)
    return "T-1"


SCENARIOS = {"never": never, "refused": refused, "regular": regular}


@pytest.mark.parametrize("name", SCENARIOS)
def test_goldens_round_trip(tmp_path, name):
    model = analysis.timemachine(tmp_path, NOW, plan_id=SCENARIOS[name](tmp_path))
    text = json.dumps(model, indent=2, ensure_ascii=False) + "\n"
    path = CONTRACTS / f"analysis.timemachine.{name}.json"
    if os.environ.get("PH_WRITE_GOLDENS") == "1":
        path.write_bytes(text.encode("utf-8"))
    assert json.loads(text) == model
    assert json.loads(path.read_bytes()) == model


@pytest.mark.parametrize("name", SCENARIOS)
def test_every_surface_is_labelled_and_says_no_banned_word(name):
    model = json.loads((CONTRACTS / f"analysis.timemachine.{name}.json").read_bytes())
    assert model["disclaimer"] == "Analysis and education, not financial advice."
    assert model["timemachine"]["label"] == timemachine.LABEL
    assert model["timemachine"]["state"] == name.replace("regular", "ok")
    assert not [s for s in strings(model) if BANNED.search(s)]
    for chart in model["charts"]:
        for s in chart["series"]:
            assert model["sources"][s["src"]]["label"]
