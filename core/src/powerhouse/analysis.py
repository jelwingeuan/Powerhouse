"""Analysis views for GET /analysis/{view}: precomputed charts, every point with its source.

One envelope per view (schema powerhouse.analysis/1, the contract drafted in
docs/design/ui-v2/analysis-contract.example.json). A point's source is its series' src (or
srcs[i]) in sources{}, its age as_of minus asof[i]; flag[i] indexes "flags". Only posture
is built: up to 90 New York trading days of posture calls from the journal, the session's
last call each day, as the exposure ceiling (a step series) and the verdict (a state series),
with each flip of the verdict as a marker. A call with too few inputs has no ceiling and
reads "no data". Only the live tail is flagged: stale when the last call is past its limit,
blind while a posture input's feed is blind; the points before it keep theirs. Every string
passes render's guard (a banned word is withheld), with raw skill IDs as display labels.
"""

import os
import re
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from powerhouse import render
from powerhouse.clock import NEW_YORK, add_trading_days
from powerhouse.posture import INPUTS, NOT_ENOUGH
from powerhouse.router import age
from powerhouse.skills import VENDOR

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


VIEWS = {"posture": posture}
