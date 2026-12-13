"""The /analysis me view on synthetic journals, and alert ratings; five goldens are the app's
contract. PH_WRITE_GOLDENS=1 rewrites app/src/contracts/analysis.me.*.json."""

import contextlib
import json
import os
import random
import sqlite3
import statistics
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import pytest
from test_analysis import BANNED, CONTRACTS, NOW, feeds, strings
from test_api import APP, writes
from test_calibration import forecast, prints

from powerhouse import analysis, bars, entries
from powerhouse.clock import NEW_YORK, add_trading_days, end_of_day
from powerhouse.journal import Journal
from powerhouse.posture import NOT_ENOUGH
from powerhouse.router import insert_alert, open_outbox

START = date(2025, 12, 1)
SETUPS = ["breakout"] * 6 + ["pullback"] * 4 + ["gap"] * 2 + ["base"] * 2  # plan i's setup
SKILLS = {0: "VCP screen", 1: "VCP screen", 2: "VCP screen", 3: "VCP screen", 6: "PEAD screen"}
EDGE = {"breakout": 0.4, "pullback": 0.1, "gap": -0.1, "base": 0.0}  # mean R a setup drifts to
OK = dict(finnhub=(4, 300, "ok"), fmp=(3600, 108000, "ok"), coinbase=(3, 600, "ok"))


def ny(d: date, h: int, m: int) -> datetime:
    return datetime.combine(d, time(h, m), NEW_YORK)


def plans(data: Path, j) -> None:
    lines = [f"- {{id: P-{i:02d}, symbol: S{i:02d}, entry: [100, 100.5], stop: 98, setup: "
             f"{s}" + (f", skill: {SKILLS[i]}" if i in SKILLS else "") + "}"
             for i, s in enumerate(SETUPS)]
    (data / "plans.yaml").write_text("\n".join(lines) + "\n")
    j.sync_plans()


def days(first: date, last: date) -> list[date]:
    out, d = [], first
    while d <= last:
        if end_of_day(d):
            out.append(d)
        d += timedelta(days=1)
    return out


