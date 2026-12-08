"""Analysis views for GET /analysis/{view}: precomputed charts, every point with its source.

One envelope per view (schema powerhouse.analysis/1, the contract drafted in
docs/design/ui-v2/analysis-contract.example.json). A point's source is its series' src (or
srcs[i]) in sources{}, its age as_of minus asof[i]; flag[i] indexes "flags". Built:
plan/{plan_id} (see plan()), market (see market()), and posture: up to 90 New York trading
days of posture calls from the journal, the session's last call each day, as the exposure
ceiling (a step series) and the verdict (a state series), with each flip of the verdict as a
marker. A call with too few inputs has no ceiling and
reads "no data". Only the live tail is flagged: stale when the last call is past its limit,
blind while a posture input's feed is blind; the points before it keep theirs. Every string
passes render's guard (a banned word is withheld), with raw skill IDs as display labels.
"""

import functools
import hashlib
import json
import math
import os
import re
import statistics
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from powerhouse import bars, collectors, entries, render
from powerhouse.clock import NEW_YORK, add_trading_days
from powerhouse.collectors import monty
from powerhouse.feeds import load_feeds
from powerhouse.outcomes import NO_PRICE
from powerhouse.posture import INPUTS, NOT_ENOUGH
from powerhouse.router import age
from powerhouse.skills import VENDOR
from powerhouse.watchers import ITEM, wilder_atr

SCHEMA = "powerhouse.analysis/1"
FLAGS = ["ok", "stale", "blind", "no data", "expired"]
STALE, BLIND, NO_DATA = 1, 2, 3
SESSIONS = 90
FILES = ("state/journal.db", "state/journal.db-wal", "state/feeds.json")  # what views read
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
    for r in render._rows(journal, "SELECT id, ts, verdict, reasoning FROM calls"
                          " WHERE kind = 'posture' AND ts >= ? AND ts < ? ORDER BY id",
                          (_utc(frm), _utc(to + timedelta(days=1)))):
        days[render._ts(r["ts"]).astimezone(NEW_YORK).date()] = r  # a session's last call
    was = render._rows(journal, "SELECT verdict, reasoning FROM calls WHERE kind = 'posture'"
                       " AND ts < ? AND verdict IN (?, ?) ORDER BY id DESC LIMIT 1",
                       (_utc(frm), *render.VERDICT))
    prev = (was[0]["verdict"], render._int(r"ceiling (\d+)%", was[0]["reasoning"])) if was \
        else None
    t, v, words, asof, flag, flips = [], [], [], [], [], []
    for day in sorted(days):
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
    live = bool(t) and to >= today
    blind = [n for n in INPUT_FEEDS if live and n in status and status[n]["blind"]]
    state, since, note, said = ("ok" if t else "no data"), None, None, None
    last = date.fromisoformat(t[-1]) if t else None
    # Stale from the start of the day after the session that follows the last call.
    stale_at = render._ts(_utc(add_trading_days(last, 1) + timedelta(days=1))) if last else None
    if blind:
        state, flag[-1] = "blind", BLIND
        ticks = [render._ts(status[n]["last_tick"]) for n in blind if status[n]["last_tick"]]
        since = min(ticks).astimezone(UTC).isoformat(timespec="seconds") if ticks else None
        feeds = ", ".join(render.LABEL.get(n, n) for n in blind)
        note, said = f"posture input blind: {feeds}", f"Blind · {feeds}"
    elif live and now >= stale_at:
        state, flag[-1], since = "stale", STALE, stale_at.isoformat()
        day = f"{last:%a} {last.day} {last:%b}"
        note, said = f"no call after {day}", f"Stale · last call {day}"

    n, scored = len(t), sum(x is not None for x in v)
    rule = "ceiling by your posture rule"
    if not n:
        head, chart_state, text = "Posture: not enough data · no calls yet", "empty", "no posture calls in this range"
    elif not scored:
        head = f"{NOT_ENOUGH} on {n} of {_n(n, 'session')}"
        chart_state, text = "empty", f"latest call: {_why(days[max(days)]['reasoning'])}"
    else:
        lead = f"{render.VERDICT[words[-1]][:-1]}, up to {v[-1]}%" if v[-1] is not None \
            else NOT_ENOUGH
        if said:  # stale or blind: the state leads, so a frozen number never reads as current
            lead = f"{said}: {words[-1]}" + (f", up to {v[-1]}%" if v[-1] is not None else "")
        head = f"{lead} · {_n(len(flips), 'flip') if flips else 'no flips'} in {_n(n, 'session')}"
        chart_state, text = ("ok", rule) if scored == n else (
            "partial", f"{rule} · not enough data on {n - scored} of {_n(n, 'session')}")

    def series(sid: str, label: str, mark: str, values: list, **unit) -> dict:
        return {"id": sid, "label": label, "mark": mark, **unit, "src": "journal", "t": t,
                "v": values, "asof": asof, "srcs": None, "flag": flag if any(flag) else None}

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
    sources = {"journal": source("your journal", "posture calls", asof[-1] if asof else None,
                                 now, limit="1 trading day", stale_at=stale_at, state=state,
                                 since=since, note=note)}
    return envelope("posture", now, frm, to, render._banner(status, lag), sources, [chart])


