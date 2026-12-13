"""Calibration of Time Machine forecasts and the setup scorecard (D5), on synthetic bars and
journals: no network."""

import contextlib
import json
import random
import statistics
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from powerhouse import analysis, timemachine
from powerhouse.clock import NEW_YORK
from powerhouse.journal import Journal
from powerhouse.tape import Tape

AT = datetime(2026, 11, 2, 10, 15, tzinfo=NEW_YORK).astimezone(UTC)
UNTIL = datetime(2026, 11, 2, 16, 0, tzinfo=NEW_YORK).astimezone(UTC)
STEP = timedelta(minutes=5)


def bar(k: int, lo: float, hi: float, start=AT) -> dict:
    s = start + k * STEP
    return {"start": s.isoformat(), "asof": (s + STEP).isoformat(), "o": 100, "h": hi, "l": lo,
            "c": 100}


def flat(n: int) -> list:
    return [bar(k, 99.5, 100.5) for k in range(n)]


# --- the actual outcome -------------------------------------------------------------------

def test_target_or_stop_whichever_first_and_the_stop_first_inside_one_bar():
    act = lambda bs, side="LONG", stop=99, target=101: timemachine.actual(  # noqa: E731
        bs, AT, UNTIL, side, stop, target)
    assert act(flat(3) + [bar(3, 99.5, 101.2)]) == "target"
    assert act(flat(3) + [bar(3, 98.9, 100.5), bar(4, 99.5, 101.5)]) == "stop"
    assert act(flat(3) + [bar(3, 98.9, 101.2)]) == "stop"  # both in one bar: the stop
    assert act([bar(0, 98.9, 101.2)], "SHORT", 101, 99) == "stop"
    assert act([bar(0, 98.9, 100.5)], "SHORT", 101, 99) == "target"
    hit = flat(3) + [bar(3, 99.5, 101.2)]  # the target bar closes at AT + 4 STEP
    assert timemachine.actual(hit, AT, UNTIL, "LONG", 99, 101, AT + 4 * STEP) == "hindsight"
    assert timemachine.actual(hit, AT, UNTIL, "LONG", 99, 101, AT + 4 * STEP - timedelta(
        seconds=1)) == "target"


def test_neither_needs_every_bar_to_until_and_a_gap_or_a_short_tape_is_pending():
    n = (UNTIL - AT) // STEP  # 69 bars after the entry bar
    act = lambda bs: timemachine.actual(bs, AT, UNTIL, "LONG", 99, 101)  # noqa: E731
    assert act(flat(n)) == "neither"
    assert act(flat(n - 1)) is None  # the tape stops before until
    gap = flat(5)[:2] + flat(5)[3:] + [bar(5, 99.5, 101.5)]
    assert act(gap) is None  # a missing bar before either side: unknown
    assert act(flat(2) + [bar(2, 99.5, 101.5)] + [bar(4, 99.5, 100)]) == "target"
    early = [bar(-1, 90, 110)] + flat(n) + [bar(n, 90, 110)]  # the entry bar, a bar after until
    assert act(early) == "neither"


def test_brier_by_hand():
    pairs = [(70, True), (40, False), (90, False)]
    assert timemachine.brier(pairs) == pytest.approx((0.09 + 0.16 + 0.81) / 3)
    assert timemachine.brier([(50, True), (50, False)]) == pytest.approx(0.25)
    assert timemachine.brier([]) is None


# --- forecasts from the journal and the tape ----------------------------------------------

def forecast(j, k: int, prob: float, day: date, side="LONG", plan=None) -> None:
    at = datetime.combine(day, datetime.min.time().replace(hour=10, minute=15), NEW_YORK)
    until = datetime.combine(day, datetime.min.time().replace(hour=16), NEW_YORK)
    j.record_call("timemachine", "TMX", "lean", json.dumps({
        "plan": plan or f"TM-{k}", "version": 1, "at": at.astimezone(UTC).isoformat(),
        "status": "ok", "side": side, "entry": 100, "stop": 99, "target": 101,
        "until": until.astimezone(UTC).isoformat(),
        "prob_event": {"what": "target before stop of replays that hit one",
                       "stop_first_in_bar": True, "until": until.astimezone(UTC).isoformat()}}),
        [], [], prob_pct=prob)


