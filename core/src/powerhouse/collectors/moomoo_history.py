"""moomoo daily bars for the posture skills and the owner's plans, from their own OpenD: no key.

step() is called by the moomoo collector at most once a minute and asks OpenD for the daily
bars (forward adjusted) of up to PER_STEP of SYMBOLS, SPY and QQQ first, then the owner's, into
cache/moomoo/daily/<SYMBOL>.json: {symbol, ts, bars: [{date, open, high, low, close, volume}]},
oldest first and only closed sessions. A stored symbol is asked again once a session, SETTLE
after its market's close, from its last stored day on; only when that day's close came back changed
(a dividend or split re-based the adjusted prices) is its whole range read again. A plan's
symbol is read unadjusted too: each bar's "printed" [high, low], which its stop is judged by.
OpenD allows a number of symbols per 7 days (a repeat inside them is free): with none left,
the symbols that need a new one wait. An error ends the step and rests that symbol for REST,
so one bad symbol never holds up the others; too many calls only ends the step.
Quotes only, for personal use: the bars stay in the purgeable cache, never on the tape.
"""

import json
import logging
import os
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from powerhouse.clock import HONG_KONG, NEW_YORK, add_trading_days, regular_hours

DAILY = Path("cache") / "moomoo" / "daily"
KEPT = 20  # of the 7-day quota: never spent on the watchlist, for plans to come
PER_STEP = 40  # the whole first load in one step: OpenD takes 60 history calls in 30 s
KEEP = 700  # sessions: the 600 macro-regime-detector reads, as of any of the last 90
SETTLE = timedelta(hours=1)  # after the close, for the day's final volume
REST = timedelta(minutes=10)
AGAIN = timedelta(hours=1)  # OpenD had no new day yet
QUIET = timedelta(minutes=3)  # with no file this long, the rest isn't coming now
MOVED = 1e-4  # a stored close off by more than this was re-based
BUSY = re.compile(r"frequen|频率", re.IGNORECASE)  # too many calls, no fault of the symbol
OK = 0  # futu's RET_OK

# What each posture skill's own script asks its FMP client for. The indexes are read as their
# ETFs (skill_prices.STAND_IN); moomoo has no VIX or Treasury yields for them.
NEEDS = {
    "ftd-detector": ("SPY", "QQQ"),
    "macro-regime-detector": ("SPY", "RSP", "IWM", "TLT", "SHY", "HYG", "LQD", "XLY", "XLP"),
    "market-top-detector": ("SPY", "QQQ", "XLU", "XLP", "XLV", "VNQ", "XLK", "XLC", "XLY"),
}
# market-top-detector's pool of leading ETFs: it scores the ones it gets.
LEADERS = ("SMH", "SOXX", "PSI", "SOXQ", "IGV", "WCLD", "CLOU", "BUG", "XBI", "ARKG", "ARKK",
           "ARKW", "KOMP", "TAN", "ICLN", "KWEB", "FDN", "FINX", "IPAY", "BOTZ")
SYMBOLS = tuple(dict.fromkeys(s for names in (*NEEDS.values(), LEADERS) for s in names))

log = logging.getLogger(__name__)
_rest: dict[tuple[Path, str], datetime] = {}  # a symbol OpenD refused: when to ask again
_said: set[str] = set()  # each refusal is logged once