PLAN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
TAPE = ("edgar", "halts", "finnhub", "coinbase", "kraken")  # sources a ref may name
# Tape feeds in words, for sources and records alike (a raw feed name may trip the guard).
FEED = {"getcurrent": "current filings", "tradehalts": "halts list",
        "earnings": "earnings calendar", "trade": "regular-session prints", "ticker": "ticks"}
REF = re.compile(rf"J-[0-9]{{1,18}}|(?:override|event|fill|eod|excursion):[0-9]{{1,18}}|plan:{PLAN_ID.pattern}@[0-9]{{1,9}}"
                 rf"|tape:(?:{'|'.join(TAPE)}):[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}:[0-9a-f]{{{bars.SHA}}}")
DAYS = 365  # a plan chart's widest window, in calendar days
HALT = {"LUDP": "volatility pause", "LUDS": "volatility pause", "T1": "news pending",
        "T2": "news released", "H10": "SEC suspension"}
HOUR = {"bmo": ", before the open", "amc": ", after the close"}
NO_HISTORY = "no history yet"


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
    """Each plan version, rule check and override of the plan, from your journal."""
    pid, symbol = versions[-1]["id"], versions[-1]["symbol"]
    out = []
    for v in versions:
        label = "plan written" if v["version"] == 1 else (
            "plan removed from plans.yaml" if v["stage"] == "invalidated"
            else f"plan edited, version {v['version']}")
        out.append(("journal", v["written_ts"], label, f"plan:{pid}@{v['version']}"))
    for r in render._rows(journal, "SELECT id, ts, verdict, reasoning FROM calls"
                          " WHERE kind = 'rule_check' AND subject = ? ORDER BY id", (symbol,)):
        try:
            if json.loads(r["reasoning"]).get("plan") != pid:
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        out.append(("journal", r["ts"], f"rule check, {r['verdict']}", f"J-{r['id']}"))
    for r in render._rows(journal, "SELECT id, ts, gate FROM overrides WHERE plan_id = ?"
                          " ORDER BY id", (pid,)):
        out.append(("override", r["ts"], f"override, {r['gate']} gate", f"override:{r['id']}"))
    return [{"t": _iso(ts), "kind": kind, "label": label, "src": "journal", "asof": _iso(ts),
             "ref": ref, "symbols": [symbol]} for kind, ts, label, ref in out
            if frm.isoformat() <= _iso(ts)[:10] <= x_to.isoformat()]


