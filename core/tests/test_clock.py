import logging
from datetime import UTC, date, datetime, timedelta

from powerhouse import clock
from powerhouse.clock import add_trading_days, check_drift, session_state


def utc(*args):
    return datetime(*args, tzinfo=UTC)


def test_day_after_thanksgiving_closes_at_13_et():
    assert session_state("us_equity", utc(2026, 11, 27, 17, 59)) == "regular"  # 12:59 ET
    assert session_state("us_equity", utc(2026, 11, 27, 18, 0)) == "closed"  # 13:00 ET


def test_christmas_is_closed():
    for hour in (10, 15, 20):
        assert session_state("us_equity", utc(2026, 12, 25, hour)) == "closed"


def test_dst_end_2026_11_01():
    # Friday before is EDT (open 13:30 UTC), Monday after is EST (open 14:30 UTC).
    assert session_state("us_equity", utc(2026, 10, 30, 13, 30)) == "regular"
    assert session_state("us_equity", utc(2026, 11, 2, 13, 30)) == "pre"
    assert session_state("us_equity", utc(2026, 11, 2, 14, 30)) == "regular"
    assert session_state("us_equity", utc(2026, 11, 2, 21, 0)) == "post"
    assert session_state("us_equity", utc(2026, 11, 3, 1, 0)) == "closed"  # 20:00 ET


def test_dst_start_2027_03_14():
    # Friday before is EST (open 14:30 UTC), Monday after is EDT (open 13:30 UTC).
    assert session_state("us_equity", utc(2027, 3, 12, 14, 29)) == "pre"
    assert session_state("us_equity", utc(2027, 3, 15, 13, 30)) == "regular"
    assert session_state("us_equity", utc(2027, 3, 15, 20, 0)) == "post"
    assert session_state("us_equity", utc(2027, 3, 15, 8, 0)) == "pre"  # 04:00 EDT


def test_crypto_is_always_regular():
    for t in (utc(2026, 11, 28, 3), utc(2026, 12, 25, 12), utc(2027, 3, 14, 7)):
        assert session_state("crypto", t) == "regular"


def test_forex_week():
    assert session_state("forex", utc(2026, 11, 28, 15)) == "closed"  # Saturday
    assert session_state("forex", utc(2026, 11, 29, 21, 59)) == "closed"  # Sun 16:59 ET
    assert session_state("forex", utc(2026, 11, 29, 23, 0)) == "regular"  # Sun 18:00 ET
    assert session_state("forex", utc(2026, 12, 4, 21, 59)) == "regular"  # Fri 16:59 ET
    assert session_state("forex", utc(2026, 12, 4, 22, 0)) == "closed"  # Fri 17:00 ET


def test_cme_session_spans_midnight():
    assert session_state("cme_futures", utc(2026, 11, 29, 23, 0)) == "regular"  # Sun 17:00 CT
    assert session_state("cme_futures", utc(2026, 11, 25, 22, 30)) == "closed"  # daily halt
    assert session_state("cme_futures", utc(2026, 11, 28, 12)) == "closed"  # Saturday


def test_add_trading_days_across_holidays():
    assert add_trading_days(date(2026, 11, 25), 1) == date(2026, 11, 27)  # skips Thanksgiving
    assert add_trading_days(date(2026, 11, 25), 2) == date(2026, 11, 30)
    assert add_trading_days(date(2026, 12, 24), 1) == date(2026, 12, 28)
    assert add_trading_days(date(2026, 11, 27), -1) == date(2026, 11, 25)
    assert add_trading_days(date(2026, 11, 26), 0) == date(2026, 11, 26)


def test_closes_are_each_sessions_own_with_one_read_of_the_calendar(tmp_path, monkeypatch):
    (tmp_path / "overrides.yaml").write_text(
        'XNYS:\n  "2026-12-22": closed\n  "2026-12-23": {close: "12:00"}\n')
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    frm = date(2026, 12, 18)
    for market in ("XNYS", "XHKG"):  # Christmas, a half day on the 24th, the owner's overrides
        days = [frm + timedelta(days=k) for k in range(14)]
        want = {d: hours[1] for d in days if (hours := clock.regular_hours(d, market))}
        assert clock.closes(frm, days[-1], market) == want and len(want) > 5


def test_overrides_file(tmp_path, monkeypatch):
    (tmp_path / "overrides.yaml").write_text(
        'XNYS:\n  2026-12-31: closed\n  "2026-12-30": {close: "13:00", post: "13:00"}\n'
    )
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    assert session_state("us_equity", utc(2026, 12, 31, 15)) == "closed"
    assert session_state("us_equity", utc(2026, 12, 30, 17, 59)) == "regular"
    assert session_state("us_equity", utc(2026, 12, 30, 18, 0)) == "closed"
    assert add_trading_days(date(2026, 12, 30), 1) == date(2027, 1, 4)  # 12-31 and 1-1 shut


def test_bad_overrides_are_skipped_and_the_calendar_applies(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    overrides = tmp_path / "overrides.yaml"
    overrides.write_text(  # an unquoted time is the int 780, a bad date, a good entry
        'XNYS:\n  2026-12-30: {close: 13:00}\n  "2026-12-32": closed\n  2026-12-31: closed\n'
    )
    with caplog.at_level(logging.ERROR):
        assert session_state("us_equity", utc(2026, 12, 30, 18, 0)) == "regular"
        assert session_state("us_equity", utc(2026, 12, 31, 15)) == "closed"
    assert "2026-12-30" in caplog.text and "2026-12-32" in caplog.text
    overrides.write_text("XNYS: [")  # not YAML at all
    assert session_state("us_equity", utc(2026, 12, 31, 15)) == "regular"


def test_check_drift_warns_over_1s(caplog):
    with caplog.at_level(logging.WARNING):
        assert check_drift(lambda: 0.25) == 0.25
        assert not caplog.records
        assert check_drift(lambda: -1.5) == -1.5
    assert "drift" in caplog.text
