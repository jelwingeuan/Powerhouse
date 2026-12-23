"""The owner's moomoo lists and moomoo's earnings calendar, read from their own OpenD.

Reads only: nothing here changes a list. refresh() stores the HK and US stocks and ETFs of the
owner's watchlist groups in state/moomoo_watchlist.json, {ts, symbols: [{symbol, name}], groups:
[{name, symbols}]}, whose symbols collectors.watched() follows while watchlist.yaml has no
entries. OpenD's own group of everything is the only one asked when it answers. A group OpenD
refuses keeps what it last held (null: never read), as a refusal is not an empty list.
earnings() stores one market's next EARNINGS_DAYS in cache/moomoo/earnings.json, {market: {ts,
from, to, whole, dates: {symbol: date}, undated: [symbol]}}, for the earnings gate: a symbol not
in it has no report in moomoo's calendar for the window, unless an answer may have been cut
short (whole false). The order asked for changes no row: OpenD sent the same ones for every sort
type (checked live, 2026-12-23). Both files stay on this device.
"""

import json
import logging
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from powerhouse import collectors

EVERYTHING = ("All", "全部")  # OpenD's own group of every list, named in its language
GROUPS = 9  # asked a step, steps at least 30 s apart: get_user_security takes 10 calls in 30 s
BUSY = re.compile(r"frequen|频率", re.IGNORECASE)  # too many calls: the same group, a step later
KINDS = ("STOCK", "ETF")
EARNINGS = Path("cache") / "moomoo" / "earnings.json"
EARNINGS_DAYS = 30
WEEK = 7  # days in one get_earnings_calendar call, its limit
PAGE = 50  # the calendar has no paging: an answer of 50, 100, ... rows may have been cut
OK = 0  # futu's RET_OK

log = logging.getLogger(__name__)


class Refused(Exception):
    """OpenD answered with an error, its text."""


def refresh(ctx, data_dir: Path, now: datetime, todo: list[str]) -> None:
    """One step: asks up to GROUPS of the groups in todo, the caller's, and takes out those that
    answered or won't. An empty todo starts a round with the groups OpenD names; empty after a
    step, the round is done. Nothing answered: raises, and what is stored stays."""
    path = Path(data_dir) / "state" / "moomoo_watchlist.json"
    try:
        held = {g["name"]: g for g in json.loads(path.read_bytes())["groups"]}
    except (OSError, ValueError, KeyError, TypeError):
        held = {}
    if not todo:
        ret, got = ctx.get_user_security_group()
        if ret != OK:
            raise Refused(str(got))
        names = dict.fromkeys(g["group_name"] for g in got.to_dict("records"))
        # The one that holds them all first, the others in the owner's order.
        todo += sorted(names, key=lambda n: n not in EVERYTHING)
        held = {n: held.get(n, {"name": n, "symbols": None}) for n in todo}
    why, answered = "", not todo
    for name in todo[:GROUPS]:
        ret, rows = ctx.get_user_security(name)
        if ret != OK:
            why = str(rows)
            if BUSY.search(why):
                break
            todo.remove(name)  # e.g. a group OpenD doesn't share
            continue
        todo.remove(name)
        answered, found = True, {}
        for r in rows.to_dict("records"):
            market, _, ticker = r["code"].partition(".")
            symbol = r["code"] if market == "HK" else ticker
            if market in ("HK", "US") and r["stock_type"] in KINDS and (
                    str(r["delisting"]) != "True" and collectors.TICKER.match(symbol)):
                found.setdefault(symbol, r["name"])
        held[name] = {"name": name, "symbols": [
            {"symbol": s, "name": n} for s, n in found.items()]}
        if name in EVERYTHING and found:
            held = {name: held[name]}
            todo.clear()
            break
    if answered:
        every: dict[str, dict] = {}
        for r in (r for g in held.values() for r in g["symbols"] or []):
            every.setdefault(r["symbol"], r)
        collectors.write_json(path, {"ts": now.astimezone(UTC).isoformat(),
                                     "symbols": list(every.values()),
                                     "groups": list(held.values())})
    elif why:
        raise Refused(why)


def earnings(ctx, data_dir: Path, market: str, zone: ZoneInfo, now: datetime) -> None:
    """Stores a market's earnings dates from today (its day) on. Refused: raises."""
    first = now.astimezone(zone).date()
    last = first + timedelta(days=EARNINGS_DAYS)
    dates: dict[str, str] = {}
    undated: set[str] = set()
    whole, day = True, first
    while day <= last:
        to = min(day + timedelta(days=WEEK - 1), last)
        ret, got = ctx.get_earnings_calendar(market, begin_date=day.isoformat(),
                                             end_date=to.isoformat())
        if ret != OK:
            raise Refused(str(got))
        if len(got) and len(got) % PAGE == 0:
            whole = False
            log.warning("moomoo earnings %s: %d rows from %s, maybe cut short", market, len(got),
                        day)
        for r in got.to_dict("records"):
            symbol, on = r["security"].removeprefix("US."), str(r["earnings_date"])[:10]
            if day.isoformat() <= on <= to.isoformat():
                dates[symbol] = min(on, dates.get(symbol, on))
            else:  # listed for this week without its day
                undated.add(symbol)
        day = to + timedelta(days=1)
    path = Path(data_dir) / EARNINGS
    try:
        doc = json.loads(path.read_bytes())
    except (OSError, ValueError):
        doc = {}
    collectors.write_json(path, doc | {market: {
        "ts": now.astimezone(UTC).isoformat(), "from": first.isoformat(), "to": last.isoformat(),
        "whole": whole, "dates": dates, "undated": sorted(undated - dates.keys())}})