def plan(data_dir: Path, now: datetime, frm: date | None = None, to: date | None = None, *,
         plan_id: str) -> dict:
    """One plan's chart: daily close and range from your tape, your levels and markers, no
    indicators. The live last price is not here: the app joins /today's closest[plan_id].
    Raises LookupError for a plan the journal doesn't have."""
    data = Path(data_dir)
    journal = data / "state" / "journal.db"
    versions = [dict(r) for r in render._rows(
        journal, "SELECT * FROM plans WHERE id = ? ORDER BY version", (plan_id,))]
    if not versions:
        raise LookupError(plan_id)
    p, feeds = versions[-1], load_feeds()
    symbol = p["symbol"]
    pairs = {s.replace("/", "-") for n in render.CRYPTO for s in feeds[n].get("symbols") or []}
    crypto = symbol in pairs
    today = now.astimezone(UTC).date() if crypto else now.astimezone(NEW_YORK).date()
    to = to or today
    first = to - timedelta(days=DAYS)
    frm = max(frm or first, first)
    expires = date.fromisoformat(p["expiry_day"]) if p["expiry_day"] else None
    x_to = max(to, expires) if expires else to

    rows = bars.daily(data, symbol, crypto, frm, to, now)
    status, lag = render._feeds(data, now)
    watched = render.CRYPTO if crypto else ("finnhub",)
    live = bool(rows) and to >= today
    last = date.fromisoformat(rows[-1]["day"]) if rows else None
    if not last:
        stale_at = None
    elif crypto:  # a day's limit: stale once the UTC day after the last bar is over
        stale_at = datetime.combine(last + timedelta(days=2), time(), UTC)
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
    for name in dict.fromkeys([r["src"] for r in rows] or [watched[0]]):
        mine = [r for r in rows if r["src"] == name]
        tail = bool(rows) and rows[-1]["src"] == name
        lic = feeds[name]["licence"]
        empty = None if rows else NO_HISTORY if crypto or name in status else NO_PRICE
        sources[name] = source(
            render.LABEL[name], tape, mine[-1]["asof"] if mine else None, now,
            limit="1 day" if crypto else "1 trading day", stale_at=stale_at if tail else None,
            state=(state if tail else "ok") if rows else "no data",
            since=since if tail else None, licence=_lic(feeds, name),
            note=(note if tail else None) or empty or (
                f"purged if the {render.LABEL[name]} key is cancelled"
                if lic["purge_on_cancel"] else None))

    at, ref = _iso(p["written_ts"]), f"plan:{plan_id}@{p['version']}"
    written = date.fromisoformat(_iso(p["written_ts"])[:10]) if crypto else \
        render._ts(p["written_ts"]).astimezone(NEW_YORK).date()
    long = p["side"] == "LONG"
    breached = any(r["l"] <= p["stop"] if long else r["h"] >= p["stop"] for r in rows
                   if date.fromisoformat(r["day"]) > written)  # whole days after it was written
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
              "precision": precision, "src": srcs[-1] if rows else watched[0],
              "t": [r["day"] for r in rows], **{k: [r[k] for r in rows] for k in "ohlc"},
              "asof": [r["asof"] for r in rows], "srcs": srcs if len(set(srcs)) > 1 else None,
              "refs": [r["ref"] for r in rows], "flag": flag if any(flag) else None}
    if rows:
        head = f"{symbol}: {_n(len(rows), 'day')} on your tape since " \
            f"{_day(date.fromisoformat(rows[0]['day']))}"
        if breached:
            head += " · your stop was crossed"
        if said:
            head = f"{said} · {head}"
        chart_state, text = "ok", "daily close and range from your tape, no indicators"
    else:
        chart_state = "empty"
        text = NO_HISTORY if crypto or "finnhub" in status else NO_PRICE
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
        "levels": levels, "rail": rail}))
    return model