def read(data_dir: Path, symbol: str) -> dict | None:
    """A symbol's stored bars, or None."""
    try:
        doc = json.loads((Path(data_dir) / DAILY / f"{symbol}.json").read_bytes())
        return doc if doc["bars"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def session(now: datetime, symbol: str = "") -> date:
    """The last session of the symbol's market (the US's without one) whose daily bar is final."""
    zone, market = (HONG_KONG, "XHKG") if symbol.startswith("HK.") else (NEW_YORK, "XNYS")
    day = now.astimezone(zone).date()
    hours = regular_hours(day, market)
    return day if hours and now >= hours[1] + SETTLE else add_trading_days(day, -1, market)


def _code(symbol: str) -> str:
    """OpenD's code: "HK.00700" as is, "AAPL" as "US.AAPL"."""
    return symbol if symbol.startswith("HK.") else f"US.{symbol}"


def ready(data_dir: Path, now: datetime) -> set[str]:
    """The skills whose symbols all have the last session's bar."""
    day = session(now).isoformat()
    fresh = {s for s in {s for names in NEEDS.values() for s in names}
             if (doc := read(data_dir, s)) and doc["bars"][-1]["date"] == day}
    return {skill for skill, names in NEEDS.items() if fresh.issuperset(names)}


def arrived(data_dir: Path, now: datetime) -> datetime | None:
    """When the last session's bars were stored; None with none, or while more are on their way.
    A symbol asked again without a new bar (delisted, late) isn't an arrival."""
    day = session(now).isoformat()
    came = [datetime.fromisoformat(doc["ts"]) for s in SYMBOLS
            if (doc := read(data_dir, s)) and doc["bars"][-1]["date"] == day]
    if not came:
        return None
    return max(came) if len(came) == len(SYMBOLS) or now - max(came) >= QUIET else None


def _say(text: str) -> None:
    if text not in _said:
        _said.add(text)
        log.warning("moomoo history: %s", text)


def _fetch(ctx, symbol: str, start: date | str, end: date, autype: str = "qfq") -> list[dict]:
    """Daily bars from start to end, both included, every page; a day without all of its prices
    is a missing day. OSError with OpenD's text."""
    bars, page = [], None
    while True:
        ret, data, page = ctx.request_history_kline(
            _code(symbol), start=str(start), end=str(end), ktype="K_DAY", autype=autype,
            max_count=1000, page_req_key=page)
        if ret != OK:
            raise OSError(str(data))
        bars += [{"date": r["time_key"][:10],
                  **{k: r[k] for k in ("open", "high", "low", "close", "volume")}}
                 for r in json.loads(data.to_json(orient="records"))
                 if all(r[k] for k in ("open", "high", "low", "close"))]
        if page is None:
            return bars


def _update(ctx, data: Path, symbol: str, day: date, now: datetime, plan: bool) -> bool:
    """Stores a symbol's bars up to day; True when they reach a new day. Once a plan needed its
    printed prices they are kept up, for the plan's page after it ends."""
    have = (read(data, symbol) or {"bars": []})["bars"]
    printed = plan or any("printed" in b for b in have)
    if printed and any("printed" not in b for b in have):  # stored before the plan, or in part
        have = []
    whole = day - timedelta(days=KEEP * 3 // 2)  # calendar days, holidays included
    new = _fetch(ctx, symbol, have[-1]["date"] if have else whole, day)
    if have and new and (new[0]["date"] != have[-1]["date"]
                         or abs(new[0]["close"] - have[-1]["close"]) > MOVED * new[0]["close"]):
        have, new = [], _fetch(ctx, symbol, whole, day)
    if printed and new:
        raw = {b["date"]: [b["high"], b["low"]]
               for b in _fetch(ctx, symbol, new[0]["date"], day, "None")}
        new = [{**b, "printed": raw[b["date"]]} if b["date"] in raw else b for b in new]
        if any("printed" not in b for b in new):  # asked again, but not each minute
            _rest[data, symbol] = now + AGAIN
    bars = [b for b in have if not new or b["date"] < new[0]["date"]] + new
    if not bars:
        raise OSError("no daily bars")
    path = data / DAILY / f"{symbol}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"symbol": symbol, "ts": now.astimezone(UTC).isoformat(),
                               "bars": bars[-KEEP:]}), encoding="utf-8")
    os.replace(tmp, path)
    return not have or bars[-1]["date"] > have[-1]["date"]


def step(ctx, data_dir: Path, now: datetime, plans=(), watch=()) -> bool:
    """A few due symbols' bars from OpenD: SYMBOLS, the open plans' names, then the watchlist's.
    True when a new daily bar set was stored."""
    data, first = Path(data_dir), tuple(dict.fromkeys((*SYMBOLS, *plans)))
    names = tuple(dict.fromkeys((*first, *watch)))
    due = []
    for s in names:
        doc = read(data, s)
        if doc and not (s in plans and any("printed" not in b for b in doc["bars"])) and (
                doc["bars"][-1]["date"] >= session(now, s).isoformat()
                or now - datetime.fromisoformat(doc["ts"]) < AGAIN):
            continue
        if now >= _rest.get((data, s), now):
            due.append(s)
    if not due:
        return False
    ret, quota = ctx.get_history_kl_quota(get_detail=True)
    if ret != OK:  # OpenD is down or signed out: nothing is asked
        return False
    _, left, detail = quota
    free = {d["code"] for d in detail}  # asked in the last 7 days: no new quota
    new, left = [s for s in due if _code(s) not in free], max(left, 0)
    must = [s for s in new if s in first]
    wait = must[left:] + [s for s in new if s not in first][max(left - len(must) - KEPT, 0):]
    if wait:
        _say(f"7-day quota low on {session(now)}: {len(wait)} of {len(names)} symbols wait")
    stored = False
    for s in [s for s in due if s not in wait][:PER_STEP]:
        try:
            stored |= _update(ctx, data, s, session(now, s), now, s in plans)
        except Exception as e:
            if not BUSY.search(str(e)):
                _rest[data, s] = now + REST
            _say(f"{s}: {e}")
            break
    return stored