def prints(data: Path, day: date, prices: list) -> None:
    """One Finnhub print a 5-minute bar from the 10:15 bar on."""
    t = Tape(data)
    start = datetime.combine(day, datetime.min.time().replace(hour=10, minute=15), NEW_YORK)
    for k, p in enumerate(prices):
        ts = start + k * STEP + timedelta(seconds=30)
        t.append("finnhub", "trade", "TMX", ts.isoformat(), {"p": p, "s": "TMX", "v": 10},
                 (ts + timedelta(milliseconds=500)).isoformat())
    t.close()


def test_neither_is_counted_pending_is_never_scored_and_a_repeat_is_dropped(tmp_path,
                                                                           monkeypatch):
    d0, d1, d2, d3, d4 = (date(2026, 10, 30), date(2026, 11, 2), date(2026, 11, 3),
                          date(2026, 11, 4), date(2026, 11, 5))
    prints(tmp_path, d1, [100, 101.5])  # the target bar closes at 10:25
    prints(tmp_path, d2, [100] * 69)
    prints(tmp_path, d3, [100, 98.5])
    now = datetime(2026, 11, 5, 18, 0, tzinfo=UTC)  # 13:00 New York: d4's until is ahead
    clock = [now]
    with contextlib.closing(Journal(tmp_path, now=lambda: clock[0])) as j:
        def made(k, prob, day, hh=10, mm=20, plan=None):
            clock[0] = datetime.combine(day, datetime.min.time().replace(hour=hh, minute=mm),
                                        NEW_YORK)
            forecast(j, k, prob, day, plan=plan)
        made(0, 50, d0)  # no bars on the tape that day: a gap, final once until has passed
        made(1, 70, d1)
        made(1, 20, d1)  # the same plan version and entry: only the first counts
        made(6, 80, d1, 10, 30)  # made after the 10:25 target bar closed: hindsight
        made(2, 60, d2)
        made(3, 55, d3)
        made(4, 65, d4)
        made(5, 65, date(2026, 11, 6))
        clock[0] = now
        j.record_call("timemachine", "TMX", "refused", json.dumps({"status": "refused"}), [], [])
        q = lambda sql, a=(): j.db.execute(sql, a).fetchall()  # noqa: E731
        calls = []
        real = analysis.intraday.bars_until
        monkeypatch.setattr(analysis.intraday, "bars_until",
                            lambda *a, **k: calls.append(a) or real(*a, **k))
        frm, to = date(2026, 10, 29), date(2026, 11, 6)
        tm = analysis._forecasts(tmp_path, q, frm, to, now)
        assert analysis._forecasts(tmp_path, q, frm, to, now) == tm
        assert len(calls) == 5  # once per forecast whose until has passed, then memoized
        scored, neither, pending, gaps, hindsight = tm
        assert [(p, y) for p, y, _ in scored] == [(70, True), (55, False)]
        assert (neither, pending, gaps, hindsight) == (1, 2, 1, 1)
        assert scored[0][2] == "2026-11-02T21:00:00+00:00"  # known at until, never before
        c = analysis._calibration(q, frm, to, None, tm)
    s = c["series"][-1]
    assert (s["id"], s["x"], s["n"], s["v"], s["flag"]) == (
        "timemachine", [50, 70], [1, 1], [None, None], [3, 3])
    assert c["headline"].endswith("Time Machine: n 2 scored, a Brier score needs n 30")
    assert "Brier 0" not in c["headline"]
    assert c["state_text"].endswith(
        "1 hit neither side, not scored · 1 stated after a side was hit, not scored · 1 with a"
        " gap on your tape, not scored · 2 pending, never estimated")