def find(view: str):
    """The function serving a view name, or None."""
    if view.startswith("plan/"):
        pid = view.removeprefix("plan/")
        return functools.partial(plan, plan_id=pid) if PLAN_ID.fullmatch(pid) else None
    return VIEWS.get(view)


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
FTD_OFF = "not built: needs your OK to compute in the core"
MACRO_OFF = "macro calendar not connected yet"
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


def _fmp(data: Path, symbol: str, now: datetime):
    """(bars [(day, close, volume)] closed by now, fetched_ts) from FMP's cache, or None."""
    try:
        doc = json.loads((data / "cache" / "fmp" / f"{symbol}.json").read_bytes())
        fetched = render._ts(doc["fetched_ts"])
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
    return sorted(out), doc["fetched_ts"]


def _distribution(data, now, frm, to, status, feeds, live) -> tuple:
    """Distribution days in 25 sessions for SPY and QQQ from FMP's end-of-day bars."""
    series, got = [], {}
    for sym in INDEXES:
        found = _fmp(data, sym, now)
        if found and found[0]:
            got[sym] = found
    last = max((b[-1][0] for b, _ in got.values()), default=None)
    stale_at = render._ts(_utc(add_trading_days(last, 1) + timedelta(days=1))) if last else None
    state, since, note = ("ok" if got else "no data"), None, None
    if live and got and status.get("fmp", {}).get("blind"):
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
            why = f"no {sym} end-of-day bars from FMP"
        elif not pts:
            why = f"too little history: {len(bars_)} of {DIST_SESSIONS + 1} sessions"
        series.append(_lane(f"dist_days_{sym.lower()}",
                            f"Distribution days, {sym} ({DIST_SESSIONS} sessions)", "step",
                            "fmp_eod", pts, state, why, unit="count", precision=0))
    if got:
        fetched = max(f for _, f in got.values())
        expires = (render._ts(fetched).date() + timedelta(days=30)).isoformat()
        src = source("FMP", "end-of-day bars, SPY and QQQ", last.isoformat(), now,
                     received=fetched, limit="1 trading day", stale_at=stale_at, state=state,
                     since=since, licence=_lic(feeds, "fmp"), expires=expires,
                     note=note or "derived values expire after 30 days")
    else:
        src = source("FMP", "end-of-day bars, SPY and QQQ", None, now, limit="1 trading day",
                     state="no data", licence=_lic(feeds, "fmp"),
                     note="no SPY or QQQ end-of-day bars" + (
                         "" if "fmp" in status else ": FMP is off, no key"))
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
    why = None if words else (f"gap in your tape: needs {MEAN_DAYS} consecutive days" if gapped
                              else f"too little history: {len(rows)} of {MEAN_DAYS} days")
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
        for sym, rows in bars.daily_many(data, mine, crypto, start, to, now).items():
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
    src = source(label, "your tape, last print per session (crypto: per UTC day)", newest,
                 now, limit="1 trading day", stale_at=stale_at,
                 state="stale" if stale else "ok" if every else "no data",
                 since=stale_at.isoformat() if stale else None, licence=_strict(feeds, srcs),
                 note=f"no close after {_day(last)}" if stale else
                 f"a pair needs {MIN_N} shared sessions; nothing is estimated")
    valued = [(abs(r), x, y, r, k) for x, y, r, k in zip(a, b, v, n) if r is not None]
    if len(names) < 2:
        head = "Correlation: fewer than 2 names · write a plan or add to your watchlist"
        state = "empty"
        text = "plan symbols and watchlist names, daily closes from your tape"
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


