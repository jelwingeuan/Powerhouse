"""Triggers on synthetic tapes: the state machine, the plain ticket and the watcher."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import pytest

from powerhouse import entries, triggers
from powerhouse.clock import NEW_YORK
from powerhouse.journal import Journal
from powerhouse.router import open_outbox
from powerhouse.tape import Tape

DAY = "2026-12-01"  # a Tuesday: 09:30 New York is 14:30 UTC
HALF = "2026-11-27"  # the day after Thanksgiving: closes at 13:00
# (o, h, l, c, v) per five-minute bar from 09:30. The range (09:30-09:40) high is 102.
BARS = [(100, 101, 99, 100.5, 3000), (100.5, 102, 100, 101, 3000), (101, 101.5, 99.5, 100, 3000),
        (100, 101.6, 99.8, 101.5, 2000),   # 09:45: under the high
        (101.5, 103, 101, 101.9, 2000),    # 09:50: a wick over the high, not a close
        (101.9, 102.6, 101.8, 102.5, 900),  # 09:55: closes over it at 10:00, on thin volume
        (102.5, 103.2, 102.4, 103.0, 6000)]  # 10:00: over it again, on heavy volume


def ny(day: str, hhmm: str) -> datetime:
    return datetime.fromisoformat(f"{day}T{hhmm}").replace(tzinfo=NEW_YORK)


def tape(data, symbol="EXMP", day=DAY, bars=BARS, source="finnhub") -> None:
    """Four prints a bar (open, high, low, close), each received a second after its stamp."""
    t = Tape(data)
    start = ny(day, "09:30")
    for i, (o, h, l, c, v) in enumerate(bars):
        for k, p in enumerate((o, h, l, c)):
            ts = start + timedelta(minutes=5 * i, seconds=60 * k + (59 if k == 3 else 0))
            if source == "finnhub":
                payload = {"p": p, "s": symbol, "v": v / 4}
                t.append("finnhub", "trade", symbol, ts.isoformat(), payload,
                         (ts + timedelta(milliseconds=500)).isoformat())
            else:
                t.append("coinbase", "ticker", symbol, ts.isoformat(), {"price": p},
                         (ts + timedelta(milliseconds=500)).isoformat())
    t.close()


def plan(trigger: dict, side="LONG", written=None, symbol="EXMP", **kw) -> dict:
    coin = entries.crypto(symbol)
    return {"id": "T-1", "version": 1, "symbol": symbol, "side": side,
            "stop": 99.0 if side == "LONG" else 103.0, "target": None,
            "trigger": triggers.parse(trigger, coin), "flat_by": None,
            "written_ts": (written or ny(DAY, "08:00")).isoformat(), **kw}


ORB = {"setup": "orb", "or_minutes": 15, "interval": "5m"}


def at(data, p, day, hhmm, rules=None):
    return triggers.state(p, data, ny(day, hhmm), rules)


def test_orb_fires_at_the_bar_close_never_on_the_forming_bar_or_a_wick(tmp_path):
    tape(tmp_path)
    p = plan(ORB)
    assert at(tmp_path, p, DAY, "09:20")["status"] == "waiting"
    forming = at(tmp_path, p, DAY, "09:44")
    assert (forming["status"], forming["why"]) == (
        "waiting", "2 of 3 range bars closed; the range is set at 9:45")
    assert at(tmp_path, p, DAY, "09:56")["why"] == "last close 101.90 (9:50 bar), the range high 102.00"
    assert at(tmp_path, p, DAY, "09:59:59")["status"] == "waiting"  # the 09:55 bar still forms
    st = at(tmp_path, p, DAY, "10:00")
    assert (st["status"], st["at"], st["at_ny"], st["price"], st["level"]) == (
        "fired", "2026-12-01T15:00:00+00:00", "2026-12-01T10:00:00-05:00", 102.5, 102.0)
    assert st["why"] == "the 9:55 bar closed above the range high 102.00"
    assert st["ref"] == st["bar"]["ref"] and st["ref"].startswith("tape:finnhub:")
    assert [b["start_ny"][11:16] for b in st["range"]] == ["09:30", "09:35", "09:40"]
    assert at(tmp_path, p, DAY, "15:45")["at"] == st["at"]  # fired stays fired


def test_min_volume_x_moves_the_trigger(tmp_path):
    tape(tmp_path)
    p = plan(ORB | {"min_volume_x": 1.5})
    st = at(tmp_path, p, DAY, "10:01")
    assert st["status"] == "waiting"
    assert st["why"] == "the 9:55 bar closed above at 102.50 but on 0.30x the range's volume, under your 1.50x"
    st = at(tmp_path, p, DAY, "10:05")
    assert (st["status"], st["price"], st["at_ny"][11:16]) == ("fired", 103.0, "10:05")


def test_level_and_no_entries_before_the_window(tmp_path):
    tape(tmp_path)
    st = at(tmp_path, plan({"setup": "level", "level": 101.7}), DAY, "10:30")
    assert (st["status"], st["at_ny"][11:16], st["price"]) == ("fired", "09:55", 101.9)
    assert st["why"] == "the 9:50 bar closed above your level 101.7"
    under = plan({"setup": "level", "level": 99})  # every close is over it
    early = at(tmp_path, under, DAY, "09:41")
    assert early["status"] == "waiting" and "no entries before 9:45" in early["why"]
    st = at(tmp_path, under, DAY, "09:50")  # the 09:40 bar closes at 09:45, the first allowed
    assert (st["at_ny"][11:16], st["price"]) == ("09:45", 100.0)
    late = at(tmp_path, under, DAY, "09:50", {"no_entries_before": "09:50"})
    assert late["at_ny"][11:16] == "09:50"


def test_a_bar_closed_before_the_plan_was_written_is_not_a_trigger(tmp_path):
    tape(tmp_path)
    st = at(tmp_path, plan(ORB, written=ny(DAY, "10:00:30")), DAY, "10:05")
    assert (st["status"], st["at_ny"][11:16]) == ("fired", "10:05")  # the next close over it


def test_no_breakout_waits_then_expires_at_the_cutoff(tmp_path):
    tape(tmp_path, bars=BARS[:5] + [(101, 101.8, 100.5, 101.2, 2000)] * 12)
    p, rules = plan(ORB), {"no_entries_after": "10:10"}
    assert at(tmp_path, p, DAY, "10:09", rules)["status"] == "waiting"
    st = at(tmp_path, p, DAY, "10:10", rules)
    assert st["status"] == "expired"
    assert st["why"] == "no close above the range high 102.00 by 10:10, the last time for a new entry"
    late = BARS[:5] + [(101, 101.8, 100.5, 101.2, 2000)] * 4 + [(102, 103, 102, 102.9, 9000)]
    tape(tmp_path / "late", bars=late)  # a close over the high at 10:20: past the cutoff
    assert at(tmp_path / "late", p, DAY, "10:30", rules)["status"] == "expired"


def test_a_half_day_moves_the_cutoff_up_with_the_close(tmp_path):
    tape(tmp_path, day=HALF, bars=BARS[:5] + [(101, 101.8, 100.5, 101.2, 2000)] * 30)
    p = plan(ORB, written=ny(HALF, "08:00"))
    assert at(tmp_path, p, HALF, "12:29")["status"] == "waiting"
    st = at(tmp_path, p, HALF, "12:30")
    assert st["status"] == "expired" and st["why"].endswith("by 12:30, the last time for a new "
                                                            "entry (1 p.m. half day)")
    tape(tmp_path / "fires", day=HALF)
    assert at(tmp_path / "fires", p, HALF, "10:00")["at_ny"] == "2026-11-27T10:00:00-05:00"
    assert triggers.flat_at("15:55", datetime(2026, 11, 27).date()).strftime("%H:%M") == "12:55"
    assert triggers.flat_at("12:00", datetime(2026, 11, 27).date()).strftime("%H:%M") == "12:00"
    assert triggers.flat_at("15:55", datetime(2026, 12, 1).date()).strftime("%H:%M") == "15:55"
    assert at(tmp_path, p, "2026-11-26", "10:00")["status"] == "no-data"  # Thanksgiving


def test_a_short_is_the_mirror(tmp_path):
    mirror = [(200 - o, 200 - l, 200 - h, 200 - c, v) for o, h, l, c, v in BARS]
    tape(tmp_path, bars=mirror)
    st = at(tmp_path, plan(ORB, side="SHORT"), DAY, "10:00")
    assert (st["status"], st["price"], st["level"]) == ("fired", 97.5, 98.0)
    assert st["why"] == "the 9:55 bar closed below the range low 98.00"


def test_crypto_fires_on_a_level_with_no_window(tmp_path):
    tape(tmp_path, symbol="BTC-USD", day="2026-12-01", source="coinbase")
    p = plan({"setup": "level", "level": 100.7}, symbol="BTC-USD", stop=90.0)
    st = triggers.state(p, tmp_path, ny(DAY, "09:40"))  # no 09:45 window for crypto
    assert (st["status"], st["at_ny"][11:16], st["price"]) == ("fired", "09:40", 101.0)
    assert st["why"].endswith("crypto: level only, no entry window, on the UTC day")
    assert triggers.state(p, tmp_path, ny(DAY, "09:34"))["status"] == "no-data"
    with pytest.raises(ValueError, match="crypto has no opening range"):
        triggers.parse(ORB, True)
    with pytest.raises(ValueError, match="no volume"):
        triggers.parse({"setup": "level", "level": 1, "min_volume_x": 2}, True)


@pytest.mark.parametrize("raw, why", [
    ({"setup": "orb", "or_minutes": 7}, "whole number of 5m bars"),
    ({"setup": "orb", "interval": "15m"}, "1m or 5m"),
    ({"setup": "level"}, "needs level"),
    ({"setup": "level", "level": 0}, "above 0"),
    ({"setup": "orb", "min_volume_x": -1}, "above 0"),
    ({"setup": "orb", "levle": 3}, "has no 'levle'"),
    ({"setup": "gap"}, "orb or level"),
])
def test_a_bad_trigger_block_is_refused_plainly(raw, why):
    with pytest.raises(ValueError, match=why):
        triggers.parse(raw, False)


def test_defaults_are_filled_so_an_unchanged_block_is_not_a_new_version():
    assert triggers.parse({"setup": "orb"}, False) == triggers.parse(ORB, False) == \
        '{"interval":"5m","or_minutes":15,"setup":"orb"}'
    assert triggers.parse({"setup": "orb", "interval": "1m", "or_minutes": 3}, False)
    assert triggers.parse_flat_by("15:55", False) == "15:55"
    for bad, why in ((955, "needs quotes"), ("16:30", "before 16:00"), ("noon", "in quotes")):
        with pytest.raises(ValueError, match=why):
            triggers.parse_flat_by(bad, False)


def test_the_ticket_is_plain_text_sized_at_the_trigger_price():
    st = {"status": "fired", "price": 364.18}
    p = {"symbol": "TSLA", "side": "LONG", "stop": 358.32, "target": 370.04}
    flat = ny("2026-10-19", "15:55")
    desk = {"budget": 10000, "max_loss_usd": 50}
    assert triggers.ticket(p, st, desk, flat) == \
        "LONG 8 TSLA · stop 358.32 · target 370.04 · flat by 15:55"
    assert triggers.ticket(p, st, {}, None) == ("LONG TSLA · stop 358.32 · target 370.04 · "
                                                "nothing to size against: set budget or "
                                                "max_loss_usd under desk: in rules.yaml")
    assert triggers.ticket(p, {"status": "waiting"}, desk, flat) is None


# --- the watcher ------------------------------------------------------------------------------

def desk(data, yaml_plan: str, when: datetime):
    clock = [when]
    (data / "plans.yaml").write_text(yaml_plan)
    j = Journal(data, now=lambda: clock[0])
    j.sync_plans()
    return j, clock


PLAN = ("- {id: T-1, symbol: EXMP, entry: 102.5, stop: 99, target: 106, flat_by: '15:55',\n"
        "   trigger: {setup: orb, or_minutes: 15, interval: 5m}}\n")


def alerts(outbox) -> list:
    return outbox.execute("SELECT priority, kind, instrument, event, text FROM outbox"
                          " ORDER BY id").fetchall()


LATER = [(103, 103.5, 102.8, 103.1, 4000),  # 10:05: closes over the high again
         (103.1, 103.4, 103, 103.2, 4000)]  # 10:10: and again, closing at 10:15


def view(data, j, now):
    """The trigger as the plan view sees it (analysis._desk's call)."""
    versions = [dict(r) for r in j.db.execute("SELECT * FROM plans WHERE id = 'T-1'"
                                              " ORDER BY version")]
    return triggers.state(versions[-1], data, now, None, triggers.armed(versions))


def test_one_p1_and_one_journal_call_per_trigger_block(tmp_path):
    tape(tmp_path, bars=BARS + LATER)
    j, clock = desk(tmp_path, PLAN, ny(DAY, "08:00"))
    with closing(j), closing(open_outbox(tmp_path)) as outbox:
        row = j.plan("T-1")
        assert (json.loads(row["trigger"])["setup"], row["flat_by"]) == ("orb", "15:55")
        for hhmm in ("09:50", "10:00:02", "10:01", "10:05"):
            clock[0] = ny(DAY, hhmm)
            triggers.watch(tmp_path, clock[0], j, outbox)
        sent = alerts(outbox)
        assert [(a[0], a[1], a[2], a[3]) for a in sent] == [
            ("P1", "plan", "EXMP", "trigger fired at 102.50")]
        assert sent[0][4].startswith("EXMP · trigger fired at 102.50\nyour plan T-1 · orb\nFinnhub · 2s")
        calls = j.db.execute("SELECT * FROM calls WHERE kind = 'trigger'").fetchall()
        assert len(calls) == 1 and calls[0]["verdict"] == "fired"
        why = json.loads(calls[0]["reasoning"])
        assert (why["plan"], why["version"], why["at_ny"], why["price"]) == (
            "T-1", 1, "2026-12-01T10:00:00-05:00", 102.5)
        inputs = j.db.execute("SELECT source, as_of, payload_json, licence_json FROM inputs"
                              " WHERE snapshot_id = ?", (calls[0]["snapshot_id"],)).fetchall()
        bars = [i for i in inputs if i["source"] == "finnhub 5m bar"]
        assert [json.loads(b["payload_json"])["start_ny"][11:16] for b in bars] == [
            "09:30", "09:35", "09:40", "09:55"]
        assert all(json.loads(b["payload_json"])["ref"].startswith("tape:finnhub:") for b in bars)
        assert {json.loads(b["licence_json"])["vendor"] for b in bars} == {"finnhub"}
        # A new target is a new version, not a new trigger: no second alert, the view keeps it.
        (tmp_path / "plans.yaml").write_text(PLAN.replace("target: 106", "target: 107"))
        clock[0] = ny(DAY, "10:06")
        j.sync_plans()
        for hhmm in ("10:06", "10:16"):
            triggers.watch(tmp_path, ny(DAY, hhmm), j, outbox)
            assert view(tmp_path, j, ny(DAY, hhmm))["at_ny"] == "2026-12-01T10:00:00-05:00"
        assert len(alerts(outbox)) == 1
        assert len(j.db.execute("SELECT 1 FROM calls WHERE kind = 'trigger'").fetchall()) == 1


def test_a_new_trigger_block_re_arms(tmp_path):
    tape(tmp_path, bars=BARS + LATER)
    j, clock = desk(tmp_path, PLAN, ny(DAY, "08:00"))
    with closing(j), closing(open_outbox(tmp_path)) as outbox:
        triggers.watch(tmp_path, ny(DAY, "10:01"), j, outbox)
        (tmp_path / "plans.yaml").write_text(PLAN.replace(
            "setup: orb, or_minutes: 15", "setup: level, level: 103.15"))
        clock[0] = ny(DAY, "10:06")
        j.sync_plans()
        assert view(tmp_path, j, ny(DAY, "10:11"))["status"] == "waiting"
        for hhmm in ("10:11", "10:16"):
            triggers.watch(tmp_path, ny(DAY, hhmm), j, outbox)
        assert [a[3] for a in alerts(outbox)] == ["trigger fired at 102.50",
                                                   "trigger fired at 103.20"]
        assert view(tmp_path, j, ny(DAY, "10:16"))["at_ny"] == "2026-12-01T10:15:00-05:00"


def test_a_multi_day_plan_fires_once_a_session(tmp_path):
    day2 = "2026-12-02"
    tape(tmp_path)
    tape(tmp_path, day=day2)
    j, _ = desk(tmp_path, PLAN, ny(DAY, "08:00"))
    with closing(j), closing(open_outbox(tmp_path)) as outbox:
        for day in (DAY, day2):
            for hhmm in ("10:01", "11:00"):
                triggers.watch(tmp_path, ny(day, hhmm), j, outbox)
            assert view(tmp_path, j, ny(day, "11:00"))["at_ny"] == f"{day}T10:00:00-05:00"
        days = outbox.execute("SELECT trading_day FROM outbox ORDER BY id").fetchall()
        assert [d[0] for d in days] == [DAY, day2]
        said = [json.loads(r[0])["day"] for r in j.db.execute(
            "SELECT reasoning FROM calls WHERE kind = 'trigger' ORDER BY id")]
        assert said == [DAY, day2]


def test_a_journal_from_before_triggers_migrates(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    with closing(sqlite3.connect(state / "journal.db")) as old, old:
        old.execute(
            "CREATE TABLE plans(id TEXT NOT NULL, written_ts TEXT NOT NULL, symbol TEXT NOT NULL,"
            " side TEXT NOT NULL CHECK(side IN ('LONG', 'SHORT')), entry_lo REAL NOT NULL,"
            " entry_hi REAL NOT NULL, stop REAL NOT NULL, target REAL, invalidation TEXT,"
            " expiry_day TEXT, thesis TEXT, stage TEXT NOT NULL DEFAULT 'watching'"
            " CHECK(stage IN ('watching', 'near', 'triggered', 'invalidated', 'expired')),"
            " version INTEGER NOT NULL, PRIMARY KEY(id, version))")
        old.execute("INSERT INTO plans(id, written_ts, symbol, side, entry_lo, entry_hi, stop,"
                    " version) VALUES ('T-1', ?, 'EXMP', 'LONG', 102.5, 102.5, 99, 1)",
                    (ny(DAY, "07:00").isoformat(),))
    j, clock = desk(tmp_path, PLAN, ny(DAY, "08:00"))
    with closing(j):
        clock[0] = ny(DAY, "09:00")
        (tmp_path / "plans.yaml").write_text("[]\n")
        j.sync_plans()
        rows = [dict(r) for r in j.db.execute("SELECT * FROM plans ORDER BY version")]
        assert [(r["version"], r["stage"], r["flat_by"]) for r in rows] == [
            (1, "watching", None), (2, "watching", "15:55"), (3, "invalidated", "15:55")]
        assert rows[2]["trigger"] == rows[1]["trigger"] and json.loads(rows[2]["trigger"]) == {
            "setup": "orb", "or_minutes": 15, "interval": "5m"}
        assert (rows[2]["setup"], rows[2]["skill"]) == (None, None)
        j.record_call("trigger", "EXMP", "fired", "{}", [], [])
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            j.db.execute("UPDATE calls SET verdict = 'x'")


def test_expired_is_journalled_once_with_no_alert(tmp_path):
    tape(tmp_path, bars=BARS[:5] + [(101, 101.8, 100.5, 101.2, 2000)] * 8)
    j, _ = desk(tmp_path, PLAN, ny(DAY, "08:00"))
    with closing(j), closing(open_outbox(tmp_path)) as outbox:
        for hhmm in ("10:09", "10:10", "10:11", "12:00"):
            triggers.watch(tmp_path, ny(DAY, hhmm), j, outbox, {"no_entries_after": "10:10"})
        assert alerts(outbox) == []
        verdicts = [r[0] for r in j.db.execute("SELECT verdict FROM calls WHERE kind = 'trigger'")]
        assert verdicts == ["expired"]


def test_nothing_runs_for_plans_without_a_trigger(tmp_path):
    j, _ = desk(tmp_path, "- {id: P-1, symbol: EXMP, entry: 10, stop: 9}\n", ny(DAY, "08:00"))
    with closing(j):
        assert triggers.live(j, ny(DAY, "08:00").date()) == []


def test_flat_by_rings_only_after_took_it_and_moves_up_on_a_half_day(tmp_path):
    for day, ring in ((DAY, "15:55"), (HALF, "12:55")):
        data = tmp_path / day
        data.mkdir()
        j, clock = desk(data, PLAN.replace("trigger: {setup: orb, or_minutes: 15, interval: 5m}",
                                           "thesis: x"), ny(day, "08:00"))
        with closing(j), closing(open_outbox(data)) as outbox:
            before = ny(day, ring) - timedelta(minutes=1)
            triggers.watch(data, before, j, outbox)
            triggers.watch(data, ny(day, ring), j, outbox)
            assert alerts(outbox) == []  # not taken today
            clock[0] = ny(day, "10:00")
            entries.took_it(j, "T-1", {"kind": "entry", "side": "LONG", "qty": 8, "price": 102.5,
                                       "ts": ny(day, "09:58").isoformat()})
            triggers.watch(data, before, j, outbox)
            assert alerts(outbox) == []  # not yet
            for _ in range(2):
                triggers.watch(data, ny(day, ring) + timedelta(seconds=5), j, outbox)
            assert [(a[0], a[3]) for a in alerts(outbox)] == [("P1", f"flat by {ring}")]
