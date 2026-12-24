"""Analysis views for GET /analysis/{view}: precomputed charts, every point with its source.

One envelope per view (schema powerhouse.analysis/1, the contract drafted in
docs/design/ui-v2/analysis-contract.example.json). A point's source is its series' src (or
srcs[i]) in sources{}, its age as_of minus asof[i]; flag[i] indexes "flags". Built:
plan/{plan_id} (see plan()), timemachine/{plan_id} (see timemachine()), market (see
market()), and posture: up to 90 New York trading
days of posture calls from the journal, the session's last call each day, as the exposure
ceiling (a step series) and the verdict (a state series), with each flip of the verdict as a
marker. A call with too few inputs has no ceiling and
reads "no data". Sessions before the first live verdict show what the rule would have said
(posture.fill_past): each such point is true in the series' "past", names its own source, and
counts in no n, flip or hit rate. Only the live tail is flagged: stale when the last call is
past its limit, blind while a feed the last call used is blind; the points before it keep
theirs. Every string
passes render's guard (a banned word is withheld), with raw skill IDs as display labels.
"""

import functools
import hashlib
import json
import math
import os
import random
import re
import sqlite3
import statistics
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from powerhouse import bars, collectors, desk, entries, intraday, practice, render, triggers
from powerhouse import timemachine as timemachine_mod
from powerhouse.clock import HONG_KONG, NEW_YORK, add_trading_days, closes
from powerhouse.collectors import monty, moomoo_history, moomoo_lists
from powerhouse.feeds import load_feeds
from powerhouse.outcomes import NO_PRICE
from powerhouse.posture import INPUTS, NOT_ENOUGH, missed, past_days
from powerhouse.router import age
from powerhouse.skills import VENDOR
from powerhouse.watchers import EQUITY, ITEM, wilder_atr

SCHEMA = "powerhouse.analysis/1"
FLAGS = ["ok", "stale", "blind", "no data", "expired"]
STALE, BLIND, NO_DATA = 1, 2, 3
SESSIONS = 90
FILES = ("state/journal.db", "state/journal.db-wal", "state/feeds.json", "state/state.db",
         "state/state.db-wal", "state/moomoo_quota.json", "state/quality.json",
         "state/posture_past.json", "rules.yaml", "watchlist.yaml",
         "state/moomoo_watchlist.json", str(moomoo_lists.EARNINGS),
         str(moomoo_history.DAILY))  # what views read; a folder's time moves with each new file
OWN = {"personal_ok": True, "no_train": False, "purge_on_cancel": False}  # your journal
# Posture's watched inputs: SPY's quote on the Finnhub tape, and the FMP-backed skills.
INPUT_FEEDS = ("finnhub", *sorted({VENDOR[s] for s, _ in INPUTS.values() if s in VENDOR}))
SKILL = {s: label for s, label in INPUTS.values()} | {
    "exposure-coach": "exposure coach", "pre-trade-discipline-gate": "discipline gate",
    "drawdown-circuit-breaker": "drawdown gate", "position-sizer": "sizing"}


