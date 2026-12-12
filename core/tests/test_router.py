import contextlib
from datetime import UTC, datetime, time, timedelta

from powerhouse.health import Health
from powerhouse.router import insert_alert, open_outbox, route_pending

T0 = datetime(2026, 11, 30, 15, 0, tzinfo=UTC)
NEVER_QUIET = {"quiet": (time(0), time(0)), "watchlist": []}
RUN = frozenset()


def statuses(db):
    return db.execute("SELECT priority, instrument, status FROM outbox ORDER BY id").fetchall()


def test_50_duplicate_alerts_make_one(tmp_path):
    with contextlib.closing(open_outbox(tmp_path)) as db:
        ids = [
            insert_alert(db, "P1", "halt", "EXMP", "halted LUDP", "on your watchlist",
                         "Nasdaq halts", 12, T0 + timedelta(seconds=i))
            for i in range(50)
        ]
        assert ids[0] == 1 and ids[1:] == [None] * 49
        route_pending(db, T0 + timedelta(minutes=1), RUN, NEVER_QUIET)
        assert statuses(db) == [("P1", "EXMP", "ready")]
        [(text,)] = db.execute("SELECT text FROM outbox").fetchall()
        assert text == "EXMP · halted LUDP\non your watchlist\nNasdaq halts · 12s\nJ-1"


def test_11_in_10_min_collapse_into_one_storm_alert(tmp_path):
    with contextlib.closing(open_outbox(tmp_path)) as db:
        for i in range(11):
            insert_alert(db, "P1", "plan", f"T{i}", "near your entry", "your plan", "Finnhub", 1,
                         T0 + timedelta(minutes=i))
        now = T0 + timedelta(minutes=10)
        assert route_pending(db, now, RUN, NEVER_QUIET) is True
        insert_alert(db, "P1", "plan", "T11", "near your entry", "your plan", "Finnhub", 1, now)
        assert route_pending(db, now, RUN, NEVER_QUIET) is False  # still the same storm
        rows = statuses(db)
        assert rows.count(("P0", None, "ready")) == 1
        folded = [("P1", f"T{i}", "suppressed") for i in range(12)]
        assert [r for r in rows if r[0] == "P1"] == folded
        [(text,)] = db.execute("SELECT text FROM outbox WHERE kind = 'storm'").fetchall()
        assert text.startswith("possible data problem or market-wide event\n11 signals in 10 min")


def test_a_sustained_storm_raises_one_alert_while_alerts_stay_paused(tmp_path):
    modes = RUN
    with contextlib.closing(open_outbox(tmp_path)) as db:
        for minute in range(60):  # two new P1s a minute for an hour
            now = T0 + timedelta(minutes=minute)
            for k in range(2):
                insert_alert(db, "P1", "plan", f"T{2 * minute + k}", "near your entry", "why",
                             "Finnhub", 1, now)
            if route_pending(db, now, modes, NEVER_QUIET):
                modes = frozenset({"PAUSE_ALERTS"})  # as the core trips it
        storms = db.execute("SELECT status FROM outbox WHERE kind = 'storm'").fetchall()
        assert storms == [("ready",)]
        assert statuses(db)[-1] == ("P1", "T119", "suppressed")  # still folded


def test_five_p1_an_hour_and_a_two_hour_cooldown_per_ticker(tmp_path):
    with contextlib.closing(open_outbox(tmp_path)) as db:
        for i in range(7):
            insert_alert(db, "P1", "plan", f"T{i}", "near your entry", "why", "Finnhub", 1, T0)
        insert_alert(db, "P1", "filing", "T0", "8-K item 2.02", "why", "SEC EDGAR", 1, T0)
        route_pending(db, T0, RUN, NEVER_QUIET)
        assert [r[2] for r in statuses(db)] == ["ready"] * 5 + ["held", "held", "suppressed"]
        db.execute(
            "UPDATE outbox SET status = 'delivered', delivered_ts = ? WHERE status = 'ready'",
            (T0.isoformat(),),
        )
        route_pending(db, T0 + timedelta(minutes=61), RUN, NEVER_QUIET)
        assert [r[2] for r in statuses(db)][5:] == ["ready", "ready", "suppressed"]


