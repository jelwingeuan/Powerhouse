"""The Health screen's render model, served by GET /health.

It reads the watchdog's state/feeds.json (each feed's state, age and ring, as /today shows
them, with a note: what to do about a blind one, and the optional feeds that are off), the moomoo collector's state/moomoo_quota.json (OpenD up, logged out or down,
subscription and history quota used and left, who holds the push quota and who missed it;
stale once older than QUOTA_STALE), state/quality.json (quality.py: the last DAYS New York
days) and state/shown.json (shown.py: the last minute of Today saved). As in the analysis
views, a block's numbers name their source in "src", and sources{} gives that source's as_of,
age, state and ring. readiness stays [] until Time Machine readiness exists.
"""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from powerhouse import analysis, render
from powerhouse.clock import NEW_YORK
from powerhouse.collectors.moomoo_quota import SAY
from powerhouse.feeds import load_feeds
from powerhouse.quality import EVERY_S, LISTS
from powerhouse.router import age
from powerhouse.shown import SAVED

SCHEMA = "powerhouse.health/1"
QUOTA_STALE = timedelta(minutes=15)
WATCHDOG_STALE = timedelta(minutes=2)  # the watchdog rewrites feeds.json every few seconds
QUALITY_STALE = timedelta(seconds=2 * EVERY_S)
SHOWN_STALE = timedelta(minutes=5)  # one is saved every minute
DAYS = 7


def _read(path: Path):
    try:
        doc = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _feeds(data: Path, now: datetime) -> tuple[list, dict]:
    status, lag = render._feeds(data, now)
    rows = []
    for name, f in status.items():
        a = f["age_s"] + (lag or 0.0)
        ring = 1.0 if f["blind"] else 0.0 if f["idle"] or not f["limit_s"] else min(
            1.0, a / f["limit_s"])
        rows.append({"feed": render.LABEL.get(name, name),
                     "state": render.feed_state(f), "note": f.get("fix"),
                     "age": render._last_tick(f, lag), "ring": round(ring, 3), "src": "watchdog"})
    for name in (_read(data / "state" / "feeds.json") or {}).get("off") or []:
        rows.append({"feed": render.LABEL.get(name, name), "state": "off",
                     "note": "optional, not set up", "age": "", "ring": 0.0, "src": "watchdog"})
    as_of = (now - timedelta(seconds=lag)).isoformat() if lag is not None else None
    return rows, analysis.source("Watchdog", "watchdog", as_of, now,
                                 limit=age(WATCHDOG_STALE.total_seconds()),
                                 stale_at=render._ts(as_of) + WATCHDOG_STALE if as_of else None,
                                 state="ok" if as_of else "no data",
                                 note=None if as_of else "no feed check yet")


def _count(block, unit: str) -> str:
    return f"{block['used']} {unit} used, {block['left']} left"


def _quota(data: Path, now: datetime) -> tuple[dict, dict]:
    doc = _read(data / "state" / "moomoo_quota.json")
    lic = analysis._lic(load_feeds(), "moomoo")
    try:
        ts = render._ts(doc["ts"])
    except (TypeError, KeyError, ValueError):
        src = analysis.source("moomoo quota", "moomoo", None, now, limit=age(
            QUOTA_STALE.total_seconds()), state="no data", licence=lic,
            note="no quota read from OpenD yet")
        return {"src": "quota", "state": "no data", "opend": None, "subscription": None,
                "history": None, "allocation": [], "missed": [],
                "line": "No quota read from OpenD yet"}, src
    state = "stale" if now - ts > QUOTA_STALE else "ok"
    src = analysis.source("moomoo quota", "moomoo", doc["ts"], now,
                          limit=age(QUOTA_STALE.total_seconds()), stale_at=ts + QUOTA_STALE,
                          state=state, licence=lic)
    sub, hist = doc.get("subscription"), doc.get("history")
    allocation, missed = doc.get("allocation") or [], doc.get("missed") or []
    said = [SAY.get(doc.get("opend"), f"OpenD {doc.get('opend')}")]
    if sub:
        said.append("push " + _count(sub, "slots"))
    if hist:
        said.append("history " + _count(hist, "symbols"))
    said.append(f"{len(allocation)} symbol{'s' * (len(allocation) != 1)} live")
    if missed:
        said.append(f"{len(missed)} missed")
    line = " · ".join(said)
    return {"src": "quota", "state": state, "opend": doc.get("opend"),
            "subscription": sub and {"used": sub["used"], "left": sub["left"]},
            "history": hist and {"used": hist["used"], "left": hist["left"],
                                 "symbols": hist.get("symbols") or []},
            "allocation": allocation, "missed": missed,
            "line": f"Stale · {line} · read {src['age']} ago" if state == "stale" else line}, src


def _quality(data: Path, now: datetime) -> tuple[dict, dict]:
    doc = _read(data / "state" / "quality.json") or {}
    first = now.astimezone(NEW_YORK).date() - timedelta(days=DAYS - 1)
    days = []
    for day, sources in sorted((doc.get("days") or {}).items(), reverse=True):
        d = date.fromisoformat(day)
        if d < first:
            continue
        days.append({"day": day, "label": analysis._day(d), "sources": [
            {"source": name, "label": render.LABEL.get(name, name),
             **{k: v.get(k) or [] for k in LISTS}} for name, v in sorted(sources.items())]})
    src = analysis.source("Data quality report", "quality", doc.get("ts"), now,
                          limit=age(QUALITY_STALE.total_seconds()),
                          stale_at=render._ts(doc["ts"]) + QUALITY_STALE if doc.get("ts") else None,
                          state="ok" if doc.get("ts") else "no data",
                          note=None if doc.get("ts") else "no report yet")
    return {"src": "quality", "days": days}, src


def _shown(data: Path, now: datetime) -> tuple[dict, dict]:
    ts = (_read(data / SAVED) or {}).get("ts")
    stale_at = render._ts(ts) + SHOWN_STALE if ts else None
    state = "no data" if not ts else "stale" if now > stale_at else "ok"
    return {"src": "shown", "state": state}, analysis.source(
        "Today, saved once a minute", "shown", ts, now, limit=age(SHOWN_STALE.total_seconds()),
        stale_at=stale_at, state=state, note=None if ts else "nothing saved yet")


def health(data_dir: Path, now: datetime) -> dict:
    """The model GET /health serves."""
    data = Path(data_dir)
    feeds, watchdog = _feeds(data, now)
    quota, quota_src = _quota(data, now)
    quality, quality_src = _quality(data, now)
    shown, shown_src = _shown(data, now)
    return analysis._guard({
        "schema": SCHEMA,
        "as_of": now.astimezone(UTC).isoformat(timespec="seconds"),
        "tz": NEW_YORK.key,
        "sources": {"watchdog": watchdog, "quota": quota_src, "quality": quality_src,
                    "shown": shown_src},
        "feeds": feeds, "quota": quota, "quality": quality, "shown": shown,
        "readiness": [],  # Time Machine readiness: not built yet
        "disclaimer": render.NOT_ADVICE,
    })