def _guard(x):
    if isinstance(x, dict):
        return {k: _guard(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_guard(v) for v in x]
    if isinstance(x, str):
        for skill, label in SKILL.items():
            x = x.replace(skill, label)
        return render._say(x)
    return x


def _n(k: int, word: str) -> str:
    return f"{k} {word}{'s' * (k != 1)}"


def _utc(d: date) -> str:
    """The start of New York day d, in UTC."""
    return datetime.combine(d, time(), NEW_YORK).astimezone(UTC).isoformat()


def stamp(data: Path) -> tuple:
    """The files views read, as (mtime_ns, size): any change may change an answer."""
    out = []
    for name in FILES:
        try:
            s = os.stat(Path(data) / name)
            out.append((s.st_mtime_ns, s.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def source(label: str, feed: str, as_of: str | None, now: datetime, *, received=None,
           limit=None, stale_at=None, state="ok", since=None, licence=OWN, expires=None,
           note=None) -> dict:
    """One sources{} entry. received defaults to as_of (a timestamp); age counts from it.
    ring: how far the age has run toward stale_at, when the stale rule trips (0 to 1, as
    /today's feeds); 1 once stale or blind, or when either end is unknown."""
    received = received or as_of
    elapsed = (now - render._ts(received)).total_seconds() if received else None
    ring = 1.0 if state in ("stale", "blind") or elapsed is None or stale_at is None else round(
        min(1.0, max(0.0, elapsed) / (stale_at - render._ts(received)).total_seconds()), 3)
    return {"label": label, "feed": feed, "as_of": as_of, "received": received,
            "age": age(elapsed) if received else None, "limit": limit, "ring": ring,
            "state": state, "since": since, "licence": licence, "expires": expires,
            "note": note}


def envelope(view: str, now: datetime, frm: date, to: date, banner: str | None,
             sources: dict, charts: list) -> dict:
    """as_of is now to the minute, so an unchanged answer keeps its ETag within it."""
    return _guard({
        "schema": SCHEMA, "view": view,
        "as_of": now.astimezone(UTC).replace(second=0, microsecond=0).isoformat(),
        "tz": NEW_YORK.key, "range": {"from": frm.isoformat(), "to": to.isoformat()},
        "banner": banner, "disclaimer": render.NOT_ADVICE, "flags": FLAGS,
        "sources": sources, "charts": charts, "explain": {"state": "off", "text": None},
    })


def _why(reasoning: str | None) -> str:
    """The inputs part of a call's notes ("2 of 5 inputs · macro regime: no data"), never a
    skill's own error text."""
    keep = [s for s in (reasoning or "").split(" · ") if re.fullmatch(r"\d+ of \d+ inputs", s)
            or s in {f"{label}: no data" for _, label in INPUTS.values()}]
    return " · ".join(keep) or "no inputs"


def _fills(data: Path, now: datetime, reasoning: str | None) -> list[str]:
    """What fills the inputs the last call missed, when moomoo's daily prices can."""
    skills = {INPUTS[k][0] for k in missed(reasoning)} & moomoo_history.NEEDS.keys()
    if not skills:
        return []
    try:
        opend = json.loads((data / "state" / "moomoo_quota.json").read_bytes())
    except (OSError, ValueError):
        opend = {}
    if opend.get("opend") != "up":
        return ["sign in to moomoo OpenD: the rest fills within minutes"]
    if skills <= moomoo_history.ready(data, now):
        return ["these checks run again when moomoo's next daily prices arrive"]
    if (opend.get("history") or {}).get("left") == 0:
        return ["moomoo's 7-day history quota is used up: the rest fills as it frees up"]
    return ["daily prices are arriving from moomoo: a new call follows within minutes"]


def posture(data_dir: Path, now: datetime, frm: date | None = None,
            to: date | None = None) -> dict:
    """The posture view, `from` to `to` (New York dates; default the last 90 sessions)."""
    data = Path(data_dir)
    journal = data / "state" / "journal.db"
    today = now.astimezone(NEW_YORK).date()
    to = to or today
    first = add_trading_days(to + timedelta(days=1), -SESSIONS)
    frm = max(frm or first, first)
    days = {}
    for r in render._rows(journal, "SELECT id, ts, verdict, reasoning, snapshot_id"
                          " FROM calls WHERE kind = 'posture' AND ts >= ? AND ts < ? ORDER BY id",
                          (_utc(frm), _utc(to + timedelta(days=1)))):
        days[render._ts(r["ts"]).astimezone(NEW_YORK).date()] = r  # a session's last call
    was = render._rows(journal, "SELECT verdict, reasoning FROM calls WHERE kind = 'posture'"
                       " AND ts < ? AND verdict IN (?, ?) ORDER BY id DESC LIMIT 1",
                       (_utc(frm), *render.VERDICT))
    prev = (was[0]["verdict"], render._int(r"ceiling (\d+)%", was[0]["reasoning"])) if was \
        else None
    # Before the first live verdict: worked out from past prices, also for a session whose live
    # call had not enough data.
    first_ts = render._rows(journal, "SELECT min(ts) AS ts FROM calls WHERE kind = 'posture'"
                            " AND verdict IN (?, ?)", tuple(render.VERDICT))
    first_day = render._ts(first_ts[0]["ts"]).astimezone(NEW_YORK).date() \
        if first_ts and first_ts[0]["ts"] else today
    past = {d: r for d, r in past_days(data).items() if frm <= d <= to and d < first_day
            and (r["ceiling"] is not None or d not in days)}
    t, v, words, asof, flag, srcs, flips = [], [], [], [], [], [], []
    for day in sorted(days.keys() | past.keys()):
        srcs.append("past" if day in past else "journal")
        if day in past:
            ceiling = past[day]["ceiling"]
            t.append(day.isoformat())
            v.append(ceiling)
            words.append("not enough data" if ceiling is None else past[day]["verdict"])
            asof.append(past[day]["as_of"])
            flag.append(NO_DATA if ceiling is None else 0)
            continue
        r = days[day]
        scored = r["verdict"] in render.VERDICT
        ceiling = render._int(r"ceiling (\d+)%", r["reasoning"]) if scored else None
        ts = render._ts(r["ts"]).astimezone(UTC).isoformat(timespec="seconds")
        t.append(day.isoformat())
        v.append(ceiling)
        words.append(r["verdict"] if scored else "not enough data")
        asof.append(ts)
        flag.append(0 if ceiling is not None else NO_DATA)
        if not scored:
            continue
        if prev and prev[0] != r["verdict"]:
            label = f"{render.VERDICT[prev[0]][:-1]} to {r['verdict']}"
            if None not in (prev[1], ceiling) and prev[1] != ceiling:
                label += f" · {'▲' if ceiling > prev[1] else '▼'} {prev[1]}% to {ceiling}%"
            flips.append({"t": day.isoformat(), "kind": "flip", "label": label,
                          "from": prev[0], "to": r["verdict"], "src": "journal", "asof": ts,
                          "ref": f"J-{r['id']}", "symbols": []})
        prev = (r["verdict"], ceiling)

    status, lag = render._feeds(data, now)
    live, last = bool(days) and to >= today, max(days, default=None)
    used = {json.loads(r["licence_json"] or "{}").get("vendor") for r in render._rows(
        journal, "SELECT licence_json FROM inputs WHERE snapshot_id = ?",
        (days[last]["snapshot_id"],))} if last else set()
    # A call made on moomoo's stored daily prices rests on no feed it didn't use.
    blind = [n for n in INPUT_FEEDS if live and n in status and status[n]["blind"]
             and (n in used or "moomoo" not in used)]
    state, since, note, said = ("ok" if days else "no data"), None, None, None
    tail = srcs[-1:] == ["journal"]
    # Stale from the start of the day after the session that follows the last call.
    stale_at = render._ts(_utc(add_trading_days(last, 1) + timedelta(days=1))) if last else None
    if blind:
        state = "blind"
        if tail:
            flag[-1] = BLIND
        ticks = [render._ts(status[n]["last_tick"]) for n in blind if status[n]["last_tick"]]
        since = min(ticks).astimezone(UTC).isoformat(timespec="seconds") if ticks else None
        feeds = ", ".join(render.LABEL.get(n, n) for n in blind)
        note, said = f"posture input blind: {feeds}", f"Blind · {feeds}"
    elif live and now >= stale_at:
        state, since = "stale", stale_at.isoformat()
        if tail:
            flag[-1] = STALE
        day = f"{last:%a} {last.day} {last:%b}"
        note, said = f"no call after {day}", f"Stale · last call {day}"

    n, scored = len(days), sum(x is not None for x, src in zip(v, srcs) if src == "journal")
    rule = "ceiling by your posture rule"
    if not n:
        head, chart_state, text = "Posture: not enough data · no calls yet", "empty", "no posture calls in this range"
    elif not scored:
        head = f"{NOT_ENOUGH} on {n} of {_n(n, 'session')}"
        why = days[last]["reasoning"]
        chart_state = "empty"
        text = " · ".join([f"latest call: {_why(why)}", *(_fills(data, now, why) if live else ())])
    else:
        lead = f"{render.VERDICT[words[-1]][:-1]}, up to {v[-1]}%" if v[-1] is not None \
            else NOT_ENOUGH
        if said:  # stale or blind: the state leads, so a frozen number never reads as current
            lead = f"{said}: {words[-1]}" + (f", up to {v[-1]}%" if v[-1] is not None else "")
        head = f"{lead} · {_n(len(flips), 'flip') if flips else 'no flips'} in {_n(n, 'session')}"
        chart_state, text = ("ok", rule) if scored == n else (
            "partial", f"{rule} · not enough data on {n - scored} of {_n(n, 'session')}")

    if past:
        told = "worked out from past prices, not called live"
        after = min((d for d in days if d > max(past)), default=None)
        told = f"Before {after.day} {after:%b}: {told}" if after else told.capitalize()
        chart_state, text = "partial", f"{text} · {told}" if n else told

    def series(sid: str, label: str, mark: str, values: list, **unit) -> dict:
        return {"id": sid, "label": label, "mark": mark, **unit, "src": "journal", "t": t,
                "v": values, "asof": asof, "srcs": srcs if past else None,
                "flag": flag if any(flag) else None,
                "past": [src == "past" for src in srcs] if past else None}

    chart = {
        "id": "posture.ceiling", "title": "Posture", "headline": head, "kind": "lanes",
        "x": {"kind": "day", "from": frm.isoformat(), "to": to.isoformat()},
        "state": chart_state, "state_text": text, "n": n,
        "series": [series("ceiling", "Exposure ceiling, by your posture rule", "step", v,
                          unit="pct", precision=0),
                   series("verdict", "Verdict, by your posture rule", "state", words)],
        "markers": flips,
        "table": {"caption": "Posture by session"},
    }
    sources = {"journal": source("your journal", "posture calls",
                                 _iso(days[last]["ts"]) if last else None, now,
                                 limit="1 trading day", stale_at=stale_at, state=state,
                                 since=since, note=note)}
    if past:
        sources["past"] = source("worked out from past prices", "moomoo and Monty daily data",
                                 past[max(past)]["as_of"], now,
                                 licence=_lic(load_feeds(), "moomoo"),
                                 note="your posture rule on data from before each session, never"
                                 " a live call")
    return envelope("posture", now, frm, to, render._banner(status, lag), sources, [chart])


PLAN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
TAPE = ("edgar", "halts", "finnhub", "moomoo", "coinbase", "kraken")  # sources a ref may name
# Tape feeds in words, for sources and records alike (a raw feed name may trip the guard).
FEED = {"getcurrent": "current filings", "tradehalts": "halts list",
        "earnings": "earnings calendar", "trade": "regular-session prints", "ticker": "ticks",
        "snapshot": "snapshots"}
REF = re.compile(rf"J-[0-9]{{1,18}}|(?:override|event|fill|eod|excursion):[0-9]{{1,18}}|plan:{PLAN_ID.pattern}@[0-9]{{1,9}}"
                 rf"|tape:(?:{'|'.join(TAPE)}):[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}:[0-9a-f]{{{bars.SHA}}}")
DAYS = 365  # a plan chart's widest window, in calendar days
HALT = {"LUDP": "volatility pause", "LUDS": "volatility pause", "T1": "news pending",
        "T2": "news released", "H10": "SEC suspension"}
HOUR = {"bmo": ", before the open", "amc": ", after the close"}
NO_HISTORY = "no history yet"
ADJUSTED = "daily history, adjusted for splits and dividends"


def _iso(ts: str) -> str:
    return render._ts(ts).astimezone(UTC).isoformat(timespec="seconds")


def _day(d: date) -> str:
    return f"{d:%a} {d.day} {d:%b}"


def _lic(feeds: dict, name: str) -> dict:
    lic = feeds[name]["licence"]
    return {k: lic[k] for k in ("personal_ok", "no_train", "purge_on_cancel")}


def _span(frm: date, last: date):
    while frm <= last:
        yield frm
        frm += timedelta(days=1)


def _tape_markers(data: Path, symbol: str, frm: date, x_to: date, now: datetime) -> list:
    """Filings (EDGAR, by the SEC's CIK map), halts and Finnhub earnings dates for symbol,
    the newest version of each, received by now."""
    try:
        sec = json.loads((data / "cache" / "sec" / "company_tickers.json").read_bytes())
        ciks = sorted(f"{int(r['cik_str']):010d}" for r in sec.values() if r["ticker"] == symbol)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):  # no map yet
        ciks = []
    wanted = (("edgar", "getcurrent", ciks), ("halts", "tradehalts", [symbol]),
              ("finnhub", "earnings", [symbol]))
    seen: dict = {}
    for day in _span(frm - timedelta(days=1), now.astimezone(UTC).date()):
        for source, feed, symbols in wanted:
            if not symbols:
                continue
            for rec in bars.records(data, source, day, symbols, feed):
                try:
                    if render._ts(rec["received_ts"]) > now:
                        continue
                    p = rec["payload"]
                    key = (source, p["id"] if source == "edgar" else (p["HaltDate"], p["HaltTime"])
                           if source == "halts" else (p["year"], p["quarter"]))
                    seen[key] = (source, day, rec)  # later records replace earlier ones
                except (KeyError, TypeError, ValueError):
                    continue
    out = []
    for source, day, rec in seen.values():
        p, asof = rec["payload"], _iso(rec["received_ts"])
        try:
            if source == "finnhub":
                t, kind, src = date.fromisoformat(p["date"]).isoformat(), "earnings", "finnhub_cal"
                label = "earnings" + HOUR.get(p.get("hour"), "")
            else:
                t, src = _iso(rec["source_ts"]), source
                if source == "edgar":
                    items = ", ".join(dict.fromkeys(ITEM.findall(p.get("summary") or "")))
                    kind, label = "filing", p["form"] + (f" item {items}" if items else "")
                else:
                    code = p.get("ReasonCode") or ""
                    kind, label = "halt", f"halt · {HALT.get(code, code or 'reason not given')}"
        except (KeyError, TypeError, ValueError):
            continue
        if frm.isoformat() <= t[:10] <= x_to.isoformat():
            out.append({"t": t, "kind": kind, "label": label, "src": src, "asof": asof,
                        "ref": bars.ref(rec["source"], day, rec["sha256"]), "symbols": [symbol]})
    return out


def _journal_markers(journal: Path, versions: list, frm: date, x_to: date) -> list:
    """Each plan version, rule check (with what it `failed`) and override, from your journal."""
    pid, symbol = versions[-1]["id"], versions[-1]["symbol"]
    out = []
    for v in versions:
        label = "plan written" if v["version"] == 1 else (
            "plan removed from plans.yaml" if v["stage"] == "invalidated"
            else f"plan edited, version {v['version']}")
        out.append(("journal", v["written_ts"], label, f"plan:{pid}@{v['version']}", []))
    for r in render._rows(journal, "SELECT id, ts, verdict, reasoning FROM calls"
                          " WHERE kind = 'rule_check' AND subject = ? ORDER BY id", (symbol,)):
        try:
            body = json.loads(r["reasoning"])
            if body.get("plan") != pid:
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        out.append(("journal", r["ts"], f"rule check, {r['verdict']}", f"J-{r['id']}",
                    render.failed(body.get("gates") or [])))
    for r in render._rows(journal, "SELECT id, ts, gate FROM overrides WHERE plan_id = ?"
                          " ORDER BY id", (pid,)):
        out.append(("override", r["ts"], f"override, {r['gate']} gate", f"override:{r['id']}", []))
    return [{"t": _iso(ts), "kind": kind, "label": label, "src": "journal", "asof": _iso(ts),
             "ref": ref, "symbols": [symbol], **({"failed": failed} if failed else {})}
            for kind, ts, label, ref, failed in out
            if frm.isoformat() <= _iso(ts)[:10] <= x_to.isoformat()]


def _history(data: Path, symbol: str, frm: date, to: date) -> list[dict]:
    """The symbol's stored moomoo daily bars from frm to to, as bars.daily() gives the tape's.
    They are no tape records, so they have no ref."""
    doc = moomoo_history.read(data, symbol)
    if not doc:
        return []
    shut = closes(frm, to, "XHKG" if symbol.startswith("HK.") else "XNYS")
    return [{"day": b["date"], "o": b["open"], "h": b["high"], "l": b["low"], "c": b["close"],
             "asof": _iso(shut[day].isoformat()), "src": "moomoo", "ref": None,
             "printed": b.get("printed")}
            for b in doc["bars"] if (day := date.fromisoformat(b["date"])) in shut]


def _days(data: Path, symbols: list[str], crypto: bool, frm: date, to: date,
          now: datetime) -> dict[str, list[dict]]:
    """bars.daily_many(), where a stock's days in moomoo's history are that history's: it has the
    whole session, which the tape may have joined late."""
    out = bars.daily_many(data, symbols, crypto, frm, to, now)
    for s in () if crypto else out:
        past = _history(data, s, frm, to)
        have = {r["day"] for r in past}
        out[s] = sorted(past + [r for r in out[s] if r["day"] not in have],
                        key=lambda r: r["day"])
    return out


def plan(data_dir: Path, now: datetime, frm: date | None = None, to: date | None = None, *,
         plan_id: str) -> dict:
    """One plan's chart: daily close and range from moomoo's daily history and, for the days it
    lacks (today), your tape; your levels and markers, no indicators. The live last price is
    not here: the app joins /today's closest[plan_id]. Raises LookupError for a plan the journal doesn't have."""
    data = Path(data_dir)
    journal = data / "state" / "journal.db"
    versions = [dict(r) for r in render._rows(
        journal, "SELECT * FROM plans WHERE id = ? ORDER BY version", (plan_id,))]
    if not versions:
        raise LookupError(plan_id)
    p, feeds = versions[-1], load_feeds()
    symbol = p["symbol"]
    pairs = {s.replace("/", "-") for n in render.CRYPTO for s in feeds[n].get("symbols") or []}
    crypto, hk = symbol in pairs, symbol.startswith("HK.")
    zone = UTC if crypto else HONG_KONG if hk else NEW_YORK  # the zone of a bar's day
    today = now.astimezone(zone).date()
    to = to or today
    first = to - timedelta(days=DAYS)
    frm = max(frm or first, first)
    expires = date.fromisoformat(p["expiry_day"]) if p["expiry_day"] else None
    x_to = max(to, expires) if expires else to

    [rows] = _days(data, [symbol], crypto, frm, to, now).values()
    past = any(r["ref"] is None for r in rows)
    status, lag = render._feeds(data, now)
    watched = render.CRYPTO if crypto else ("moomoo",) if hk else EQUITY
    live = bool(rows) and to >= today
    last = date.fromisoformat(rows[-1]["day"]) if rows else None
    if not last:
        stale_at = None
    elif crypto:  # a day's limit: stale once the UTC day after the last bar is over
        stale_at = datetime.combine(last + timedelta(days=2), time(), UTC)
    elif hk:  # as below, by Hong Kong's sessions and days
        stale_at = datetime.combine(add_trading_days(last, 1, "XHKG") + timedelta(days=1),
                                    time(), HONG_KONG).astimezone(UTC)
    else:  # as posture: from the start of the day after the session that follows
        stale_at = render._ts(_utc(add_trading_days(last, 1) + timedelta(days=1)))
    flag = [0] * len(rows)
    state, since, note, said = "ok", None, None, None
    blind = [n for n in watched if live and n in status and status[n]["blind"]]
    if blind and len(blind) == len([n for n in watched if n in status]):
        state, flag[-1] = "blind", BLIND
        ticks = [render._ts(status[n]["last_tick"]) for n in blind if status[n]["last_tick"]]
        since = min(ticks).astimezone(UTC).isoformat(timespec="seconds") if ticks else None
        names = ", ".join(render.LABEL[n] for n in blind)
        note, said = f"price feed blind: {names}", f"Blind · {names}"
    elif live and now >= stale_at:
        state, flag[-1], since = "stale", STALE, stale_at.isoformat()
        note, said = f"no bar after {_day(last)}", f"Stale · last bar {_day(last)}"

    sources = {}
    tape = "your tape, daily bars from " + (
        "ticks by UTC day" if crypto else "regular-session prints")
    first = next((n for n in watched if n in status), watched[0])  # with no bar: a feed that's on
    for name in dict.fromkeys([r["src"] for r in rows] or [first]):
        mine = [r for r in rows if r["src"] == name]
        tail = bool(rows) and rows[-1]["src"] == name
        lic = feeds[name]["licence"]
        empty = None if rows else NO_HISTORY if crypto or name in status else NO_PRICE
        sources[name] = source(
            render.LABEL[name],
            ADJUSTED if past and name == "moomoo" else tape,
            mine[-1]["asof"] if mine else None, now,
            limit="1 day" if crypto else "1 trading day", stale_at=stale_at if tail else None,
            state=(state if tail else "ok") if rows else "no data",
            since=since if tail else None, licence=_lic(feeds, name),
            note=(note if tail else None) or empty or (
                f"purged if the {render.LABEL[name]} key is cancelled"
                if lic["purge_on_cancel"] else None))

    at, ref = _iso(p["written_ts"]), f"plan:{plan_id}@{p['version']}"
    written = render._ts(p["written_ts"]).astimezone(zone).date()
    long = p["side"] == "LONG"
    # Whole days after it was written, by the prices that printed: your stop is no adjusted
    # price. A day known only adjusted says nothing.
    printed = [r.get("printed", (r["h"], r["l"])) for r in rows
               if date.fromisoformat(r["day"]) > written]
    breached = any(x[1] <= p["stop"] if long else x[0] >= p["stop"] for x in printed if x)
    mine = {"src": "plan", "asof": at, "ref": ref}
    levels = [{"kind": "entry_zone", "lo": p["entry_lo"], "hi": p["entry_hi"],
               "label": "your entry zone", **mine},
              {"kind": "stop", "value": p["stop"], "label": "your stop", **mine,
               "breached": breached}]
    if p["target"] is not None:
        levels.append({"kind": "target", "value": p["target"], "label": "your target", **mine})
    if p["invalidation"]:
        try:
            value = float(p["invalidation"])
        except ValueError:  # free text: shown, never drawn
            value = None
        levels.append({"kind": "invalidation", "value": value, "text": p["invalidation"],
                       "label": "your invalidation", **mine})
    atr = wilder_atr([{"date": r["day"], "high": r["h"], "low": r["l"], "close": r["c"]}
                      for r in rows])
    rail = {**render._rail(p["side"], p["stop"], p["entry_lo"], p["entry_hi"], p["target"],
                           None),
            "atr": round(atr, 6) if atr else None, "atr_src": rows[-1]["src"] if atr else None}

    markers = sorted(_journal_markers(journal, versions, frm, x_to)
                     + _tape_markers(data, symbol, frm, x_to, now), key=lambda m: m["t"])
    for m in markers:
        if m["src"] in sources:
            continue
        newest = max(x["asof"] for x in markers if x["src"] == m["src"])
        if m["src"] == "journal":
            sources["journal"] = source("your journal", "plan versions, rule checks, overrides",
                                        newest, now)
        else:
            name = "finnhub" if m["src"] == "finnhub_cal" else m["src"]
            feed = FEED[{"edgar": "getcurrent", "halts": "tradehalts",
                         "finnhub": "earnings"}[name]]
            sources[m["src"]] = source(render.LABEL[name], feed, newest, now,
                                       licence=_lic(feeds, name))
    sources["plan"] = source(f"your plan {plan_id}, version {p['version']}", "plans.yaml", at,
                             now)

    precision = 2 if not rows or min(r["l"] for r in rows) >= 1 else 6
    srcs = [r["src"] for r in rows]
    series = {"id": "price_1d", "label": "Price, daily", "mark": "ohlc", "unit": "price",
              "precision": precision, "src": srcs[-1] if rows else first,
              "t": [r["day"] for r in rows], **{k: [r[k] for r in rows] for k in "ohlc"},
              "asof": [r["asof"] for r in rows], "srcs": srcs if len(set(srcs)) > 1 else None,
              "refs": [r["ref"] for r in rows], "flag": flag if any(flag) else None}
    if rows:
        began = date.fromisoformat(rows[0]["day"])
        head = f"{symbol}: {_n(len(rows), 'day')}{'' if past else ' on your tape'} since " \
            f"{_day(began)}{'' if began.year == now.year else f' {began.year}'}"
        if breached:
            head += " · your stop was crossed"
        if said:
            head = f"{said} · {head}"
        chart_state = "ok"
        text = f"daily close and range{'' if past else ' from your tape'}, no indicators"
    else:
        chart_state = "empty"
        text = NO_HISTORY if crypto or any(n in status for n in watched) else NO_PRICE
        head = f"{symbol}: {text}"
    chart = {"id": "plan.price", "title": "Daily close and range, your levels",
             "headline": head, "kind": "price",
             "x": {"kind": "day", "from": frm.isoformat(), "to": x_to.isoformat()},
             "state": chart_state, "state_text": text, "n": len(rows), "series": [series],
             "markers": markers, "table": {"caption": f"{symbol} by day"}}
    model = envelope(f"plan/{plan_id}", now, frm, to, render._banner(status, lag), sources,
                     [chart])
    edits = sum(v["stage"] != "invalidated" for v in versions) - 1
    model.update(_guard({
        "plan": {"id": plan_id, "symbol": symbol, "side": p["side"], "stage": p["stage"],
                 "version": p["version"], "written": _iso(versions[0]["written_ts"]),
                 "edited": edits, "updated": at, "expires": p["expiry_day"],
                 "thesis": p["thesis"]},
        "levels": levels, "rail": rail, "desk": _desk(data, versions, now)}))
    return model


def _desk(data: Path, versions: list[dict], now: datetime) -> dict | None:
    """The latest version's trigger as of now and, once it fired, the plain ticket the owner
    copies."""
    p = versions[-1]
    if not (p.get("trigger") or p.get("flat_by")):
        return None
    rules = desk._desk_rules(data)
    st = trigger = None
    if p.get("trigger"):
        try:
            st = triggers.state(p, data, now, rules, triggers.armed(versions))
        except ValueError as e:  # a bad entry window in rules.yaml
            st = {"status": "no-data", "setup": json.loads(p["trigger"])["setup"], "at": None,
                  "at_ny": None, "price": None, "ref": None, "why": str(e)}
        trigger = {k: st[k] for k in ("setup", "status", "at", "at_ny", "price", "ref", "why")}
    flat = p.get("flat_by") and triggers.flat_at(p["flat_by"], now.astimezone(NEW_YORK).date())
    return {"trigger": trigger,
            "flat_by": flat.strftime("%H:%M") if flat else p.get("flat_by"),
            "ticket": st and triggers.ticket(p, st, rules, flat)}


def find(view: str):
    """The function serving a view name, or None."""
    for prefix, fn in (("plan/", plan), ("timemachine/", timemachine)):
        if view.startswith(prefix):
            pid = view.removeprefix(prefix)
            return functools.partial(fn, plan_id=pid) if PLAN_ID.fullmatch(pid) else None
    return VIEWS.get(view)


NEVER = "never run: replay your plan to see it"
BAND_LABEL = ("5th percentile", "25th percentile", "Median", "75th percentile",
              "95th percentile")


def timemachine(data_dir: Path, now: datetime, frm: date | None = None, to: date | None = None,
                *, plan_id: str) -> dict:
    """The plan's latest journalled Time Machine run (timemachine.py): never, refused or ok.
    Raises LookupError for a plan the journal doesn't have."""
    data = Path(data_dir)
    journal = data / "state" / "journal.db"
    rows = render._rows(journal, "SELECT * FROM plans WHERE id = ? ORDER BY version DESC"
                        " LIMIT 1", (plan_id,))
    if not rows:
        raise LookupError(plan_id)
    p = dict(rows[0])
    calls = render._rows(journal, "SELECT id, ts, reasoning FROM calls WHERE kind = 'timemachine'"
                         " AND subject = ? ORDER BY id DESC", (p["symbol"],))
    call = next((c for c in calls if json.loads(c["reasoning"]).get("plan") == plan_id), None)
    r = json.loads(call["reasoning"]) if call else {}
    state = r.get("status", "never")
    ref = f"plan:{plan_id}@{p['version']}"
    sources = {"plan": source(f"your plan {plan_id}, version {p['version']}", "plans.yaml",
                              _iso(p["written_ts"]), now)}
    run = None
    if call:
        run = {"ref": f"J-{call['id']}", "ts": _iso(call["ts"]), "plan_version": r["version"]}
        sources["run"] = source("your journal", f"Time Machine run J-{call['id']}",
                                _iso(call["ts"]), now)
    tm = {"state": state, "label": timemachine_mod.LABEL, "refusal": r.get("refusal"),
          "run": run, "plan": {"id": plan_id, "symbol": p["symbol"], "side": p["side"],
                               "version": p["version"], "ref": ref},
          **{k: r.get(k) for k in ("seed", "replays", "window", "entry", "at")}}
    crypto = entries.crypto(p["symbol"])
    day = (now.astimezone(UTC) if crypto else now.astimezone(NEW_YORK)).date()
    frm = to = day
    text = r.get("refusal") or NEVER

    def chart(cid, title, kind, head, series, x=None, n=0, caption=""):
        return {"id": cid, "title": title, "headline": head, "kind": kind,
                **({"x": x} if x else {}), "state": "ok" if series else "empty",
                "state_text": None if series else text, "n": n, "series": series,
                "markers": [], "table": {"caption": caption or title}}

    def line(sid, label, unit, precision, v, mark="line", **kw):
        return {"id": sid, "label": label, "mark": mark, "unit": unit, "precision": precision,
                "src": "run", "v": v, "asof": None, "srcs": None, "flag": None, "note": None,
                **kw}
    if state != "ok":
        charts = [chart("timemachine.fan", "Replays of the rest of the session", "fan", text, []),
                  chart("timemachine.hist", "Price at the end of the replay", "histogram", text,
                        []),
                  chart("timemachine.history", "Your rule on past sessions", "lanes", text, [])]
        model = envelope(f"timemachine/{plan_id}", now, frm, to, None, sources, charts)
        if crypto:
            model["tz"] = "UTC"
        model["timemachine"] = _guard(tm)
        return model

    mc, h, ses = r["mc"], r["history"], r["sessions"]
    feeds = load_feeds()
    for name in ses["srcs"]:
        sources[name] = source(
            render.LABEL[name], "your tape, 5-minute bars from " + (
                "ticks by UTC day" if crypto else "regular-session prints"), ses["last_asof"], now,
            licence=_lic(feeds, name),
            note=f"{_n(ses['n'], 'full session')}, {ses['from']} to {ses['to']}")
    frm, to = date.fromisoformat(ses["from"]), date.fromisoformat(r["at"][:10])
    until = render._ts(r["until"])
    tz = UTC if crypto else NEW_YORK
    at_words = ("the end of the UTC day" if mc["until"] == "24:00"
                else f"{until.astimezone(tz):%H:%M}")
    fan = chart("timemachine.fan", "Replays of the rest of the session", "fan", r["verdict"],
                [line(f"p{round(q * 100)}", BAND_LABEL[i], "price", 2,
                      [b[i] for b in mc["bands"]], mark="band", t=mc["band_times"])
                 for i, q in enumerate(timemachine_mod.BAND_Q)],
                x={"kind": "time", "from": mc["band_times"][0], "to": mc["band_times"][-1]},
                n=mc["band_paths"], caption=f"{p['symbol']} replay bands by bar")
    hist = mc["hist"]
    w = (hist["hi"] - hist["lo"]) / len(hist["bins"])
    histogram = chart(
        "timemachine.hist", f"Price at {at_words}", "histogram",
        f"Median {mc['median_close']:.2f}, 90% of replays between {mc['p5_close']:.2f} and "
        f"{mc['p95_close']:.2f}",
        [line("close_bins", "Replays", "count", 0, hist["bins"], mark="bar",
              x=[round(hist["lo"] + i * w, 2) for i in range(len(hist["bins"]))],
              w=round(w, 4))],
        n=mc["replays"], caption=f"Price at {at_words} by bin")
    rows = h.get("trades") or []
    if h.get("rule"):
        head = (f"Fired on {h['triggered']} of {_n(h['sessions'], 'session')}: {h['target']} "
                f"target, {h['stop']} stop, {h['close']} neither, average R "
                f"{h['avg_R']:+.3f}" if rows else f"Never fired in {_n(h['sessions'], 'session')}")
    else:
        head = h["note"]
    text = h.get("note") or head
    past = chart("timemachine.history", "Your rule on past sessions", "lanes", head,
                 [line("history_r", "Your rule's R on a past session", "r", 2,
                       [e["R"] for e in rows], mark="point", t=[e["date"] for e in rows])]
                 if rows else [],
                 x={"kind": "day", "from": ses["from"], "to": ses["to"]}, n=len(rows))
    model = envelope(f"timemachine/{plan_id}", now, frm, to, None, sources,
                     [fan, histogram, past])
    if crypto:
        model["tz"] = "UTC"
    tm.update({
        "verdict": r["verdict"], "notes": r["notes"], "stop": r["stop"], "target": r["target"],
        "until": r["until"], "bars_left": mc["bars_left"],
        **{k: mc[k] for k in ("p_target", "p_stop", "p_neither", "p_green", "avg_R",
                              "r_at_target", "bands", "band_times", "hist")},
        "median": mc["median_close"], "p5": mc["p5_close"], "p95": mc["p95_close"],
        "history": {**{k: h.get(k) for k in ("sessions", "triggered", "target", "stop", "close",
                                             "green", "avg_R", "rule", "note")},
                    "entries": rows},
        "sessions": {k: ses[k] for k in ("n", "from", "to", "left_out")}})
    model["timemachine"] = _guard(tm)
    return model


def _own(feed: str, as_of: str, payload: dict) -> dict:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return {"source": "your journal", "feed": feed, "symbol": payload.get("symbol") or
            payload.get("subject"), "as_of": as_of, "received_ts": as_of,
            "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(), "licence": OWN,
            "payload": payload, "note": None}


def record(data_dir: Path, ref: str) -> dict | None:
    """GET /record/{ref}: the L3 record behind a marker or point, None if there is none. A
    vendor payload shows only where its licence allows relaying it (relay_ok); else it reads
    "not shown" with the reason. Your own journal rows always show."""
    data = Path(data_dir)
    journal = data / "state" / "journal.db"
    kind, _, rest = ref.partition(":") if not ref.startswith("J-") else ("J", "", ref[2:])
    if kind == "J":
        rows = render._rows(journal, "SELECT * FROM calls WHERE id = ?", (int(rest),))
        if not rows:
            return None
        c = dict(rows[0])
        inputs = render._rows(journal, "SELECT source, as_of, sha256 FROM inputs"
                              " WHERE snapshot_id = ? ORDER BY id", (c["snapshot_id"],))
        out = _own("calls", c["ts"], {k: c[k] for k in (
            "kind", "subject", "verdict", "reasoning", "prob_pct", "snapshot_id")}
            | {"inputs": [dict(i) for i in inputs]})
    elif kind == "override":
        rows = render._rows(journal, "SELECT * FROM overrides WHERE id = ?", (int(rest),))
        out = _own("overrides", rows[0]["ts"], dict(rows[0])) if rows else None
    elif kind in entries.REFS:  # what you typed after acting in your own broker
        table = entries.REFS[kind]
        rows = render._rows(journal, f"SELECT * FROM {table} WHERE id = ?", (int(rest),))
        out = _own(table, rows[0]["ts"], dict(rows[0])) if rows else None
    elif kind == "plan":
        pid, _, version = rest.rpartition("@")
        rows = render._rows(journal, "SELECT * FROM plans WHERE id = ? AND version = ?",
                            (pid, int(version)))
        out = _own("plans.yaml", rows[0]["written_ts"], dict(rows[0])) if rows else None
    else:
        source, day, sha = rest.split(":")
        try:
            day = date.fromisoformat(day)
        except ValueError:
            return None
        found = bars.records(data, source, day, sha=sha)
        if not found:
            return None
        rec, lic = found[0], load_feeds()[source]["licence"]
        shown = bool(lic.get("relay_ok"))
        name = render.LABEL[source]
        out = {"source": name, "feed": FEED.get(rec["feed"], rec["feed"]), "symbol": rec["symbol"],
               "as_of": rec["source_ts"], "received_ts": rec["received_ts"],
               "sha256": rec["sha256"], "licence": _lic({source: {"licence": lic}}, source),
               "payload": rec["payload"] if shown else None,
               "note": None if shown else f"not shown: the {name} licence is for personal use,"
               " with no relaying of its data"}
    return out and _guard({"ref": ref, **out})


MARKET_DAYS = 365  # the market view's widest window, in calendar days
CSV_DAYS = 2  # trading days before the breadth CSVs are stale
DIST_SESSIONS, DIST_DROP = 25, -0.002  # a close down 0.2% or more on higher volume
INDEXES = ("SPY", "QQQ")
MEAN_DAYS, VOL_DAYS, VOL_HIGH = 50, 20, 60.0  # the crypto regime rule; VOL_HIGH in % a year
CORR_SESSIONS, MIN_N = 60, 30
EVENT_DAYS = 14
ONLY_EARNINGS = "your names' earnings dates; economic releases aren't in it"
NO_CSV = "no CSV fetched yet"
SECTORS = {
    "sec_basicmaterials": "Basic Materials", "sec_communicationservices": "Communication Services",
    "sec_consumercyclical": "Consumer Cyclical", "sec_consumerdefensive": "Consumer Defensive",
    "sec_energy": "Energy", "sec_financial": "Financial", "sec_healthcare": "Healthcare",
    "sec_industrials": "Industrials", "sec_realestate": "Real Estate",
    "sec_technology": "Technology", "sec_utilities": "Utilities"}
MINUS = "\u2212"


def _signed(x: float, p: int) -> str:
    return f"{'+' if x > 0 else MINUS if x < 0 else ''}{abs(x):.{p}f}"


def _change(x: float, p: int) -> str:
    return "unchanged" if round(x, p) == 0 else f"{'▲' if x > 0 else '▼'} {abs(x):.{p}f}"


def _close(d: date) -> str:
    return datetime.combine(d, time(16), NEW_YORK).astimezone(UTC).isoformat()


def _strict(feeds: dict, names) -> dict:
    """The licence of values derived from several feeds: the strictest of each tag."""
    lics = [_lic(feeds, n) for n in names] or [OWN]
    return {"personal_ok": all(x["personal_ok"] for x in lics),
            "no_train": any(x["no_train"] for x in lics),
            "purge_on_cancel": any(x["purge_on_cancel"] for x in lics)}


def _tail(flag: list, state: str) -> list | None:
    if flag and state in ("stale", "blind"):
        flag[-1] = STALE if state == "stale" else BLIND
    return flag if any(flag) else None


def _lane(sid: str, label: str, mark: str, src: str, pts: list, state: str = "ok",
          note: str | None = None, **unit) -> dict:
    """A day series from [(day, value, asof)]; a None value is flagged no data."""
    flag = [0 if v is not None else NO_DATA for _, v, _ in pts]
    return {"id": sid, "label": label, "mark": mark, **unit, "src": src,
            "t": [d for d, _, _ in pts], "v": [v for _, v, _ in pts],
            "asof": [a for _, _, a in pts], "srcs": None, "flag": _tail(flag, state),
            "note": note}


def _csv(data: Path, now: datetime, status: dict, feeds: dict, live: bool) -> tuple:
    """The breadth CSVs as known at now: ({feed: [rows]}, {key: source}, {feed: state})."""
    rows, fetched = monty.latest(data, now)
    blind = status.get("monty", {}).get("blind", False)
    out, sources, states = {}, {}, {}
    for feed, key, label, file in (
            ("breadth", "breadth_csv", "Monty breadth data", "market_breadth_data.csv"),
            ("uptrend", "uptrend_csv", "Monty uptrend ratios", "uptrend_ratio_timeseries.csv")):
        col = monty.FILES[feed][2]
        mine = sorted((r for (f, _, _), r in rows.items() if f == feed),
                      key=lambda r: (r["payload"][col], r["symbol"] or ""))
        out[feed] = mine
        if not mine:
            states[feed] = "no data"
            sources[key] = source(label, file, None, now, limit=f"{CSV_DAYS} trading days",
                                  state="no data", licence=_lic(feeds, "monty"), note=NO_CSV)
            continue
        last = date.fromisoformat(mine[-1]["payload"][col])
        received = fetched.get(feed) or max(r["received_ts"] for r in mine)
        stale_at = render._ts(_utc(add_trading_days(last, CSV_DAYS) + timedelta(days=1)))
        state, since, note = "ok", None, "no data licence stated, personal use only"
        if live and blind:
            state, since = "blind", status["monty"]["last_tick"]
            note = "Monty CSVs blind: no good fetch within 2 trading days"
        elif live and now >= stale_at:
            state, since, note = "stale", stale_at.isoformat(), f"no data after {_day(last)}"
        states[feed] = state
        sources[key] = source(label, file, last.isoformat(), now, received=received,
                              limit=f"{CSV_DAYS} trading days", stale_at=stale_at, state=state,
                              since=since, licence=_lic(feeds, "monty"), note=note)
    return out, sources, states


def _eod(data: Path, vendor: str, symbol: str, now: datetime):
    """(bars [(day, close, volume)] closed by now, when they were fetched) from the vendor's
    end-of-day cache, FMP's or moomoo's, or None."""
    folder, at = {"fmp": (Path("cache") / "fmp", "fetched_ts"),
                  "moomoo": (moomoo_history.DAILY, "ts")}[vendor]
    try:
        doc = json.loads((data / folder / f"{symbol}.json").read_bytes())
        fetched = render._ts(doc[at])
        raw = list(doc["bars"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if fetched > now:
        return None
    out = []
    for b in raw:
        try:
            d, c, v = date.fromisoformat(b["date"]), float(b["close"]), float(b["volume"])
        except (KeyError, TypeError, ValueError):
            continue
        if render._ts(_close(d)) <= now:
            out.append((d, c, v))
    return sorted(out), doc[at]


def _distribution(data, now, frm, to, status, feeds, live) -> tuple:
    """Distribution days in 25 sessions for SPY and QQQ from FMP's end-of-day bars, or from
    moomoo's when it has none."""
    series = []
    for vendor in ("fmp", "moomoo"):
        got = {sym: found for sym in INDEXES
               if (found := _eod(data, vendor, sym, now)) and found[0]}
        if got:
            break
    last = max((b[-1][0] for b, _ in got.values()), default=None)
    stale_at = render._ts(_utc(add_trading_days(last, 1) + timedelta(days=1))) if last else None
    state, since, note = ("ok" if got else "no data"), None, None
    if live and got and vendor == "fmp" and status.get("fmp", {}).get("blind"):
        state, since, note = "blind", status["fmp"]["last_tick"], "FMP blind"
    elif live and got and now >= stale_at:
        state, since, note = "stale", stale_at.isoformat(), f"no bar after {_day(last)}"
    for sym in INDEXES:
        bars_, pts, why = got.get(sym, ([], None))[0], [], None
        days = [i for i in range(1, len(bars_)) if bars_[i][1] / bars_[i - 1][1] - 1 <= DIST_DROP
                and bars_[i][2] > bars_[i - 1][2]]
        for i in range(DIST_SESSIONS, len(bars_)):
            d = bars_[i][0]
            if frm <= d <= to:
                pts.append((d.isoformat(), sum(i - DIST_SESSIONS < k <= i for k in days),
                            _close(d)))
        if not bars_:
            why = f"no {sym} end-of-day bars"
        elif not pts:
            why = f"too little history: {len(bars_)} of {DIST_SESSIONS + 1} sessions"
        series.append(_lane(f"dist_days_{sym.lower()}",
                            f"Distribution days, {sym} ({DIST_SESSIONS} sessions)", "step",
                            "fmp_eod", pts, state, why, unit="count", precision=0))
    if got:
        fetched = max(f for _, f in got.values())
        expires = (render._ts(fetched).date() + timedelta(days=30)).isoformat() \
            if vendor == "fmp" else None
        src = source(render.LABEL[vendor], "end-of-day bars, SPY and QQQ", last.isoformat(), now,
                     received=fetched, limit="1 trading day", stale_at=stale_at, state=state,
                     since=since, licence=_lic(feeds, vendor), expires=expires,
                     note=note or (expires and "derived values expire after 30 days"))
    else:
        src = source("FMP", "end-of-day bars, SPY and QQQ", None, now, limit="1 trading day",
                     state="no data", licence=_lic(feeds, "fmp"),
                     note="no SPY or QQQ end-of-day bars" + (
                         "" if "fmp" in status else ": they come once moomoo OpenD is signed in"))
    return series, src


def _regime(data, now, frm, to, status, feeds, live) -> tuple:
    """BTC's crypto regime, computed by Powerhouse from your own Coinbase or Kraken tape."""
    start = frm - timedelta(days=MEAN_DAYS + 30)
    rows = [r for r in bars.daily_many(data, ["BTC-USD"], True, start, to, now)["BTC-USD"]
            if date.fromisoformat(r["day"]) < now.astimezone(UTC).date()]  # whole UTC days
    closes = [r["c"] for r in rows]
    vs, vol, words, gapped = [], [], [], False
    for i in range(MEAN_DAYS - 1, len(rows)):
        if not frm <= date.fromisoformat(rows[i]["day"]) <= to:
            continue
        span = date.fromisoformat(rows[i]["day"]) - date.fromisoformat(rows[i - MEAN_DAYS + 1]["day"])
        if span != timedelta(days=MEAN_DAYS - 1):  # rows are days with ticks: a hole skips it
            gapped = True
            continue
        mean = statistics.fmean(closes[i - MEAN_DAYS + 1:i + 1])
        rets = [math.log(closes[k] / closes[k - 1]) for k in range(i - VOL_DAYS + 1, i + 1)]
        above = round((closes[i] / mean - 1) * 100, 2)
        sd = round(statistics.stdev(rets) * math.sqrt(365) * 100, 1)
        at = (rows[i]["day"], rows[i]["asof"])
        vs.append((at[0], above, at[1]))
        vol.append((at[0], sd, at[1]))
        words.append((at[0], f"{'above' if above > 0 else 'below'} its 50-day mean, "
                      f"{'volatile' if sd >= VOL_HIGH else 'calm'}", at[1]))
    used = sorted({r["src"] for r in rows}) or ["coinbase"]
    blind = [n for n in render.CRYPTO if live and rows and status.get(n, {}).get("blind")]
    last = date.fromisoformat(rows[-1]["day"]) if rows else None
    stale_at = datetime.combine(last + timedelta(days=2), time(), UTC) if last else None
    state, since, note = ("ok" if rows else "no data"), None, None
    if blind and len(blind) == len([n for n in render.CRYPTO if n in status]):
        state, note = "blind", f"price feed blind: {', '.join(render.LABEL[n] for n in blind)}"
        since = min(status[n]["last_tick"] for n in blind if status[n]["last_tick"]) if any(
            status[n]["last_tick"] for n in blind) else None
    elif live and rows and now >= stale_at:
        state, since, note = "stale", stale_at.isoformat(), f"no bar after {_day(last)}"
    why = None if words else (
        f"waits for {MEAN_DAYS} days in a row, your tape has a gap" if gapped
        else f"starts after {MEAN_DAYS} days of recording, {len(rows)} so far")
    rule = (f"BTC's close against its {MEAN_DAYS}-day mean, and its {VOL_DAYS}-day realised"
            f" volatility a year against {VOL_HIGH:.0f}%")
    src = source("computed by Powerhouse from your tape",
                 "BTC-USD daily closes, " + " or ".join(render.LABEL[n] for n in used)
                 + " ticks by UTC day", rows[-1]["asof"] if rows else None, now,
                 limit="1 day", stale_at=stale_at, state=state, since=since,
                 licence=_strict(feeds, used), note=note or (rule if rows else NO_HISTORY))
    series = [
        _lane("crypto_regime", "Crypto regime, computed by Powerhouse from your tape", "state",
              "crypto_regime", words, state, why),
        _lane("btc_vs_mean", f"BTC against its {MEAN_DAYS}-day mean", "line", "crypto_regime",
              vs, state, why, unit="pct", precision=1),
        _lane("btc_vol", f"BTC {VOL_DAYS}-day realised volatility, a year", "line",
              "crypto_regime", vol, state, why, unit="pct", precision=0)]
    return series, src, words, why


def _plans(journal: Path, today: date) -> list[tuple[str, str]]:
    """(plan id, symbol) of your live plans, as Today lists them."""
    return [(r["id"], r["symbol"]) for r in render._rows(
        journal, "SELECT id, symbol FROM plans p WHERE stage != 'invalidated'"
        " AND expiry_day >= ? AND version = (SELECT max(version) FROM plans WHERE id = p.id)"
        " ORDER BY id", (today.isoformat(),))]


def _correlation(data, now, to, names, feeds, live) -> tuple:
    """Pearson on daily log returns over up to 60 shared sessions per pair."""
    pairs = {s.replace("/", "-") for n in render.CRYPTO for s in feeds[n].get("symbols") or []}
    start = add_trading_days(to, -(CORR_SESSIONS + 3))
    closes: dict[str, dict] = {}
    for crypto in (False, True):
        mine = [n for n in names if (n in pairs) == crypto]
        if not mine:
            continue
        for sym, rows in _days(data, mine, crypto, start, to, now).items():
            done = (lambda d: d < now.astimezone(UTC).date()) if crypto else (
                lambda d: render._ts(_close(d)) <= now)
            closes[sym] = {r["day"]: r for r in rows if done(date.fromisoformat(r["day"]))}
    a, b, v, n, asof, flag, used = [], [], [], [], [], [], set()
    as_of = now.astimezone(UTC).replace(second=0, microsecond=0).isoformat()
    for i, x in enumerate(names):
        for y in names[i + 1:]:
            cx, cy = closes.get(x, {}), closes.get(y, {})
            shared = sorted(set(cx) & set(cy))[-(CORR_SESSIONS + 1):]
            k = max(len(shared) - 1, 0)
            r = None
            if k >= MIN_N:
                rx = [math.log(cx[d]["c"] / cx[p]["c"]) for p, d in zip(shared, shared[1:])]
                ry = [math.log(cy[d]["c"] / cy[p]["c"]) for p, d in zip(shared, shared[1:])]
                try:
                    r = round(statistics.correlation(rx, ry), 4)
                except statistics.StatisticsError:  # a flat series has no correlation
                    r = None
                used |= {cx[d]["src"] for d in shared} | {cy[d]["src"] for d in shared}
            latest = [c[shared[-1]]["asof"] for c in (cx, cy)] if shared else [
                r_["asof"] for c in (cx, cy) for r_ in c.values()]
            a.append(x)
            b.append(y)
            v.append(r)
            n.append(k)
            asof.append(max(latest, default=as_of))
            flag.append(0 if r is not None else NO_DATA)
    every = [r for c in closes.values() for r in c.values()]
    srcs = sorted(used or {r["src"] for r in every})
    label = " and ".join(render.LABEL[s] for s in srcs) + " closes" if srcs else "your tape"
    newest = max((r["asof"] for r in every), default=None)
    last = render._ts(newest).astimezone(NEW_YORK).date() if newest else None
    stale_at = render._ts(_utc(add_trading_days(last, 1) + timedelta(days=1))) if last else None
    stale = bool(live and every and now >= stale_at)
    kept = "your tape, last print per session (crypto: per UTC day)"
    if any(r["ref"] is None for r in every):
        kept = f"{ADJUSTED}, then {kept}"
    src = source(label, kept, newest, now, limit="1 trading day", stale_at=stale_at,
                 state="stale" if stale else "ok" if every else "no data",
                 since=stale_at.isoformat() if stale else None, licence=_strict(feeds, srcs),
                 note=f"no close after {_day(last)}" if stale else
                 f"a pair needs {MIN_N} shared sessions; nothing is estimated")
    valued = [(abs(r), x, y, r, k) for x, y, r, k in zip(a, b, v, n) if r is not None]
    if len(names) < 2:
        head = "Correlation: fewer than 2 names · write a plan or add to your watchlist"
        state = "empty"
        text = "plan symbols and watchlist names, daily closes"
    elif not valued:
        head = f"Too few shared sessions: a pair needs {MIN_N}, the most so far is {max(n)}"
        state, text = "empty", f"{len(a)} pairs, none with {MIN_N} shared sessions yet"
    else:
        _, x, y, r, k = max(valued)
        head = f"Strongest pair: {x} and {y}, {_signed(r, 2)} over {k} sessions"
        short = len(a) - len(valued)
        if short:
            head += f" · {short} of {_n(len(a), 'pair')} under {MIN_N} shared sessions"
        state = "ok" if not short else "partial"
        text = "daily closes, log returns; n is the shared sessions per pair"
    if stale:
        head = f"Stale · closes to {_day(last)} · {head}"
    chart = {"id": "market.correlation", "title": f"Correlation, last {CORR_SESSIONS} sessions",
             "headline": head, "kind": "matrix", "y": {"kind": "category", "values": names},
             "state": state, "state_text": text, "n": max(n, default=0),
             "series": [{"id": "corr", "label": "Correlation", "mark": "cell", "unit": "coef",
                         "precision": 2, "src": "tape_closes", "a": a, "b": b, "v": v, "n": n,
                         "asof": asof, "srcs": None, "flag": flag if any(flag) else None,
                         "note": None}],
             "markers": [], "table": {"caption": "Correlation by pair"}}
    return chart, src


def _sectors(rows: list, frm: date, to: date, state: str, said: str | None) -> dict:
    """The share of each sector's stocks in an uptrend, the last session of each week."""
    cells: dict[tuple[str, date], tuple] = {}
    for r in rows:
        name = SECTORS.get(r["symbol"] or "")
        try:
            d, v = date.fromisoformat(r["payload"]["date"]), float(r["payload"]["ratio"]) * 100
        except (KeyError, TypeError, ValueError):
            continue
        week = d - timedelta(days=d.weekday())
        if not name or not frm <= d <= to:
            continue
        if (name, week) not in cells or cells[name, week][0] < d:
            cells[name, week] = (d, round(v, 1), r["source_ts"])
    weeks = sorted({w for _, w in cells})
    last = {s: cells.get((s, weeks[-1]), (None, None))[1] for s, _ in cells} if weeks else {}
    order = sorted(last, key=lambda s: (last[s] is None, -(last[s] or 0), s))
    t, y, v, asof, flag = [], [], [], [], []
    for w in weeks:
        newest = max(c[2] for (_, ww), c in cells.items() if ww == w)
        for s in order:
            c = cells.get((s, w))
            t.append(w.isoformat())
            y.append(s)
            v.append(c[1] if c else None)
            asof.append(c[2] if c else newest)
            flag.append(0 if c else NO_DATA)
    if weeks and state in ("stale", "blind"):
        for i, w in enumerate(t):
            if w == weeks[-1].isoformat():
                flag[i] = STALE if state == "stale" else BLIND
    if not order:
        head, chart_state = "Sectors: no uptrend CSV on your tape yet", "empty"
        text = "share of each sector's stocks in an uptrend · " + NO_CSV
    else:
        top, bot = order[0], [s for s in order if last[s] is not None][-1]
        rise = {s: last[s] - cells[s, weeks[-5]][1] for s in order
                if len(weeks) >= 5 and last[s] is not None and (s, weeks[-5]) in cells}
        up = max(rise, key=lambda s: (rise[s], s)) if rise else None
        gain = f"▲ {rise[up]:.0f} pts over 4 weeks" if up and round(rise[up]) > 0 else None
        head = f"{top} leads at {last[top]:.0f}%" + (f", {gain}" if gain and up == top else "")
        if gain and up != top:
            head += f"; {up} rose most, {gain}"
        head += f"; {bot} trails at {last[bot]:.0f}%"
        if said:
            head = f"{said} · {head}"
        chart_state = "ok" if all(f == 0 for f in flag) else "partial"
        text = "share of each sector's stocks in an uptrend, last session of each week;" \
            " not sector returns"
    return {"id": "market.sectors", "title": "Sector participation by week",
            "headline": head, "kind": "heatmap",
            "x": {"kind": "week", "from": frm.isoformat(), "to": to.isoformat()},
            "y": {"kind": "category", "values": order}, "state": chart_state,
            "state_text": text, "n": len(weeks),
            "series": [{"id": "sector_week", "label": "Uptrend ratio", "mark": "cell",
                        "unit": "pct", "precision": 0, "src": "uptrend_csv", "t": t, "y": y,
                        "v": v, "asof": asof, "srcs": None, "flag": flag if any(flag) else None,
                        "note": None}],
            "markers": [], "table": {"caption": "Sectors by week"}}


def _market(symbol: str) -> str:
    return "HK" if symbol.startswith("HK.") else "US"


def _moomoo_dates(data: Path) -> dict[str, dict]:
    """moomoo's earnings calendar of each market it is in for and reads: {market: {ts, whole,
    dates: {symbol: its next report's day}}}."""
    try:
        doc = json.loads((data / moomoo_lists.EARNINGS).read_bytes())
    except (OSError, ValueError):
        return {}
    out = {}
    for m in ("US", "HK"):
        try:
            out[m] = {"ts": _iso(doc[m]["ts"]), "whole": bool(doc[m]["whole"]),
                      "dates": {s: date.fromisoformat(d) for s, d in doc[m]["dates"].items()}}
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return out


def _events(data, now, today, plans, watch, status, feeds) -> tuple:
    """The next 14 days of earnings dates and whose names they touch: Finnhub's on your tape, and
    moomoo's for a name Finnhub wasn't asked about in 2 days, when moomoo answered since.
    (chart, its sources)."""
    seen, window, asked = {}, None, {}  # asked: when Finnhub last answered for a name
    for day in _span(today - timedelta(days=31), now.astimezone(UTC).date()):
        for rec in bars.records(data, "finnhub", day, feed="earnings") + bars.records(
                data, "finnhub", day, feed="earnings_window"):
            try:
                if render._ts(rec["received_ts"]) > now:
                    continue
                p = rec["payload"]
                if rec["feed"] == "earnings_window":
                    window = rec if not window or rec["received_ts"] >= window["received_ts"] \
                        else window
                    told_of = p.get("symbols") or []
                else:
                    seen[p["symbol"], p["year"], p["quarter"]] = (day, rec)
                    told_of = [p["symbol"]]
                for s in told_of:
                    asked[s] = max(asked.get(s, ""), _iso(rec["received_ts"]))
            except (KeyError, TypeError, ValueError):
                continue
    last = today + timedelta(days=EVENT_DAYS)

    def mark(sym: str, when: date, src: str, received: str, ref: str | None, hour="") -> dict:
        return {"t": when.isoformat(), "kind": "earnings", "label": f"{sym} earnings{hour}",
                "src": src, "asof": _iso(received), "ref": ref, "symbols": [sym],
                "touches": {"holdings": [], "plans": [i for i, s in plans if s == sym],
                            "watchlist": [sym] if sym in watch else []}}

    markers = []
    for day, rec in seen.values() if window else ():
        p = rec["payload"]
        try:
            when = date.fromisoformat(p["date"])
        except (KeyError, TypeError, ValueError):
            continue
        if not today <= when <= last:
            continue
        markers.append(mark(p["symbol"], when, "finnhub_cal", rec["received_ts"],
                            bars.ref("finnhub", day, rec["sha256"]), HOUR.get(p.get("hour"), "")))
    names = list(dict.fromkeys([*(s for _, s in plans), *watch]))
    pairs = {s.replace("/", "-") for n in render.CRYPTO for s in feeds[n].get("symbols") or []}
    limit = timedelta(days=2)
    old, asked = _iso((now - limit).isoformat()), asked if window else {}
    rest = [s for s in names if s not in pairs and asked.get(s, "") <= old]
    cals = _moomoo_dates(data)
    mine = [s for s in rest if (c := cals.get(_market(s))) and c["ts"] > asked.get(s, "")]
    dates = {s: (d, c["ts"]) for s in mine
             if (d := (c := cals[_market(s)])["dates"].get(s))}
    used = [cals[m] for m in sorted({_market(s) for s in mine} or (
        set() if rest or window else {"US"})) if m in cals]
    waiting = sorted({_market(s) for s in rest if s not in asked} - cals.keys())
    markers = [m for m in markers if m["symbols"][0] not in dates] + [
        mark(s, d, "moomoo_cal", ts, None) for s, (d, ts) in dates.items() if today <= d <= last]
    sources, gone = {}, []

    def told(key: str, name: str, received: str, note: str | None) -> None:
        stale_at = render._ts(received) + limit
        stale = now >= stale_at
        if stale:
            gone.append(render._ts(received).date())
        sources[key] = source(render.LABEL[name], "earnings calendar, 30 days ahead",
                              _iso(received), now, limit="2 days", stale_at=stale_at,
                              state="stale" if stale else "ok",
                              since=stale_at.isoformat() if stale else None,
                              licence=_lic(feeds, name), note=note)

    if window and (_iso(window["received_ts"]) > old or not used
                   or any(m["src"] == "finnhub_cal" for m in markers)):
        told("finnhub_cal", "finnhub", window["received_ts"],
             "purged if the Finnhub key is cancelled")
    if used:
        told("moomoo_cal", "moomoo", min(c["ts"] for c in used),
             None if all(c["whole"] for c in used) else "moomoo's answer may have been cut short")
    markers.sort(key=lambda m: (m["t"], m["symbols"][0]))
    if sources:
        touch = sum(bool(m["touches"]["plans"]) for m in markers)
        head = (f"{_n(len(markers), 'earnings date')} in the next 2 weeks, "
                + (f"{touch} touching your plans" if touch else "none touching your plans")
                if markers else "No earnings dates for your names in the next 2 weeks")
        if waiting:
            head += f" · {' and '.join(waiting)} dates aren't in yet"
        if gone:
            head = f"Stale · calendar from {_day(min(gone))} · {head}"
        state, text = "partial" if waiting else "ok", ONLY_EARNINGS
    else:
        why = "the earnings calendar isn't in yet" if status.keys() & {"finnhub", "moomoo"} else \
            "earnings dates come once moomoo OpenD is signed in"
        sources["moomoo_cal"] = source("moomoo", "earnings calendar, 30 days ahead", None, now,
                                       limit="2 days", state="no data",
                                       licence=_lic(feeds, "moomoo"), note=why)
        head, state, text = f"Next 2 weeks: {why}", "empty", why
    chart = {"id": "market.events", "title": "Next 2 weeks", "headline": head,
             "kind": "timeline", "x": {"kind": "day", "from": today.isoformat(),
                                       "to": last.isoformat()},
             "state": state, "state_text": text, "n": len(markers), "series": [],
             "markers": markers, "table": {"caption": "Events by day"}}
    return chart, sources


def market(data_dir: Path, now: datetime, frm: date | None = None,
           to: date | None = None) -> dict:
    """The market view: breadth and regime lanes on one daily axis, sectors by week, the
    correlation of your names, and the next two weeks of events. Every chart's headline
    states its finding or the honest reason it has none."""
    data = Path(data_dir)
    feeds, today = load_feeds(), now.astimezone(NEW_YORK).date()
    to = to or today
    first = to - timedelta(days=MARKET_DAYS)
    frm = max(frm or first, first)
    live = to >= today
    status, lag = render._feeds(data, now)
    csv_rows, sources, states = _csv(data, now, status, feeds, live)

    def days(feed, symbol, col, scale, nd):
        pts = []
        for r in csv_rows[feed]:
            p = r["payload"]
            if r["symbol"] != symbol or not frm.isoformat() <= p[col[0]] <= to.isoformat():
                continue
            try:
                v = round(float(p[col[1]]) * scale, nd)
            except (KeyError, TypeError, ValueError):
                v = None
            pts.append((p[col[0]], v, r["source_ts"]))
        return pts

    breadth = days("breadth", None, ("Date", "Breadth_Index_8MA"), 1, 4)
    uptrend = days("uptrend", "all", ("date", "ratio"), 100, 2)
    dist, sources["fmp_eod"] = _distribution(data, now, frm, to, status, feeds, live)
    crypto, sources["crypto_regime"], words, crypto_why = _regime(
        data, now, frm, to, status, feeds, live)
    if sources["crypto_regime"]["state"] == "no data":  # no day recorded yet: said in words only
        crypto = []
        del sources["crypto_regime"]
    lanes = [_lane("breadth_8ma", "Breadth index, 8-day", "line", "breadth_csv", breadth,
                   states["breadth"], None if breadth else NO_CSV, unit="ratio", precision=2),
             _lane("uptrend_all", "Uptrend ratio, all stocks", "line", "uptrend_csv", uptrend,
                   states["uptrend"], None if uptrend else NO_CSV, unit="pct", precision=1),
             *dist,
             *crypto]

    def lead(feed: str) -> str | None:
        """"Stale · uptrend data to Wed 25 Nov" while a CSV's live tail is stale or blind."""
        if states[feed] not in ("stale", "blind"):
            return None
        when = date.fromisoformat(sources[f"{feed}_csv"]["as_of"])
        return f"{states[feed].capitalize()} · {feed} data to {_day(when)}"

    said = lead("breadth" if breadth else "uptrend")
    parts = []
    vals = [v for _, v, _ in breadth if v is not None]
    if vals:
        part = f"Breadth index {vals[-1]:.2f}"
        if len(vals) > 5:
            part += f", {_change(vals[-1] - vals[-6], 2)} in 5 sessions"
        parts.append(part)
    if [v for _, v, _ in uptrend if v is not None]:
        parts.append(f"uptrend ratio {[v for _, v, _ in uptrend if v is not None][-1]:.1f}%")
    for s in dist:
        if s["v"]:
            sym = s["id"].rsplit("_", 1)[1].upper()
            parts.append(f"{_n(s['v'][-1], 'distribution day')} on {sym} in {DIST_SESSIONS}"
                         " sessions")
            break
    if words:
        parts.append(f"BTC {words[-1][1]}")
    missing = [f"{s['label']}: {s['note']}" for s in lanes
               if s["note"] and not s["t"] and s["src"] != "crypto_regime"]
    if crypto_why:
        missing.append(f"Bitcoin's regime {crypto_why}")
    if not parts:
        head = "Not enough market data yet · " + (
            "breadth CSVs not fetched" if not csv_rows["breadth"] else "no values in range")
        if crypto_why:
            head += f" · Bitcoin's regime {crypto_why}"
    else:
        head = " · ".join(parts)
        head = head[0].upper() + head[1:]
        if said:
            head = f"{said} · {head}"
    axis = {d for s in lanes for d in s["t"]}
    board = {"id": "market.breadth", "title": "Breadth and regime", "headline": head,
             "kind": "lanes", "x": {"kind": "day", "from": frm.isoformat(), "to": to.isoformat()},
             "state": "empty" if not axis else "partial" if missing else "ok",
             "state_text": " · ".join(missing) or None, "n": len(axis), "series": lanes,
             "markers": [], "table": {"caption": "Breadth and regime by day"}}

    plans = _plans(data / "state" / "journal.db", today)
    watch = collectors.watchlist(data)
    names = list(dict.fromkeys([s for _, s in plans] + watch))
    corr, sources["tape_closes"] = _correlation(data, now, to, names, feeds, live)
    events, calendars = _events(data, now, today, plans, watch, status, feeds)
    sources |= calendars
    sectors = _sectors(csv_rows["uptrend"], frm, to, states["uptrend"], lead("uptrend"))
    return envelope("market", now, frm, to, render._banner(status, lag), sources,
                    [board, sectors, corr, events])


ME_DAYS = 365  # the me view's default window, in calendar days
BIN = 0.5  # the R-multiple histogram's bin width, in R
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
WATCHER = {"halt": "halts", "filing": "filings", "plan": "your plans"}  # outbox kind
NO_CLOSED = "No closed positions yet · record fills with Took it"
UNDER = f"under n {MIN_N}"


def _rr(x: float) -> str:
    return f"{_signed(x, 2)}R"


def _query(journal: Path):
    """q(sql, args) on one read connection, and its close; a missing table reads as no rows."""
    if not journal.exists():
        return (lambda sql, args=(): []), (lambda: None)
    db = sqlite3.connect(journal, timeout=5)
    db.row_factory = sqlite3.Row

    def q(sql, args=()):
        try:
            return db.execute(sql, args).fetchall()
        except sqlite3.OperationalError:
            return []
    return q, db.close


def _positions(q, frm: date, to: date) -> list[dict]:
    """Closed positions by close time in [frm, to] (New York dates), as the journal rows of
    the me view: what entries.positions() derives, plus the plan's setup and skill, the
    posture call in force at the first entry, any gate override before it, MAE/MFE and the
    owner's end-of-day "Did you enter it?"."""
    calls = [(r["ts"], r["verdict"]) for r in q(
        "SELECT ts, verdict FROM calls WHERE kind = 'posture' ORDER BY ts, id")]
    out = []
    for (pid,) in q("SELECT DISTINCT plan_id FROM fills ORDER BY plan_id"):
        for p in entries.positions(q, pid):
            closed = render._ts(p["closed"]) if p["closed"] else None
            if not closed or not frm <= closed.astimezone(NEW_YORK).date() <= to:
                continue
            plan_ = q("SELECT symbol, setup, skill FROM plans WHERE id = ? AND version = ?",
                      (pid, p["version"]))[0]
            opened = render._ts(p["opened"])
            at = [v for ts, v in calls if render._ts(ts) <= opened]
            regime = "no posture call" if not at else at[-1] if at[-1] in render.VERDICT \
                else "not enough data"
            gate = q("SELECT gate FROM overrides WHERE plan_id = ? AND ts <= ? ORDER BY id"
                     " DESC LIMIT 1", (pid, opened.astimezone(UTC).isoformat()))
            said = q("SELECT answer FROM eod_answers WHERE question = 'entered' AND"
                     " plan_id = ? AND source = 'app' ORDER BY id DESC LIMIT 1", (pid,))
            ex = entries.excursion(q, p) or {}
            out.append({
                "id": f"fill:{p['fill_ids'][-1]}", "plan_id": pid, "symbol": plan_["symbol"],
                "side": p["side"], "setup": plan_["setup"] or "no setup",
                "skill": plan_["skill"], "regime": regime,
                "opened": opened.astimezone(UTC).isoformat(timespec="seconds"),
                "closed": closed.astimezone(UTC).isoformat(timespec="seconds"), "r": p["r"],
                "mae_r": ex.get("mae_r"), "mfe_r": ex.get("mfe_r"),
                "gate_override": gate[0]["gate"] if gate else None,
                "entered": entries.ENTERED.get(said[0]["answer"]) if said else None,
                "note": p["note"], "state": "closed", "src": "journal",
                "mae_src": "excursions" if ex.get("mae_r") is not None else None,
                "asof": closed.astimezone(UTC).isoformat(timespec="seconds")})
    return sorted(out, key=lambda r: (r["closed"], r["id"]))


def _group(rows: list, key) -> list[tuple]:
    """(label, n, win %, mean R, newest close) per group, most n first; values None under
    MIN_N. A group whose key is None is left out (not known)."""
    by: dict = {}
    for r in rows:
        if key(r) is not None:
            by.setdefault(key(r), []).append(r)
    out = []
    for g, rs in by.items():
        ok = len(rs) >= MIN_N
        out.append((g, len(rs), round(100 * sum(r["r"] > 0 for r in rs) / len(rs)) if ok
                    else None, round(statistics.fmean(r["r"] for r in rs), 2) if ok else None,
                    max(r["asof"] for r in rs)))
    return sorted(out, key=lambda g: (-g[1], g[0]))


def _flag(flag: list) -> list | None:
    return flag if any(flag) else None


RESAMPLES = 10000  # the scorecard's bootstrap


def _interval(rs: list) -> tuple[float, float]:
    """The 95% percentile bootstrap interval on mean R: 10,000 resamples drawn with repeats,
    seed 19 for each group, so a group's interval depends only on its own positions."""
    rng = random.Random(19)
    means = sorted(statistics.fmean(rng.choices(rs, k=len(rs))) for _ in range(RESAMPLES))
    return round(means[int(0.025 * RESAMPLES)], 2), round(means[int(0.975 * RESAMPLES) - 1], 2)


def _bars(cid: str, title: str, word: str, rows: list, key, empty: str,
          scorecard: bool = False) -> dict:
    """Win rate and expectancy (mean R) by group, each with its n. With scorecard, the
    expectancy series also carries lo and hi (a 95% bootstrap interval on mean R, from n
    MIN_N) and edge per group: true only with n MIN_N closed positions and lo above 0."""
    gs = _group(rows, key)
    y, n, asof = [g[0] for g in gs], [g[1] for g in gs], [g[4] for g in gs]
    flag = [0 if g[2] is not None else NO_DATA for g in gs]

    def series(sid, label, unit, precision, v):
        return {"id": sid, "label": label, "mark": "bar", "unit": unit, "precision": precision,
                "src": "journal", "y": y, "v": v, "n": n, "asof": asof, "srcs": None,
                "flag": _flag(flag), "note": f"a value needs n {MIN_N}"}
    shown = [g for g in gs if g[2] is not None]
    short = len(gs) - len(shown)
    if not gs:
        head, state = empty, "empty"
    elif shown:
        g = max(shown, key=lambda g: (g[3], g[0]))
        head = f"Best expectancy: {g[0]}, {_rr(g[3])} a position, {g[2]}% won, n {g[1]}"
        if short:
            head += f" · {short} of {_n(len(gs), word)} {UNDER}"
    else:
        head = f"No {word} has n {MIN_N} yet · most is {gs[0][0]}, n {gs[0][1]}"
    expectancy = series("expectancy", "Expectancy, mean R", "r", 2, [g[3] for g in gs])
    text = f"win rate and mean R of closed positions; a group shows a value from n {MIN_N}"
    if scorecard:
        lo, hi, edge, real = [], [], [], []
        for g in gs:
            # Practice positions (practice.positions, tagged practice: True) never count
            # toward an edge. me() keeps them out of the real charts' rows; this is the
            # second lock.
            rs = [r["r"] for r in rows if key(r) == g[0] and not r.get("practice")]
            a, b = _interval(rs) if len(rs) >= MIN_N else (None, None)
            lo.append(a)
            hi.append(b)
            edge.append(a is not None and a > 0)
            real.append(rs)
        expectancy.update(lo=lo, hi=hi, edge=edge)
        text += f"; edge: n {MIN_N} and a 95% bootstrap interval on mean R above 0"
        best = [(a, b, g[0], rs) for g, a, b, e, rs in zip(gs, lo, hi, edge, real) if e]
        if best:
            a, b, name, rs = max(best)
            head = f"Edge shown: {name}, mean {_rr(statistics.fmean(rs))}, 95% interval" \
                f" {_signed(a, 2)} to {_signed(b, 2)}, n {len(rs)}"
        elif gs:
            head += f" · no {word} shows an edge yet (needs n {MIN_N} and an interval above 0)"
    return {"id": cid, "title": title, "headline": head, "kind": "bars",
            "y": {"kind": "category", "values": y},
            "state": "empty" if not gs else "partial" if short else "ok",
            "state_text": text, "n": sum(n), "series": [
                series("win_rate", "Win rate", "pct", 0, [g[2] for g in gs]), expectancy],
            "markers": [], "table": {"caption": f"{title} by {word}"}}


def _equity(rows: list, frm: date, to: date) -> dict:
    t, eq, dd, asof = [], [], [], []
    cum = peak = 0.0
    for r in rows:
        cum += r["r"]
        peak = max(peak, cum)
        t.append(r["closed"])
        eq.append(round(cum, 4))
        dd.append(round(cum - peak, 4))
        asof.append(r["asof"])
    if rows:
        head = f"{_rr(cum)} over {_n(len(rows), 'closed position')} · " + (
            f"deepest drawdown {_rr(min(dd))}" if min(dd) < 0 else "no drawdown")
    else:
        head = NO_CLOSED

    def series(sid, label, mark, v):
        return {"id": sid, "label": label, "mark": mark, "unit": "r", "precision": 2,
                "src": "journal", "t": t, "v": v, "asof": asof, "srcs": None, "flag": None,
                "note": None}
    return {"id": "me.equity", "title": "Equity in R", "headline": head, "kind": "lanes",
            "x": {"kind": "time", "from": frm.isoformat(), "to": to.isoformat()},
            "state": "ok" if rows else "empty",
            "state_text": "realised R of each closed position, cumulative by close time;"
            " private, stays in the app", "n": len(rows),
            "series": [series("equity_r", "Cumulative R", "step", eq),
                       series("drawdown_r", "Drawdown from the peak, R", "area", dd)],
            "markers": [], "table": {"caption": "Equity in R by close"}}


def _histogram(rows: list, as_of: str | None) -> dict:
    rs = [r["r"] for r in rows]
    x, v, asof = [], [], []
    if rs:
        lo, hi = math.floor(min(rs) / BIN), math.floor(max(rs) / BIN)
        for k in range(lo, hi + 1):
            mine = [r for r in rows if math.floor(r["r"] / BIN) == k]
            x.append(round(k * BIN, 2))
            v.append(len(mine))
            asof.append(max((r["asof"] for r in mine), default=as_of))
    if not rs:
        head = NO_CLOSED
    elif len(rs) < MIN_N:
        head = f"{_n(len(rs), 'closed position')} · a median needs n {MIN_N}"
    else:
        won = sum(r > 0 for r in rs)
        head = f"{won} of {len(rs)} closed above 0R · median {_rr(statistics.median(rs))}"
    return {"id": "me.r_hist", "title": "R-multiples", "headline": head,
            "kind": "histogram", "state": "ok" if rs else "empty",
            "state_text": f"how each closed position ended, in {BIN}R bins; x is a bin's low"
            " edge", "n": len(rs),
            "series": [{"id": "r_bins", "label": "Closed positions", "mark": "bar",
                        "unit": "count", "precision": 0, "src": "journal", "x": x, "w": BIN,
                        "v": v, "n": v, "asof": asof, "srcs": None, "flag": None,
                        "note": None}],
            "markers": [], "table": {"caption": "R-multiples by bin"}}


def _excursions(rows: list, total: int, said: str | None, state: str) -> dict:
    pts = [r for r in rows if r["mae_r"] is not None]
    flag = [0] * len(pts)
    if not total:
        head = NO_CLOSED
    elif not pts:
        head = "No MAE or MFE yet · no price on your tape while your positions were open"
    elif len(pts) < MIN_N:
        head = f"{_n(len(pts), 'position')} with MAE and MFE · medians need n {MIN_N}"
    else:
        head = (f"Median MAE {_rr(statistics.median(r['mae_r'] for r in pts))}, median MFE"
                f" {_rr(statistics.median(r['mfe_r'] for r in pts))}, n {len(pts)}")
    if said and total:
        head = f"{said} · {head}"
    missing = total - len(pts)
    return {"id": "me.mae_mfe", "title": "Excursions", "headline": head, "kind": "scatter",
            "state": "empty" if not pts else "partial" if missing else "ok",
            "state_text": "worst point (MAE) against best point (MFE), in R" + (
                f" · {missing} of {_n(total, 'position')} with no price on your tape"
                if missing else ""), "n": len(pts),
            "series": [{"id": "mae_mfe", "label": "MAE against MFE, R", "mark": "point",
                        "unit": "r", "precision": 2, "src": "excursions",
                        "x": [r["mae_r"] for r in pts], "v": [r["mfe_r"] for r in pts],
                        "refs": [r["id"] for r in pts], "asof": [r["asof"] for r in pts],
                        "srcs": None, "flag": _tail(flag, state), "note": None}],
            "markers": [], "table": {"caption": "Excursions by position"}}


_ACTUAL: dict = {}  # (data dir, call id): a forecast's final outcome, known once until + STEP


def _forecasts(data: Path, q, frm: date, to: date, now: datetime) -> tuple[list, int, int,
                                                                           int, int]:
    """(scored [(prob_pct, target first, until)], neither, pending, gaps, hindsight): Time
    Machine forecasts made in [frm, to], each the first run of its plan version and entry made
    before until (D4 journals prob_pct only on that one). Once until has passed, the owner's
    5-minute bars after the entry bar up to until, as the tape stood at until, say which side
    came first. Neither side is outside the forecast's event: counted, not scored. Pending
    (until not passed) is never estimated. A gap (a bar missing, or the tape short of until,
    one STEP after until) can't be scored and never will be: the tape at until is final.
    Hindsight: a side was hit by a bar that closed by the call's journal time, so the outcome
    was known when the forecast was made; not scored. A final outcome is memoized: the view
    is recomputed every minute and re-reading the tape for it changes nothing."""
    scored, neither, pending, gaps, hindsight, seen, coin = [], 0, 0, 0, 0, set(), {}
    for c in q("SELECT id, ts, subject, reasoning, prob_pct FROM calls WHERE kind ="
               " 'timemachine' AND prob_pct IS NOT NULL AND ts >= ? AND ts < ? ORDER BY id",
               (_utc(frm), _utc(to + timedelta(days=1)))):
        r = json.loads(c["reasoning"])
        key = (r.get("plan"), r.get("version"), r.get("at"))
        if r.get("status") != "ok" or not r.get("prob_event") or key in seen:
            continue
        seen.add(key)
        at, until = (datetime.fromisoformat(r[k]) for k in ("at", "until"))
        final = now >= until + timemachine_mod.STEP
        memo = (str(data), c["id"])
        if memo in _ACTUAL:
            got = _ACTUAL[memo]
        elif now >= until:
            if c["subject"] not in coin:
                coin[c["subject"]] = entries.crypto(c["subject"])
            got = timemachine_mod.actual(
                intraday.bars_until(data, c["subject"], "5m", until,
                                    crypto=coin[c["subject"]], since=at),
                at, until, r["side"], r["stop"], r["target"], render._ts(c["ts"]))
            if final:
                _ACTUAL[memo] = got
        else:
            got = None
        if got is None:
            if final:
                gaps += 1
            else:
                pending += 1
        elif got == "neither":
            neither += 1
        elif got == "hindsight":
            hindsight += 1
        else:
            scored.append((c["prob_pct"], got == "target", until.astimezone(UTC).isoformat()))
    return scored, neither, pending, gaps, hindsight


def _buckets(pts: list) -> tuple[list, list, list, list]:
    """(x, v, n, asof) by 10-point bucket of (stated %, held, asof); v None under MIN_N."""
    by: dict = {}
    for p, held, at in pts:
        by.setdefault(int(p // 10 * 10), []).append((held, at))
    x = sorted(by)
    n = [len(by[b]) for b in x]
    v = [round(100 * sum(h for h, _ in by[b]) / len(by[b])) if len(by[b]) >= MIN_N else None
         for b in x]
    return x, v, n, [max(a for _, a in by[b]) for b in x]


def _calibration(q, frm: date, to: date, said: str | None,
                 tm: tuple = ([], 0, 0, 0, 0)) -> dict:
    """Posture calls whose % code stated, by 10-point bucket: how often each held (SPY's +5
    close on the verdict's side of the call's price). Then Time Machine forecasts (tm, from
    _forecasts), the same buckets: how often the target came first. A bucket under MIN_N shows
    only n; the Brier score shows from n MIN_N scored."""
    pts, pending = [], 0
    for r in q("SELECT c.verdict, c.prob_pct, o.value, o.filled_ts, i.payload_json FROM calls c"
               " JOIN outcomes o ON o.call_id = c.id AND o.horizon = 5"
               " JOIN inputs i ON i.snapshot_id = c.snapshot_id AND i.source LIKE '%quote'"
               " WHERE c.kind = 'posture' AND c.prob_pct IS NOT NULL AND c.ts >= ? AND c.ts < ?",
               (_utc(frm), _utc(to + timedelta(days=1)))):
        price = json.loads(r["payload_json"]).get("price")
        if r["verdict"] not in render.VERDICT or price is None:
            continue
        if r["value"] is None:
            pending += 1
            continue
        held = r["value"] >= price if r["verdict"] == render.ALLOWED else r["value"] < price
        pts.append((r["prob_pct"], held, _iso(r["filled_ts"])))
    x, v, n, asof = _buckets(pts)
    scored, neither, tm_pending, gaps, hindsight = tm
    tx, tv, tn, tasof = _buckets(scored)
    shown = [(b, k, m) for b, k, m in zip(x, v, n) if k is not None]
    if not x:
        head = "No posture call states a % yet · set prob_pct under posture in your rules.yaml"
    elif shown:
        b, k, m = max(shown, key=lambda s: (s[2], s[0]))
        head = f"Stated {b}–{b + 9}%: held {k}%, n {m}"
        if len(shown) < len(x):
            head += f" · {len(x) - len(shown)} of {_n(len(x), 'bucket')} {UNDER}, hidden"
    else:
        head = f"No bucket has n {MIN_N} yet · {_n(sum(n), 'scored call')}"
    tm_text = ""
    if scored or neither or tm_pending or gaps or hindsight:
        score = timemachine_mod.brier([(p, y) for p, y, _ in scored])
        head += f" · Time Machine: Brier {score:.2f}, n {len(scored)} · 0 is perfect, 0.25 is" \
            " a coin flip at 50%" if len(scored) >= MIN_N else \
            f" · Time Machine: n {len(scored)} scored, a Brier score needs n {MIN_N}"
        tm_text = "; Time Machine forecasts: target before stop, the stop first inside one" \
            " bar, on your 5-minute bars to until" + "".join(
                f" · {k} {w}" for k, w in (
                    (neither, "hit neither side, not scored"),
                    (hindsight, "stated after a side was hit, not scored"),
                    (gaps, "with a gap on your tape, not scored"),
                    (tm_pending, "pending, never estimated")) if k)
    if said:
        head = f"{said} · {head}"
    hidden = sum(k is None for k in v + tv)
    note = f"a bucket needs n {MIN_N}"
    series = [{"id": "buckets", "label": "Posture calls held", "mark": "point", "unit": "pct",
               "precision": 0, "src": "posture", "x": x, "w": 10, "v": v, "n": n,
               "asof": asof, "srcs": None,
               "flag": _flag([0 if k is not None else NO_DATA for k in v]), "note": note}]
    if tx:
        series.append({"id": "timemachine", "label": "Time Machine, target first",
                       "mark": "point", "unit": "pct", "precision": 0, "src": "timemachine",
                       "x": tx, "w": 10, "v": tv, "n": tn, "asof": tasof, "srcs": None,
                       "flag": _flag([0 if k is not None else NO_DATA for k in tv]),
                       "note": note})
    if len(scored) >= MIN_N:
        series.append({"id": "brier", "label": "Time Machine Brier score, 0 is perfect",
                       "unit": "score", "precision": 2, "src": "timemachine",
                       "v": [round(score, 2)], "n": [len(scored)],
                       "asof": [max(a for _, _, a in scored)], "srcs": None, "flag": None,
                       "note": None})
    return {"id": "me.calibration", "title": "Calibration", "headline": head,
            "kind": "reliability", "state": "empty" if not x + tx else "partial"
            if hidden else "ok",
            "state_text": "posture calls, % stated by code, never by the AI; held: SPY's"
            " +5 close on the verdict's side" + (
                f" · {pending} pending, never estimated" if pending else "") + tm_text,
            "n": sum(n) + sum(tn), "series": series,
            "markers": [], "table": {"caption": "Calibration by stated %"}}


def _ratings(data: Path, q, frm: date, to: date) -> tuple[dict, str | None]:
    """P1 and P2 alerts per watcher: your latest rating of each, Useful or Noise."""
    latest = {r["outbox_id"]: (r["rating"], r["ts"]) for r in q(
        "SELECT outbox_id, rating, ts FROM alert_ratings ORDER BY id")}
    by: dict = {}
    for r in render._rows(data / "state" / "state.db",
                          "SELECT id, kind, created_ts FROM outbox WHERE priority IN ('P1', 'P2')"
                          " AND created_ts >= ? AND created_ts < ? ORDER BY id",
                          (_utc(frm), _utc(to + timedelta(days=1)))):
        by.setdefault(WATCHER.get(r["kind"], r["kind"] or "other"), []).append(
            (latest.get(r["id"]), _iso(r["created_ts"])))
    y = sorted(by, key=lambda w: (-len(by[w]), w))
    useful = [sum(x[0][0] == "useful" for x in by[w] if x[0]) for w in y]
    noise = [sum(x[0][0] == "noise" for x in by[w] if x[0]) for w in y]
    rated = [u + k for u, k in zip(useful, noise)]
    share = [round(100 * u / m) if m >= MIN_N else None for u, m in zip(useful, rated)]
    asof = [max([_iso(x[0][1]) for x in by[w] if x[0]] or [max(a for _, a in by[w])])
            for w in y]
    srcs = ["ratings" if m else "alerts" for m in rated]
    flag = [0 if k is not None else NO_DATA for k in share]
    total = sum(len(by[w]) for w in y)
    if not total:
        head = "No P1 or P2 alerts in this range"
    elif not sum(rated):
        head = f"{_n(total, 'alert')}, none rated yet · rate each Useful or Noise"
    elif sum(rated) < MIN_N:  # no split under n 30, not even the overall one
        head = f"{_n(total, 'alert')}, n {sum(rated)} rated · a share needs n {MIN_N} rated"
    else:
        head = f"{sum(rated)} of {_n(total, 'alert')} rated: {sum(useful)} useful," \
            f" {sum(noise)} noise"
        shown = [(w, k, m) for w, k, m in zip(y, share, rated) if k is not None]
        if shown:
            w, k, m = max(shown, key=lambda s: (s[2], s[0]))
            head += f" · {w}: {k}% useful, n {m}"
        else:
            head += f" · a watcher's share needs n {MIN_N} rated"

    def series(sid, label, unit, v, n):
        return {"id": sid, "label": label, "mark": "bar", "unit": unit, "precision": 0,
                "src": "ratings", "y": y, "v": v, "n": n, "asof": asof,
                "srcs": srcs if set(srcs) != {"ratings"} else None,
                "flag": _flag(flag) if sid == "useful_pct" else None, "note": None}
    newest = max((a for w in y for _, a in by[w]), default=None)
    chart = {"id": "me.ratings", "title": "Alerts, Useful or Noise", "headline": head,
             "kind": "bars", "y": {"kind": "category", "values": y},
             "state": "empty" if not total else "partial" if None in share else "ok",
             "state_text": "P1 and P2 alerts by watcher, your latest rating of each; a share"
             f" needs n {MIN_N} rated", "n": total,
             "series": [series("useful", "Useful", "count", useful, rated),
                        series("noise", "Noise", "count", noise, rated),
                        series("useful_pct", "Useful, share of rated", "pct", share, rated)],
             "markers": [], "table": {"caption": "Alerts by watcher"}}
    return chart, newest


def _hours(rows: list) -> dict:
    """Mean R by New York weekday and hour of the first entry, each cell with its n."""
    cells: dict = {}
    for r in rows:
        t = render._ts(r["opened"]).astimezone(NEW_YORK)
        cells.setdefault((t.weekday(), t.hour), []).append(r)
    keys = sorted(cells)
    x, y, v, n, asof, flag = [], [], [], [], [], []
    for d, h in keys:
        rs = cells[d, h]
        ok = len(rs) >= MIN_N
        x.append(h)
        y.append(WEEKDAYS[d])
        n.append(len(rs))
        v.append(round(statistics.fmean(r["r"] for r in rs), 2) if ok else None)
        asof.append(max(r["asof"] for r in rs))
        flag.append(0 if ok else NO_DATA)
    shown = [i for i, k in enumerate(v) if k is not None]
    if not keys:
        head = NO_CLOSED
    elif shown:
        i = max(shown, key=lambda i: (n[i], -i))
        head = f"{y[i]} {x[i]:02d}:00 ET: mean {_rr(v[i])}, n {n[i]}"
        if len(shown) < len(keys):
            head += f" · {len(keys) - len(shown)} of {_n(len(keys), 'cell')} {UNDER}"
    else:
        i = max(range(len(keys)), key=lambda i: (n[i], -i))
        head = f"No entry hour has n {MIN_N} yet · busiest is {y[i]} {x[i]:02d}:00 ET, n {n[i]}"
    return {"id": "me.entry_time", "title": "When you enter", "headline": head,
            "kind": "heatmap", "x": {"kind": "hour", "tz": NEW_YORK.key},
            "y": {"kind": "category", "values": [w for k, w in enumerate(WEEKDAYS)
                                                 if any(d == k for d, _ in keys)]},
            "state": "empty" if not keys else "partial" if len(shown) < len(keys) else "ok",
            "state_text": "mean R by weekday and hour of your first entry, ET, as stamped by"
            f" Took it; a cell shows a value from n {MIN_N}", "n": len(rows),
            "series": [{"id": "hour_cells", "label": "Mean R", "mark": "cell", "unit": "r",
                        "precision": 2, "src": "journal", "x": x, "y": y, "v": v, "n": n,
                        "asof": asof, "srcs": None, "flag": _flag(flag), "note": None}],
            "markers": [], "table": {"caption": "Mean R by weekday and hour"}}


NO_PRACTICE = "No practice positions yet · practice on a replay of a past session"


def _practice(q, frm: date, to: date) -> dict:
    """Closed practice positions, by the New York day their closing fill was journalled:
    n, win rate and mean R as one group, a value from n MIN_N. Never in another chart."""
    rows = [{"r": p["r"], "asof": render._ts(p["closed_ts"]).astimezone(UTC).isoformat(
        timespec="seconds"), "practice": True} for p in practice.positions(q)
        if p["r"] is not None and frm <= render._ts(p["closed_ts"]).astimezone(
            NEW_YORK).date() <= to]
    c = _bars("me.practice", "Practice", "group", rows, lambda r: "practice", NO_PRACTICE)
    if rows:
        g = _group(rows, lambda r: "practice")[0]
        c["headline"] = (f"Practice: mean {_rr(g[3])}, {g[2]}% won, n {g[1]}" if g[3] is not None
                         else f"Practice: n {g[1]}, a value needs n {MIN_N}") + \
            " · replays of past sessions, kept out of your record"
    c["state_text"] = "closed practice positions on replays of past sessions, in R; kept out" \
        f" of every other chart, the scorecard and calibration; a value shows from n {MIN_N}"
    c["table"] = {"caption": "Practice"}
    return c


def me(data_dir: Path, now: datetime, frm: date | None = None, to: date | None = None) -> dict:
    """The me view: your own record from your journal, closed positions in R. Equity and
    drawdown, R-multiples, MAE/MFE, win rate and expectancy by setup, skill and posture at
    entry (by setup with a bootstrap interval and the edge rule), gate overrides against
    outcome, calibration of posture calls and Time Machine forecasts, alerts rated Useful or
    Noise, entry hours, and practice positions on their own (never in the other charts).
    Every group carries its n and no value under n 30. rows: one
    per closed position, newest first, for the linked journal list, as columns (the
    contract's shape: {key: [value per position]}). Private: the owner's R
    curve is served to the app on loopback only."""
    data = Path(data_dir)
    today = now.astimezone(NEW_YORK).date()
    to = to or today
    frm = frm or to - timedelta(days=ME_DAYS)
    q, close = _query(data / "state" / "journal.db")
    try:
        rows = _positions(q, frm, to)
        calls = q("SELECT ts FROM calls WHERE kind = 'posture' ORDER BY ts DESC LIMIT 1")
        status, lag = render._feeds(data, now)
        live = to >= today
        last = render._ts(calls[0]["ts"]).astimezone(NEW_YORK).date() if calls else None
        stale_at = render._ts(_utc(add_trading_days(last, 1) + timedelta(days=1))) if last \
            else None
        stale = bool(live and last and now >= stale_at)
        p_said = f"Stale · last posture call {_day(last)}" if stale else None
        tm = _forecasts(data, q, frm, to, now)
        calibration = _calibration(q, frm, to, p_said, tm)
        alerts, alerts_asof = _ratings(data, q, frm, to)
        prac = _practice(q, frm, to)
        rated = q("SELECT max(ts) FROM alert_ratings")
        ex = q("SELECT source, max(ts) AS ts FROM excursions WHERE n > 0 GROUP BY source"
               " ORDER BY source")
    finally:
        close()
    scored = [r for r in rows if r["r"] is not None]
    newest = scored[-1]["asof"] if scored else None
    blind = [n for n in (*EQUITY, *render.CRYPTO) if live and status.get(n, {}).get("blind")]
    x_state, x_since, x_note, x_said = "ok" if ex else "no data", None, None, None
    if blind:
        x_state, names = "blind", ", ".join(render.LABEL[n] for n in blind)
        ticks = [status[n]["last_tick"] for n in blind if status[n]["last_tick"]]
        x_since = _iso(min(ticks)) if ticks else None
        x_note, x_said = f"price feed blind: {names}", f"Blind · {names}"
    sources = {
        "journal": source("your journal", "fills you typed, plans and overrides", newest, now,
                          state="ok" if scored else "no data",
                          note="private: your record stays in the app" if scored
                          else NO_CLOSED),
        "excursions": source("your tape", "; ".join(r["source"] for r in ex) or
                             "highs and lows while each position was open",
                             _iso(max(r["ts"] for r in ex)) if ex else None, now,
                             state=x_state, since=x_since,
                             note=x_note or "MAE and MFE, computed once when a position closed"),
        "posture": source("your journal", "posture calls and SPY +5 closes",
                          _iso(calls[0]["ts"]) if calls else None, now, limit="1 trading day",
                          stale_at=stale_at, state="stale" if stale else "ok" if calls
                          else "no data", since=stale_at.isoformat() if stale else None,
                          note=f"no call after {_day(last)}" if stale else None),
        "ratings": source("your ratings", "Useful or Noise on P1 and P2 alerts",
                          _iso(rated[0][0]) if rated and rated[0][0] else None, now,
                          state="ok" if rated and rated[0][0] else "no data"),
        "alerts": source("your alerts", "P1 and P2 alerts from the watchers", alerts_asof, now,
                         state="ok" if alerts_asof else "no data"),
        "timemachine": source("your tape", "Time Machine forecasts against your 5-minute bars",
                              max((u for _, _, u in tm[0]), default=None), now,
                              state="ok" if tm[0] else "no data",
                              note=None if tm[0] else "no Time Machine forecast scored yet"),
    }
    overrides = _bars("me.overrides", "Gate overrides against outcome", "group", scored,
                      lambda r: "with a gate override" if r["gate_override"] else "without",
                      NO_CLOSED)
    if scored:  # both sides, each its mean R or only its n
        overrides["headline"] = " · ".join(
            f"{g[0].capitalize()}: " + (f"mean {_rr(g[3])}, n {g[1]}" if g[3] is not None
                                        else f"n {g[1]}, {UNDER}")
            for g in sorted(_group(scored, lambda r: "with a gate override" if r["gate_override"]
                                   else "without")))
    charts = [
        _equity(scored, frm, to),
        _histogram(scored, newest),
        _excursions(scored, len(scored), x_said, x_state),
        _bars("me.setups", "By setup", "setup", scored, lambda r: r["setup"], NO_CLOSED,
              scorecard=True),
        _bars("me.regimes", "By posture at entry", "regime", scored, lambda r: r["regime"],
              NO_CLOSED),
        _bars("me.skills", "By skill", "skill", scored, lambda r: r["skill"],
              "No plan names a skill yet · add skill: to a plan in plans.yaml" if scored
              else NO_CLOSED),
        overrides, calibration, alerts, _hours(scored), prac]
    model = envelope("me", now, frm, to, render._banner(status, lag), sources, charts)
    keys = ("id", "plan_id", "symbol", "side", "setup", "skill", "regime", "opened", "closed",
            "r", "mae_r", "mfe_r", "gate_override", "entered", "note", "state", "src",
            "mae_src", "asof")
    model["rows"] = _guard({k: [r[k] for r in reversed(rows)] for k in keys})
    return model


def health(data_dir: Path, now: datetime, frm: date | None = None, to: date | None = None) -> dict:
    """The Health screen (health_view.py: feeds, moomoo quota, data quality)."""
    from powerhouse import health_view  # it imports this module

    return health_view.health(data_dir, now)


VIEWS = {"posture": posture, "market": market, "me": me, "health": health}