def posture(j, at: list, last: date, prob: bool) -> None:
    """One call a session at 08:30 New York, three allowed to one cash priority in runs of
    ten; with prob, a stated % and a +5 close that holds about as often as it says."""
    rng = random.Random(5)
    for k, d in enumerate(days(START, last)):
        at[0] = ny(d, 8, 30)
        allowed = (k // 10) % 4 != 3
        verdict = "new entries allowed" if allowed else "cash priority"
        ceiling = (60, 40, 80)[k % 3] if allowed else 20
        pct = ((55, 65, 75)[k % 3] if allowed else 85 if k % 3 == 0 else 65) if prob \
            else None
        why = f"5 of 5 inputs · by your posture rule · ceiling {ceiling}% · band {ceiling}"
        quote = {"source": "finnhub quote", "fetched_at": at[0].isoformat(),
                 "as_of": at[0].isoformat(), "payload": {"symbol": "SPY", "price": 600.0}}
        cid = j.record_call("posture", "SPY", verdict, why, [quote], [], prob_pct=pct,
                            feed_flags={})
        j.add_outcome_slots(cid, d)
        due = add_trading_days(d, 5)
        if pct and ny(due, 16, 0) < NOW:
            held = rng.random() * 100 < pct
            close = 601.0 if held == allowed else 599.0
            with j.db:
                j.db.execute("UPDATE outcomes SET value = ?, filled_ts = ?, note = 'finnhub"
                             " close' WHERE call_id = ? AND horizon = 5",
                             (close, ny(due + timedelta(days=1), 6, 0).isoformat(), cid))


def took(j, at, pid: str, kind: str, price: float, when: datetime, fees=None) -> None:
    at[0] = when + timedelta(minutes=1)
    body = {"kind": kind, "side": "LONG", "qty": 100, "price": price, "ts": when.isoformat()}
    if fees:
        body["fees"] = fees
    entries.took_it(j, pid, body)


def positions(j, at, monkeypatch, n: int, last: date, blind_tail: int = 0) -> None:
    """n positions, one a day, each closed the same session: every Tuesday at 10:05 New York
    and other days at hours in turn; R drifts by setup. MAE/MFE from a stand-in tape, none
    for the last blind_tail."""
    rng = random.Random(7)
    pick = [(d, (10, 5) if d.weekday() == 1 else ((9, 11, 13, 14, 15)[i % 5], 40))
            for i, d in enumerate(days(START, last)) if d.weekday() == 1 or i % 2 == 0]
    pick = [pick[int(k * len(pick) / n)] for k in range(n)] if n < len(pick) else pick
    tape = {}
    monkeypatch.setattr(bars, "extremes", lambda data, symbol, crypto, start, end, now:
                        tape.get((symbol, start)))
    for k, (d, (h, m)) in enumerate(pick):
        i = k % len(SETUPS)
        r = max(-1.3, min(4.0, rng.gauss(EDGE[SETUPS[i]], 1.1)))
        opened, closed = ny(d, h, m), ny(d, 15, 50)
        if k < len(pick) - blind_tail:
            tape[f"S{i:02d}", opened] = (100 - 2 * rng.uniform(max(0.0, -r), 1.2),
                                         100 + 2 * (max(r, 0) + rng.uniform(0, 0.8)), 40,
                                         "finnhub")
        took(j, at, f"P-{i:02d}", "entry", 100, opened)
        took(j, at, f"P-{i:02d}", "exit", round(100 + (r * 200 + 1) / 100, 2), closed, fees=1)


def alerts(data: Path, j, at) -> None:
    """Halts 40 (36 rated), filings 25 (10 rated), plans 6 unrated, one P0; one re-rating."""
    db = open_outbox(data)
    ids: dict = {"halt": [], "filing": [], "plan": []}
    t0 = datetime(2026, 6, 1, 15, tzinfo=UTC)
    for kind, pr, n in (("halt", "P1", 40), ("filing", "P2", 25), ("plan", "P1", 6)):
        for k in range(n):
            ids[kind].append(insert_alert(db, pr, kind, f"S{k:02d}", f"{kind} {k}", "your "
                                          "watchlist", "Nasdaq", 0, t0 + timedelta(hours=k)))
    insert_alert(db, "P0", "plan", "S01", "stop breached at 98", "your plan P-01", "Finnhub",
                 0, t0)
    db.close()
    at[0] = datetime(2026, 11, 2, 15, tzinfo=UTC)
    for k, rid in enumerate(ids["halt"][:36]):
        entries.rate(j, rid, {"rating": "useful" if k % 4 else "noise"})
    for k, rid in enumerate(ids["filing"][:10]):
        entries.rate(j, rid, {"rating": "noise" if k % 3 else "useful"})
    at[0] += timedelta(hours=1)
    entries.rate(j, ids["halt"][0], {"rating": "useful"})  # a change of mind: newest counts


def build(data: Path, monkeypatch, n: int, last_call: date = NOW.date(), prob=True,
          blind_tail=0, rated=True, overrides=True) -> Path:
    at = [datetime.combine(START - timedelta(days=10), time(12), UTC)]
    with contextlib.closing(Journal(data, now=lambda: at[0])) as j:
        plans(data, j)
        if overrides:
            for i in (12, 13):
                j.record_override(f"P-{i:02d}", "earnings", "small size, earnings priced in")
        posture(j, at, last_call, prob)
        if n:
            positions(j, at, monkeypatch, n, date(2026, 11, 30), blind_tail)
            at[0] = ny(date(2026, 11, 30), 9, 0)
            entries.copy(j, "P-01", {})
            at[0] = ny(date(2026, 11, 30), 17, 0)
            entries.eod(j, {"day": "2026-11-30", "entered": {"P-01": "as_planned"}})
        if rated:
            alerts(data, j, at)
    return data


def regular(data, mp):
    feeds(data, **OK)
    return build(data, mp, 140)


def quiet(data, mp):
    """Six closed positions, no stated %, no alerts, three closed practice positions: every
    group under n 30."""
    feeds(data, **OK)
    build(data, mp, 6, prob=False, rated=False, overrides=False)
    with contextlib.closing(Journal(data)) as j, j.db:
        for k, (stop, out) in enumerate(((99, 102), (99, 98.5), (101, 99))):
            ts = f"2026-11-2{k}T18:00:00+00:00"
            sid = j.db.execute("INSERT INTO practice_sessions(ts, symbol, day, interval, setup)"
                               f" VALUES (?, 'S01', '2026-10-1{k}', '5m', 'breakout')",
                               (ts,)).lastrowid
            side = "SHORT" if stop > 100 else "LONG"
            for kind, at, price in (("entry", "15:00", 100), ("exit", "16:00", out)):
                j.db.execute("INSERT INTO practice_fills(session_id, ts, at, side, kind, qty,"
                             " price, stop) VALUES (?, ?, ?, ?, ?, 10, ?, ?)",
                             (sid, ts, f"2026-10-1{k}T{at}:00+00:00", side, kind, price,
                              stop if kind == "entry" else None))
    return data


def blind(data, mp):
    """Finnhub blind now: the last 3 positions closed with no price on the tape."""
    feeds(data, **{**OK, "finnhub": (310, 300, "blind")})
    return build(data, mp, 40, blind_tail=3)


def stale(data, mp):
    """No posture call since Friday's half day."""
    feeds(data, **OK)
    return build(data, mp, 40, last_call=date(2026, 11, 27))


def cold(data, mp):
    """The owner's stack today: no fills, posture not enough data, no alerts."""
    feeds(data, coinbase=(3, 600, "ok"), kraken=(5, 600, "ok"), halts=(40, 180, "ok"),
          edgar=(65, 180, "idle"))
    at = [NOW - timedelta(days=6)]
    with contextlib.closing(Journal(data, now=lambda: at[0])) as j:
        for k in range(6):
            at[0] = NOW - timedelta(days=6 - k)
            j.record_call("posture", "SPY", NOT_ENOUGH, "2 of 5 inputs", [], [], feed_flags={})
    return data


def scored(data, mp):
    """Regular, plus 43 Time Machine forecasts on TMX: 34 stated 60-69% (target first about as
    often), 6 at 75% (a bucket under n 30), 2 that hit neither side, 1 with no bars (a gap)."""
    regular(data, mp)
    rng = random.Random(9)
    for k, d in enumerate(days(date(2026, 9, 28), date(2026, 11, 30))[:43]):
        p = 62 if k < 34 else 75 if k < 40 else 65
        if k < 40:
            hit = rng.random() * 100 < p
            prints(data, d, [100, 101.5 if hit else 98.5])
        elif k < 42:
            prints(data, d, [100] * 69)  # every bar to 16:00, inside both sides
        with contextlib.closing(Journal(data, now=lambda: ny(d, 10, 20))) as j:
            forecast(j, k, p, d)
    return data


SCENARIOS = {"regular": regular, "quiet": quiet, "blind": blind, "stale": stale, "cold": cold,
             "scored": scored}


def golden(name: str) -> dict:
    return json.loads((CONTRACTS / f"analysis.me.{name}.json").read_bytes())


def rows(model: dict) -> list[dict]:
    cols = model["rows"]
    return [dict(zip(cols, vals)) for vals in zip(*cols.values())]


def chart(model: dict, cid: str) -> dict:
    return next(c for c in model["charts"] if c["id"] == cid)


@pytest.mark.parametrize("name", SCENARIOS)
def test_goldens_round_trip(tmp_path, monkeypatch, name):
    model = analysis.me(SCENARIOS[name](tmp_path, monkeypatch), NOW)
    text = json.dumps(model, indent=2, ensure_ascii=False) + "\n"
    path = CONTRACTS / f"analysis.me.{name}.json"
    if os.environ.get("PH_WRITE_GOLDENS") == "1":
        path.write_bytes(text.encode("utf-8"))
    assert json.loads(text) == model
    assert golden(name) == model


@pytest.mark.parametrize("name", SCENARIOS)
def test_every_point_and_row_has_a_source_and_an_asof(name):
    model = golden(name)
    as_of = datetime.fromisoformat(model["as_of"])
    for c in model["charts"]:
        assert c["headline"] and c["state"] in ("ok", "partial", "empty")
        for s in c["series"]:
            assert len(s["v"]) == len(s["asof"]) == len(s["flag"] or s["v"])
            for i in range(len(s["v"])):
                src = model["sources"][s["srcs"][i] if s["srcs"] else s["src"]]
                assert src["label"] and src["age"]
                assert as_of >= datetime.fromisoformat(s["asof"][i])
    for r in rows(model):
        assert model["sources"][r["src"]]["age"] and datetime.fromisoformat(r["asof"])
        assert r["mae_src"] is None or model["sources"][r["mae_src"]]["age"]


@pytest.mark.parametrize("name", SCENARIOS)
def test_no_group_value_under_n_30(name):
    for c in golden(name)["charts"]:
        for s in c["series"]:
            if "n" in s and s["unit"] not in ("count",):
                for v, n, f in zip(s["v"], s["n"], s["flag"] or [0] * len(s["v"])):
                    assert (v is None) == (n < 30) and (f == 3) == (n < 30)


def test_no_string_has_a_banned_word_and_minus_is_u2212():
    said = [s for name in SCENARIOS for s in strings(golden(name))]
    assert [s for s in said if BANNED.search(s)] == []
    assert not [s for s in said if " -" in s or s.startswith("-")]
    assert golden("regular")["disclaimer"] == "Analysis and education, not financial advice."


def test_r_math_matches_entries_positions(tmp_path, monkeypatch):
    model = analysis.me(regular(tmp_path, monkeypatch), NOW)
    with contextlib.closing(sqlite3.connect(tmp_path / "state" / "journal.db")) as db:
        db.row_factory = sqlite3.Row
        q = lambda sql, args=(): db.execute(sql, args).fetchall()  # noqa: E731
        closed = [p for pid in [f"P-{i:02d}" for i in range(len(SETUPS))]
                  for p in entries.positions(q, pid) if p["state"] == "closed"]
    rs = [p["r"] for p in sorted(closed, key=lambda p: p["closed"])]
    assert len(rows(model)) == len(rs) == 140
    assert sorted(r["r"] for r in rows(model)) == sorted(rs)
    eq = chart(model, "me.equity")["series"]
    assert eq[0]["v"][-1] == pytest.approx(sum(rs), abs=1e-3)
    peak, worst = 0.0, 0.0
    cum = 0.0
    for r in rs:
        cum += r
        peak = max(peak, cum)
        worst = min(worst, cum - peak)
    assert min(eq[1]["v"]) == pytest.approx(worst, abs=1e-3)
    hist = chart(model, "me.r_hist")["series"][0]
    assert sum(hist["v"]) == 140 and all(x % 0.5 == 0 for x in hist["x"])
    setups = chart(model, "me.setups")["series"]
    i = setups[1]["y"].index("breakout")
    mine = [r["r"] for r in rows(model) if r["setup"] == "breakout"]
    assert setups[1]["n"][i] == len(mine) == 60
    assert setups[1]["v"][i] == round(statistics.fmean(mine), 2)
    assert setups[0]["v"][i] == round(100 * sum(r > 0 for r in mine) / len(mine))
    gap = setups[1]["y"].index("gap")
    assert (setups[1]["v"][gap], setups[1]["n"][gap]) == (None, 20)
    over = chart(model, "me.overrides")
    assert over["headline"] == ("With a gate override: n 20, under n 30 · Without: mean "
                                + analysis._rr(over["series"][1]["v"][0]) + ", n 120")
    hours = chart(model, "me.entry_time")["series"][0]
    tue = [k for k, (x, y) in enumerate(zip(hours["x"], hours["y"])) if (x, y) == (10, "Tue")]
    assert hours["n"][tue[0]] >= 30 and hours["v"][tue[0]] is not None
    row = next(r for r in rows(model) if r["plan_id"] == "P-01")
    assert row["entered"] == "As planned" and row["setup"] == "breakout"
    assert {r["regime"] for r in rows(model)} == {"new entries allowed", "cash priority"}


def test_calibration_buckets_hold_by_the_plus_5_rule_and_hide_under_30():
    c = chart(golden("regular"), "me.calibration")
    s = c["series"][0]
    assert s["x"] == [50, 60, 70, 80]
    assert all((v is None) == (n < 30) for v, n in zip(s["v"], s["n"]))
    assert s["v"][3] is None and s["n"][3] < 30 and s["flag"][3] == 3
    assert "hidden" in c["headline"]
    assert chart(golden("quiet"), "me.calibration")["state"] == "empty"
    assert chart(golden("stale"), "me.calibration")["headline"].startswith(
        "Stale · last posture call Fri 27 Nov")


def test_time_machine_forecasts_are_scored_once_until_has_passed():
    c = chart(golden("scored"), "me.calibration")
    posture_, tm, brier = c["series"]
    assert posture_ == chart(golden("regular"), "me.calibration")["series"][0]
    assert (tm["id"], tm["x"], tm["n"], tm["w"], tm["src"]) == (
        "timemachine", [60, 70], [34, 6], 10, "timemachine")
    assert tm["v"][0] is not None and tm["v"][1] is None and tm["flag"] == [0, 3]
    assert "Time Machine: Brier 0.22, n 40 · 0 is perfect, 0.25 is a coin flip at 50%" in \
        c["headline"]
    assert (brier["id"], brier["v"], brier["n"], brier["src"]) == ("brier", [0.22], [40],
                                                                    "timemachine")
    assert c["state_text"].endswith("· 2 hit neither side, not scored · 1 with a gap on your"
                                    " tape, not scored")
    assert golden("scored")["sources"]["timemachine"]["state"] == "ok"
    assert golden("regular")["sources"]["timemachine"]["state"] == "no data"


def test_the_setup_scorecard_shows_an_edge_only_from_n_30_with_the_interval_above_0():
    c = chart(golden("regular"), "me.setups")
    e = c["series"][1]
    assert c["headline"] == ("Edge shown: breakout, mean +0.54R, 95% interval +0.26 to +0.81,"
                             " n 60")
    for lo, hi, edge, n in zip(e["lo"], e["hi"], e["edge"], e["n"]):
        assert (lo is None) == (hi is None) == (n < 30)
        assert edge == (n >= 30 and lo > 0)
    assert e["edge"][e["y"].index("pullback")] is False  # n 40, interval from below 0
    assert "lo" not in chart(golden("regular"), "me.regimes")["series"][1]


def test_alerts_count_the_newest_rating_per_watcher():
    c = chart(golden("regular"), "me.ratings")
    useful, noise, share = c["series"]
    k = useful["y"].index("halts")
    assert (useful["v"][k], noise["v"][k], share["n"][k]) == (28, 8, 36)  # J-1 re-rated
    assert share["v"][k] == round(100 * 28 / 36)
    f = useful["y"].index("filings")
    assert share["v"][f] is None and share["n"][f] == 10
    assert c["n"] == 71  # the P0 is not among them


def test_the_ratings_headline_shows_no_split_under_n_30(tmp_path):
    with contextlib.closing(Journal(tmp_path, now=lambda: NOW)) as j:
        db = open_outbox(tmp_path)
        ids = [insert_alert(db, "P1", "halt", f"S{k:02d}", "halted", "why", "Nasdaq", 0,
                            NOW - timedelta(hours=k)) for k in range(40)]
        db.close()
        for k, rid in enumerate(ids[:12]):
            entries.rate(j, rid, {"rating": "useful" if k % 3 else "noise"})
        c, _ = analysis._ratings(tmp_path, lambda sql, a=(): j.db.execute(sql, a).fetchall(),
                                 NOW.date() - timedelta(days=5), NOW.date())
    assert c["headline"] == "40 alerts, n 12 rated · a share needs n 30 rated"
    assert "useful" not in c["headline"] and "noise" not in c["headline"]


def test_practice_has_its_own_line_and_stays_out_of_the_real_charts():
    model = golden("quiet")
    p = chart(model, "me.practice")
    assert p["n"] == 3 and p["headline"].startswith("Practice: n 3, a value needs n 30")
    assert chart(model, "me.equity")["n"] == len(model["rows"]["id"]) == 6
    assert chart(model, "me.setups")["n"] == 6


def test_cold_and_blind_are_honest():
    cold_ = golden("cold")
    assert rows(cold_) == [] and cold_["rows"]["id"] == []
    assert chart(cold_, "me.equity")["headline"] == \
        "No closed positions yet · record fills with Took it"
    assert all(c["state"] == "empty" for c in cold_["charts"])
    b = golden("blind")
    assert b["sources"]["excursions"]["state"] == "blind"
    assert chart(b, "me.mae_mfe")["headline"].startswith("Blind · Finnhub · ")
    assert sum(r["mae_r"] is None for r in rows(b)) == 3
    assert b["banner"].startswith("Blind · Finnhub")


def test_setup_and_skill_are_plan_fields_and_a_change_is_a_new_version(tmp_path):
    with contextlib.closing(Journal(tmp_path)) as j:
        (tmp_path / "plans.yaml").write_text(
            "- {id: P-1, symbol: NVDA, entry: [140, 141], stop: 137}\n")
        j.sync_plans()
        assert (j.plan("P-1")["setup"], j.plan("P-1")["skill"]) == (None, None)
        (tmp_path / "plans.yaml").write_text("- {id: P-1, symbol: NVDA, entry: [140, 141],"
                                             " stop: 137, setup: breakout, skill: VCP screen}\n")
        assert j.sync_plans() == ["P-1"]
        assert (j.plan("P-1")["setup"], j.plan("P-1")["skill"]) == ("breakout", "VCP screen")
        (tmp_path / "plans.yaml").write_text("")
        j.sync_plans()
        assert j.plan("P-1")["stage"] == "invalidated" and j.plan("P-1")["setup"] == "breakout"


def test_an_old_journal_gains_the_plan_columns(tmp_path):
    (tmp_path / "state").mkdir()
    with contextlib.closing(sqlite3.connect(tmp_path / "state" / "journal.db")) as db:
        db.execute("CREATE TABLE plans(id TEXT NOT NULL, written_ts TEXT NOT NULL, symbol TEXT"
                   " NOT NULL, side TEXT NOT NULL, entry_lo REAL NOT NULL, entry_hi REAL NOT"
                   " NULL, stop REAL NOT NULL, target REAL, invalidation TEXT, expiry_day TEXT,"
                   " thesis TEXT, stage TEXT NOT NULL DEFAULT 'watching', version INTEGER NOT"
                   " NULL, PRIMARY KEY(id, version))")
    with contextlib.closing(Journal(tmp_path)) as j:
        (tmp_path / "plans.yaml").write_text(
            "- {id: P-1, symbol: NVDA, entry: [140, 141], stop: 137, setup: gap}\n")
        j.sync_plans()
        (tmp_path / "plans.yaml").write_text("")
        j.sync_plans()
        assert [(r["stage"], r["setup"]) for r in j.db.execute(
            "SELECT * FROM plans ORDER BY version")] == [("watching", "gap"),
                                                         ("invalidated", "gap")]


def test_ratings_are_append_only(tmp_path):
    with contextlib.closing(Journal(tmp_path)) as j:
        db = open_outbox(tmp_path)
        rid = insert_alert(db, "P1", "halt", "NVDA", "halted", "why", "Nasdaq", 0)
        db.close()
        entries.rate(j, rid, {"rating": "noise"})
        with pytest.raises(sqlite3.IntegrityError):
            with j.db:
                j.db.execute("UPDATE alert_ratings SET rating = 'useful'")
        assert entries.labels(lambda sql, a=(): j.db.execute(sql, a).fetchall())[
            "alert_ratings"][0]["rating"] == "noise"


def test_the_rate_route_takes_the_token_the_app_origin_json_and_p1_p2_only(tmp_path):
    Journal(tmp_path).close()
    db = open_outbox(tmp_path)
    p1 = insert_alert(db, "P1", "halt", "NVDA", "halted", "why", "Nasdaq", 0)
    p2 = insert_alert(db, "P2", "filing", "NVDA", "8-K", "why", "EDGAR", 0)
    p0 = insert_alert(db, "P0", "plan", "NVDA", "stop breached at 137", "why", "Finnhub", 0)
    db.close()

    async def go(post, s, url, token):
        path = f"/alert/{p1}/rate"
        async with s.post(url + path, json={"rating": "useful"}) as r:
            assert r.status == 401
        assert (await post(path, {"rating": "useful"}, Origin="https://example.com"))[0] == 403
        async with s.post(url + path, data='{"rating": "useful"}',
                          headers={"Authorization": f"Bearer {token}"}) as r:
            assert r.status == 415
        status, body, headers = await post(path, {"rating": "useful"}, Origin=APP)
        assert status == 200 and body["alert"] == f"alert:{p1}" and body["rated"] == "useful"
        assert headers["Access-Control-Allow-Origin"] == APP
        assert (await post(f"/alert/alert:{p2}/rate", {"rating": "noise"}))[0] == 200
        assert (await post(path, {"rating": "noise"}))[0] == 200  # a correction: a new row
        assert (await post(f"/alert/{p0}/rate", {"rating": "useful"}))[:2] == (
            400, {"error": "Only a P1 or P2 alert can be rated."})
        assert (await post("/alert/999/rate", {"rating": "useful"}))[:2] == (
            404, {"error": "No such alert."})
        assert (await post("/alert/x/rate", {"rating": "useful"}))[0] == 404
        for bad in ({"rating": "great"}, {}, {"rating": "useful", "why": 1}, ["useful"]):
            assert (await post(path, bad))[0] == 400
        async with s.get(f"{url}/today", headers={"Authorization": f"Bearer {token}"}) as r:
            model = await r.json()
        got = {x["id"]: x.get("rating", "absent")
               for x in model["needs_you"] + model["since"]["items"]}
        # The newest rating per P1 or P2 alert, where the Useful/Noise buttons draw; none on P0.
        assert got == {f"alert:{p1}": "noise", f"alert:{p2}": "noise", f"alert:{p0}": "absent"}

    writes(tmp_path, go)
    with contextlib.closing(sqlite3.connect(tmp_path / "state" / "journal.db")) as db:
        assert db.execute("SELECT outbox_id, rating, source FROM alert_ratings ORDER BY id"
                          ).fetchall() == [(p1, "useful", "app"), (p2, "noise", "app"),
                                           (p1, "noise", "app")]
