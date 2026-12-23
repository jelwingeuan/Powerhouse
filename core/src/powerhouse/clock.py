"""Market clock: session_state for every asset class, trading-day maths and NTP drift."""

import logging
import os
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import ntplib
import pandas_market_calendars as mcal
import yaml

log = logging.getLogger(__name__)

NEW_YORK = ZoneInfo("America/New_York")
HONG_KONG = ZoneInfo("Asia/Hong_Kong")
MARKET = {"us_equity": "XNYS", "cme_futures": "CMES", "hk_equity": "XHKG"}
# A schedule column starts the state named here; it lasts until the next column.
STATE_FROM = {"pre": "pre", "market_open": "regular", "market_close": "post",
              "break_start": "closed", "break_end": "regular"}  # HKEX's lunch break
OVERRIDE_COLUMN = {"pre": "pre", "open": "market_open", "close": "market_close", "post": "post"}


@lru_cache
def _calendar(market: str) -> mcal.MarketCalendar:
    # pandas_market_calendars' "NYSE" is XNYS with the pre and post sessions.
    return mcal.get_calendar("NYSE" if market == "XNYS" else market)


@lru_cache(maxsize=64)
def _sessions(market: str, day: date) -> tuple:
    """Sessions labelled day-1 to day+1 as (label, ((column, UTC datetime), ...))."""
    one = timedelta(days=1)
    schedule = _calendar(market).schedule(day - one, day + one, market_times="all")
    return tuple(
        (label.date(), tuple((col, ts.to_pydatetime()) for col, ts in row.items()))
        for label, row in schedule.iterrows()
    )


def _overrides(market: str) -> dict:
    """{session date: "closed" or {schedule column: time}} from overrides.yaml.

    The file is edited by hand, so a bad entry is logged and skipped (the exchange
    calendar applies) rather than breaking session_state and the watchdog with it.
    """
    data_dir = os.environ.get("PH_DATA_DIR")
    path = Path(data_dir) / "overrides.yaml" if data_dir else None
    if path is None or not path.exists():
        return {}
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        entries = dict(doc.get(market) or {})
    except Exception as e:
        log.error("overrides.yaml ignored: %s", e)
        return {}
    parsed = {}
    for k, v in entries.items():
        try:
            if v != "closed":
                v = {OVERRIDE_COLUMN[c]: time.fromisoformat(t) for c, t in v.items()}
            parsed[date.fromisoformat(str(k))] = v
        except Exception as e:
            log.error("overrides.yaml %s %s ignored: %r", market, k, e)
    return parsed


def session_state(asset: str, now: datetime) -> str:
    """"regular", "pre", "post" or "closed" for an asset class at an aware datetime."""
    if asset == "crypto":
        return "regular"
    if asset == "forex":  # Sunday 17:00 to Friday 17:00 New York
        ny = now.astimezone(NEW_YORK)
        late = ny.time() >= time(17)
        shut = ny.weekday() == 5 or (ny.weekday() == 4 and late) or (ny.weekday() == 6 and not late)
        return "closed" if shut else "regular"
    market = MARKET[asset]
    tz = _calendar(market).tz
    overrides = _overrides(market)
    for label, times in _sessions(market, now.astimezone(tz).date()):
        override = overrides.get(label)
        if override == "closed":
            continue
        if override:
            new = {col: datetime.combine(label, t, tz) for col, t in override.items()}
            times = tuple((col, new.get(col, ts)) for col, ts in times)
        for (col, start), (_, end) in zip(times, times[1:]):
            if start <= now < end:
                return STATE_FROM[col]
    return "closed"


def regular_hours(day: date, market: str = "XNYS") -> tuple[datetime, datetime] | None:
    """(open, close) of day's regular session (09:30 to 16:00 ET, 13:00 on a half day, or
    overrides.yaml's times); None when the market is closed that day."""
    override = _overrides(market).get(day)
    if override == "closed":
        return None
    for label, times in _sessions(market, day):
        if label == day:
            hours = dict(times)
            for col in ("market_open", "market_close"):
                if override and col in override:
                    hours[col] = datetime.combine(day, override[col], _calendar(market).tz)
            return hours["market_open"], hours["market_close"]
    return None


def closes(frm: date, to: date, market: str = "XNYS") -> dict[date, datetime]:
    """regular_hours()'s close of each session from frm to to, the calendar read once."""
    schedule = _calendar(market).schedule(frm, to)
    out = {label.date(): ts.to_pydatetime() for label, ts in schedule["market_close"].items()}
    for day, override in _overrides(market).items():
        if override == "closed":
            out.pop(day, None)
        elif day in out and "market_close" in override:
            out[day] = datetime.combine(day, override["market_close"], _calendar(market).tz)
    return out


def end_of_day(day: date, market: str = "XNYS") -> datetime | None:
    """When day's end-of-day sheet is due: 15 minutes after its close (16:15 ET, 13:15 ET on
    a half day, or overrides.yaml's close); None when the market is closed that day."""
    hours = regular_hours(day, market)
    return hours and hours[1] + timedelta(minutes=15)


def add_trading_days(d: date, n: int, market: str = "XNYS") -> date:
    """The n-th trading day after d (before d when n < 0); d itself when n == 0."""
    span = timedelta(days=2 * abs(n) + 10)
    closed = {k for k, v in _overrides(market).items() if v == "closed"}
    days = [
        x.date()
        for x in _calendar(market).valid_days(d - span, d + span, tz=None)
        if x.date() not in closed
    ]
    if n >= 0:
        return ([d] + [x for x in days if x > d])[n]
    return [x for x in days if x < d][n]


def _ntp_offset() -> float:
    return ntplib.NTPClient().request("pool.ntp.org", version=3, timeout=5).offset


def check_drift(get_offset=None) -> float:
    """Local clock offset from NTP in seconds; logs a warning over 1 s."""
    offset = (get_offset or _ntp_offset)()
    if abs(offset) > 1:
        log.warning("clock drift %.2f s against NTP", offset)
    return offset