def _events(data, now, today, plans, watch, status, feeds) -> tuple:
    """The next 14 days of Finnhub earnings dates on your tape, and whose names they touch."""
    seen, window = {}, None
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
                else:
                    seen[p["symbol"], p["year"], p["quarter"]] = (day, rec)
            except (KeyError, TypeError, ValueError):
                continue
    last = today + timedelta(days=EVENT_DAYS)
    markers = []
    for day, rec in seen.values():
        p = rec["payload"]
        try:
            when = date.fromisoformat(p["date"])
        except (KeyError, TypeError, ValueError):
            continue
        if not today <= when <= last:
            continue
        sym = p["symbol"]
        markers.append({"t": when.isoformat(), "kind": "earnings",
                        "label": f"{sym} earnings" + HOUR.get(p.get("hour"), ""),
                        "src": "finnhub_cal", "asof": _iso(rec["received_ts"]),
                        "ref": bars.ref("finnhub", day, rec["sha256"]), "symbols": [sym],
                        "touches": {"holdings": [], "plans": [i for i, s in plans if s == sym],
                                    "watchlist": [sym] if sym in watch else []}})
    markers.sort(key=lambda m: (m["t"], m["symbols"][0]))
    if window:
        received = window["received_ts"]
        stale_at = render._ts(received) + timedelta(days=2)
        stale = now >= stale_at
        src = source("Finnhub", "earnings calendar, 30 days ahead", _iso(received), now,
                     limit="2 days", stale_at=stale_at, state="stale" if stale else "ok",
                     since=stale_at.isoformat() if stale else None,
                     licence=_lic(feeds, "finnhub"),
                     note="purged if the Finnhub key is cancelled")
        touch = sum(bool(m["touches"]["plans"]) for m in markers)
        head = (f"{_n(len(markers), 'earnings date')} in the next 2 weeks, "
                + (f"{touch} touching your plans" if touch else "none touching your plans")
                if markers else "No earnings dates for your names in the next 2 weeks")
        if stale:
            head = f"Stale · calendar from {_day(render._ts(received).date())} · {head}"
        state, text = "partial", MACRO_OFF
    else:
        why = "no earnings calendar on your tape yet" if "finnhub" in status else \
            "Finnhub is off: no key"
        src = source("Finnhub", "earnings calendar, 30 days ahead", None, now, limit="2 days",
                     state="no data", licence=_lic(feeds, "finnhub"), note=why)
        head, state, text = f"Next 2 weeks: {why}", "empty", f"{why} · {MACRO_OFF}"
    chart = {"id": "market.events", "title": "Next 2 weeks", "headline": f"{head} · {MACRO_OFF}",
             "kind": "timeline", "x": {"kind": "day", "from": today.isoformat(),
                                       "to": last.isoformat()},
             "state": state, "state_text": text, "n": len(markers), "series": [],
             "markers": markers, "table": {"caption": "Events by day"}}
    return chart, src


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
    sources["ftd"] = source("follow-through state", "not built", None, now, state="no data",
                            note=FTD_OFF)
    lanes = [_lane("breadth_8ma", "Breadth index, 8-day", "line", "breadth_csv", breadth,
                   states["breadth"], None if breadth else NO_CSV, unit="ratio", precision=2),
             _lane("uptrend_all", "Uptrend ratio, all stocks", "line", "uptrend_csv", uptrend,
                   states["uptrend"], None if uptrend else NO_CSV, unit="pct", precision=1),
             *dist,
             _lane("ftd", "Follow-through state", "state", "ftd", [], note=FTD_OFF),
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
    missing = [f"{s['label']}: {s['note']}" for s in lanes if s["note"] and not s["t"]]
    if not parts:
        head = "Not enough market data yet · " + (
            "breadth CSVs not fetched" if not csv_rows["breadth"] else "no values in range")
        if crypto_why:
            head += f" · crypto regime: {crypto_why}"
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
    events, sources["finnhub_cal"] = _events(data, now, today, plans, watch, status, feeds)
    sectors = _sectors(csv_rows["uptrend"], frm, to, states["uptrend"], lead("uptrend"))
    return envelope("market", now, frm, to, render._banner(status, lag), sources,
                    [board, sectors, corr, events])


VIEWS = {"posture": posture, "market": market}