def test_brier_and_a_bucket_show_from_n_30_only():
    rng = random.Random(3)
    until = "2026-11-02T21:00:00+00:00"
    q = lambda sql, a=(): []  # noqa: E731
    pts = [(65, rng.random() < 0.65, until) for _ in range(29)]
    c = analysis._calibration(q, date(2026, 11, 1), date(2026, 11, 6), None, (pts, 0, 0, 0, 0))
    assert c["series"][-1]["v"] == [None] and "Brier" not in c["headline"].replace(
        "a Brier score needs", "")
    assert "brier" not in [s["id"] for s in c["series"]]
    pts.append((65, True, until))
    c = analysis._calibration(q, date(2026, 11, 1), date(2026, 11, 6), None, (pts, 0, 0, 0, 0))
    s = c["series"][-2]
    assert s["n"] == [30] and s["v"] == [round(100 * sum(y for _, y, _ in pts) / 30)]
    score = statistics.fmean((0.65 - y) ** 2 for _, y, _ in pts)
    assert c["headline"].endswith(f"Time Machine: Brier {score:.2f}, n 30 · 0 is perfect,"
                                  " 0.25 is a coin flip at 50%")
    assert c["series"][0]["id"] == "buckets"  # the posture series stays first, as it was
    b = c["series"][-1]  # the score as data, not only words
    assert (b["id"], b["v"], b["n"], b["asof"]) == ("brier", [round(score, 2)], [30], [until])


# --- the setup scorecard ------------------------------------------------------------------

def positions(rs: list, setup="orb", **extra) -> list:
    return [{"r": r, "setup": setup, "asof": "2026-11-02T21:00:00+00:00", **extra} for r in rs]


def scorecard(rows: list) -> dict:
    return analysis._bars("me.setups", "By setup", "setup", rows, lambda r: r["setup"], "none",
                          scorecard=True)


def test_the_bootstrap_is_seeded_and_hand_checkable():
    assert analysis._interval([0.5] * 30) == (0.5, 0.5)
    rs = [0.0, 1.0] * 20  # mean 0.5, standard error 0.5 / sqrt(40) = 0.079
    lo, hi = analysis._interval(rs)
    assert analysis._interval(rs) == (lo, hi)
    assert lo == pytest.approx(0.5 - 1.96 * 0.079, abs=0.03)
    assert hi == pytest.approx(0.5 + 1.96 * 0.079, abs=0.03)


def test_edge_needs_n_30_and_an_interval_above_0():
    rng = random.Random(11)
    up = [round(rng.gauss(0.6, 0.5), 2) for _ in range(30)]
    s = scorecard(positions(up[:29]))["series"][1]
    assert (s["lo"], s["hi"], s["edge"]) == ([None], [None], [False])  # n 29
    c = scorecard(positions(up) + positions([0.3, -0.3] * 20, "gap"))
    s = c["series"][1]
    orb, gap = s["y"].index("orb"), s["y"].index("gap")
    assert s["edge"][orb] and s["lo"][orb] > 0 and s["hi"][orb] > s["lo"][orb]
    assert not s["edge"][gap] and s["lo"][gap] <= 0
    lo, hi = analysis._interval(up)
    assert c["headline"] == (f"Edge shown: orb, mean {analysis._rr(statistics.fmean(up))}, 95%"
                             f" interval {analysis._signed(lo, 2)} to {analysis._signed(hi, 2)},"
                             " n 30")
    none = scorecard(positions([0.3, -0.3] * 20, "gap"))
    assert none["headline"].endswith(
        " · no setup shows an edge yet (needs n 30 and an interval above 0)")
    assert "trade" not in json.dumps(c).lower()


def test_practice_positions_never_count_toward_an_edge():
    rng = random.Random(11)
    up = [round(rng.gauss(0.6, 0.5), 2) for _ in range(30)]
    plain = scorecard(positions(up))
    assert scorecard(positions(up, practice=False)) == plain  # untagged today: a no-op
    assert plain["series"][1]["edge"] == [True]
    one = positions(up[:29]) + positions(up[29:], practice=True)
    assert scorecard(one)["series"][1]["edge"] == [False]  # 29 that count