def test_your_trigger_and_flat_by_skip_the_cooldown_after_near_your_entry(tmp_path):
    with contextlib.closing(open_outbox(tmp_path)) as db:
        steps = [(T0 + timedelta(minutes=m), event) for m, event in (
            (0, "near your entry"), (30, "trigger fired at 364.18"), (115, "flat by 15:55"),
            (116, "stop breached soon"))]
        for at, event in steps:
            insert_alert(db, "P1", "plan", "EXMP", event, "why", "Finnhub", 1, at)
            route_pending(db, at, RUN, NEVER_QUIET)
            db.execute("UPDATE outbox SET status = 'delivered', delivered_ts = ?"
                       " WHERE status = 'ready'", (at.isoformat(),))
        assert [r[2] for r in statuses(db)] == ["delivered"] * 3 + ["suppressed"]


def test_quiet_hours_hold_p1_until_morning_but_not_p0(tmp_path):
    late = datetime(2026, 11, 30, 23, 0).astimezone()  # 23:00 in the OS local time zone
    cfg = {"quiet": (time(22), time(7)), "watchlist": []}
    with contextlib.closing(open_outbox(tmp_path)) as db:
        insert_alert(db, "P1", "plan", "NVDA", "near your entry", "why", "Finnhub", 1, late)
        insert_alert(db, "P0", "plan", "AAPL", "stop breached at 189.4", "why", "Finnhub", 1, late)
        route_pending(db, late, RUN, cfg)
        assert statuses(db) == [("P1", "NVDA", "held"), ("P0", "AAPL", "ready")]
        route_pending(db, datetime(2026, 12, 1, 7, 0).astimezone(), RUN, cfg)
        assert statuses(db)[0] == ("P1", "NVDA", "ready")


def test_pause_alerts_holds_p1_but_not_p0(tmp_path):
    with contextlib.closing(open_outbox(tmp_path)) as db:
        for p in ("P0", "P1", "P2", "P3"):
            insert_alert(db, p, "plan", f"X{p}", "event", "why", "Finnhub", 1, T0)
        route_pending(db, T0, frozenset({"PAUSE_ALERTS", "PAUSE_LLM"}), NEVER_QUIET)
        assert [r[2] for r in statuses(db)] == ["ready", "held", "held", "suppressed"]


def test_full_stop_routes_nothing(tmp_path):
    with contextlib.closing(open_outbox(tmp_path)) as db:
        insert_alert(db, "P0", "plan", "AAPL", "stop breached at 189.4", "why", "Finnhub", 1, T0)
        assert route_pending(db, T0, frozenset({"FULL_STOP"}), NEVER_QUIET) is False
        assert statuses(db) == [("P0", "AAPL", "queued")]


def test_outbox_migrates_and_health_blind_rows_still_route(tmp_path):
    health = Health(tmp_path, {}, now=lambda: T0)
    health.fail("edgar", "SEC_USER_AGENT rejected (HTTP 403)")  # the old schema, as in M3
    with contextlib.closing(open_outbox(tmp_path)) as db:
        assert statuses(db) == [("P0", None, "suppressed")]  # history: not sent on upgrade
        health.fail("fred", "FRED_API_KEY rejected (HTTP 403)")
        route_pending(db, T0, RUN, NEVER_QUIET)
        assert statuses(db) == [("P0", None, "suppressed"), ("P0", None, "ready")]


def test_an_ack_landing_mid_route_is_not_overwritten(tmp_path, monkeypatch):
    import powerhouse.router as router

    with contextlib.closing(open_outbox(tmp_path)) as db:
        insert_alert(db, "P1", "plan", "AAPL", "event", "why", "Finnhub", 1, T0)
        real = router.route

        def ack_then_route(row, state, now):  # the app acks between the read and the update
            with contextlib.closing(open_outbox(tmp_path)) as app, app:
                app.execute("UPDATE outbox SET status = 'acked' WHERE id = 1")
            return real(row, state, now)

        monkeypatch.setattr(router, "route", ack_then_route)
        route_pending(db, T0, RUN, NEVER_QUIET)
        assert statuses(db) == [("P1", "AAPL", "acked")]
