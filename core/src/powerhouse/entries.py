"""Entries and exits: what the owner did in their own broker, typed in after the fact.

Powerhouse places nothing and holds no broker credentials. The owner copies plan text,
acts in their broker, then tells the journal what they got: Took It (a fill they state),
Skip, a correction, and the end-of-day sheet. Every row is append-only (journal.py); a
correction is a new fills row whose correction_of names the first row, and the newest row
of each such chain is the one that counts.

Positions are derived, never stored: a plan's fills in the order of the times the owner
states, entries adding and exits taking away, a position closing when nothing is left
open. 1R is the distance from the average entry to the stop of the plan version in force at
the first entry, so R = P&L (fees taken off) / (that distance x quantity entered). MAE and
MFE are computed once, when a position closes, from the tape's prices between its first
entry and its last exit, and journalled with their source.

The end-of-day sheet is due 15 minutes after the close (16:15 ET, 13:15 ET on a half day):
"Did you enter it?" for each plan copied since the last sheet and not yet answered, then
the three questions. Only answers given in the app (source=app) answer it; Telegram answers
are journalled with source=telegram, never clear it and stay out of Phase 2 labels.
"""

import json
import math
from datetime import UTC, date, datetime, timedelta

from powerhouse import bars
from powerhouse.clock import NEW_YORK, add_trading_days, end_of_day
from powerhouse.feeds import load_feeds
from powerhouse.router import age

SOURCES = ("app", "telegram")
ENTERED = {"as_planned": "As planned", "changed": "Changed", "no": "No"}
QUESTIONS = {"what": "What did you do?", "why": "Why?", "feel": "How did you feel?"}
MOODS = {"calm": "Calm", "focused": "Focused", "rushed": "Rushed", "fomo": "FOMO",
         "frustrated": "Frustrated", "tilted": "Tilted"}
TEXT_MAX = 2000  # characters in a typed answer or reason
LOOKBACK = 5  # trading days a copied plan waits on the sheet for "Did you enter it?"
EPS = 1e-9


class Invalid(ValueError):
    """A write the journal refuses; its text says why, for the app to show."""


def _ts(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _utc(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def crypto(symbol: str) -> bool:
    feeds = load_feeds()
    return symbol in {s.replace("/", "-") for n in ("coinbase", "kraken")
                      for s in feeds[n].get("symbols") or []}


# --- validation -------------------------------------------------------------------------

def _keys(body, allowed: set, required: set = frozenset()) -> dict:
    if not isinstance(body, dict):
        raise Invalid("The body is a JSON object.")
    extra = sorted(set(body) - allowed)
    if extra:
        raise Invalid(f"Unknown field: {extra[0][:40]}.")
    missing = sorted(required - set(body))
    if missing:
        raise Invalid(f"{missing[0]} is required.")
    return body


def _number(body: dict, key: str, zero: bool = False) -> float | None:
    v = body.get(key)
    if v is None and zero:
        return None
    try:
        ok = not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)
    except OverflowError:  # a JSON integer too big for a float
        ok = False
    if not ok or (v < 0 if zero else v <= 0):
        raise Invalid(f"{key} must be a number {'of 0 or more' if zero else 'above 0'}.")
    return float(v)


def _when(body: dict, now: datetime) -> str:
    v = body.get("ts")
    try:
        when = _ts(v)
    except (TypeError, ValueError):
        raise Invalid("ts is a date and time with its offset, ISO 8601.") from None
    if when.tzinfo is None:
        raise Invalid("ts needs its offset, e.g. -05:00.")
    if when > now:
        raise Invalid("ts is in the future.")
    if when.year < 1990:
        raise Invalid("ts is before 1990.")
    return _utc(when)


def _text(body: dict, key: str) -> str | None:
    v = body.get(key)
    if v is None:
        return None
    if not isinstance(v, str) or not v.strip() or len(v) > TEXT_MAX:
        raise Invalid(f"{key} is text of 1 to {TEXT_MAX} characters.")
    return v.strip()


def plan_or_404(j, plan_id: str) -> dict:
    p = j.plan(plan_id)
    if p is None:
        raise LookupError(plan_id)
    return p


# --- plan events ------------------------------------------------------------------------

def copy(j, plan_id: str, body, source: str = "app") -> dict:
    """Stamps a copy of the plan text: not an entry, a question for the end-of-day sheet."""
    p = plan_or_404(j, plan_id)
    _keys(body, set())
    if p["stage"] == "invalidated":
        raise Invalid("This plan was removed from plans.yaml.")
    now = _utc(j.now())
    with j.db:
        cur = j.db.execute("INSERT INTO plan_events(ts, plan_id, version, kind, source)"
                           " VALUES (?, ?, ?, 'copy', ?)", (now, plan_id, p["version"], source))
    return {"event": cur.lastrowid, "plan_id": plan_id, "version": p["version"], "copied": now}


def skip(j, plan_id: str, body, source: str = "app") -> dict:
    p = plan_or_404(j, plan_id)
    _keys(body, {"reason"})
    reason = _text(body, "reason")
    now = _utc(j.now())
    with j.db:
        cur = j.db.execute("INSERT INTO plan_events(ts, plan_id, version, kind, reason, source)"
                           " VALUES (?, ?, ?, 'skip', ?, ?)",
                           (now, plan_id, p["version"], reason, source))
    return {"event": cur.lastrowid, "plan_id": plan_id, "version": p["version"], "skipped": now}


# --- fills and positions ----------------------------------------------------------------

def fills(q, plan_id: str) -> list[dict]:
    """The plan's fills as they count: the newest row of each correction chain, ordered by
    the time the owner stated. q(sql, args) -> rows."""
    rows = [dict(r) for r in q("SELECT * FROM fills WHERE plan_id = ? ORDER BY id", (plan_id,))]
    last: dict[int, dict] = {}
    for r in rows:
        r["root"] = r["correction_of"] or r["id"]
        last[r["root"]] = r
    return sorted(last.values(), key=lambda r: (r["filled_ts"], r["root"]))


def _stop(q, plan_id: str, version: int) -> float | None:
    rows = q("SELECT stop FROM plans WHERE id = ? AND version = ?", (plan_id, version))
    return rows[0]["stop"] if rows else None


def positions(q, plan_id: str) -> list[dict]:
    """The plan's positions, oldest first. Raises Invalid if an exit is more than is open."""
    out, cur = [], None
    for f in fills(q, plan_id):
        if f["kind"] == "entry":
            cur = cur or {"entries": [], "exits": []}
            cur["entries"].append(f)
        else:
            held = cur and sum(e["qty"] for e in cur["entries"]) - sum(
                x["qty"] for x in cur["exits"])
            if not cur or f["qty"] > held * (1 + EPS):
                raise Invalid("That exits more than was open at that time.")
            cur["exits"].append(f)
            if f["qty"] >= held * (1 - EPS):
                out.append(cur)
                cur = None
    if cur:
        out.append(cur)
    return [_position(q, plan_id, p) for p in out]


def _position(q, plan_id: str, p: dict) -> dict:
    ins, outs = p["entries"], p["exits"]
    first = ins[0]
    qty_in = sum(f["qty"] for f in ins)
    qty_out = sum(f["qty"] for f in outs)
    avg = sum(f["qty"] * f["price"] for f in ins) / qty_in
    closed = qty_out >= qty_in * (1 - EPS)
    sign = 1 if first["side"] == "LONG" else -1
    stop = _stop(q, plan_id, first["version"])
    one_r = sign * (avg - stop) if stop is not None else None
    r = note = None
    if one_r is None or one_r <= 0:
        note = "your stop is not beyond your entry, so 1R is not defined"
    elif closed:
        fees = sum(f["fees"] or 0.0 for f in ins + outs)
        pnl = sign * (sum(f["qty"] * f["price"] for f in outs) - qty_in * avg) - fees
        r = round(pnl / (one_r * qty_in), 4)
    return {
        "plan_id": plan_id, "side": first["side"], "version": first["version"],
        "state": "closed" if closed else "open", "opened": first["filled_ts"],
        "closed": outs[-1]["filled_ts"] if closed else None,
        "open_qty": 0.0 if closed else round(qty_in - qty_out, 10),
        "qty": qty_in, "avg_entry": round(avg, 10),
        "avg_exit": round(sum(f["qty"] * f["price"] for f in outs) / qty_out, 10)
        if outs else None,
        "stop": stop, "one_r": round(one_r, 10) if one_r and one_r > 0 else None, "r": r,
        "note": note, "fill_ids": [f["id"] for f in ins + outs],
    }


def _version_at(j, plan_id: str, at: str) -> int:
    """The plan version in force at a stated time; the first one for a time before it."""
    row = j.db.execute("SELECT version FROM plans WHERE id = ? AND written_ts <= ?"
                       " AND stage != 'invalidated' ORDER BY version DESC LIMIT 1",
                       (plan_id, at)).fetchone()
    return row[0] if row else j.db.execute(
        "SELECT min(version) FROM plans WHERE id = ?", (plan_id,)).fetchone()[0]


def _q(j):
    return lambda sql, args=(): j.db.execute(sql, args).fetchall()


def took_it(j, plan_id: str, body, source: str = "app") -> dict:
    """One fill the owner states: {kind: entry|exit, side, qty, price, ts, fees?}."""
    p = plan_or_404(j, plan_id)
    _keys(body, {"kind", "side", "qty", "price", "ts", "fees"},
          {"kind", "side", "qty", "price", "ts"})
    if body["kind"] not in ("entry", "exit"):
        raise Invalid("kind is entry or exit.")
    if body["side"] != p["side"]:
        raise Invalid(f"side does not match your plan, which is {p['side']}.")
    qty, price, fees = _number(body, "qty"), _number(body, "price"), _number(body, "fees", True)
    now = j.now()
    at = _when(body, now)
    with j.db:
        cur = j.db.execute(
            "INSERT INTO fills(ts, filled_ts, plan_id, version, side, kind, qty, price, fees,"
            " source) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (_utc(now), at, plan_id, _version_at(j, plan_id, at), p["side"], body["kind"], qty,
             price, fees, source))
        fid = cur.lastrowid
        j.db.execute("INSERT INTO plan_events(ts, plan_id, version, kind, fill_id, source)"
                     " VALUES (?, ?, ?, 'took_it', ?, ?)",
                     (_utc(now), plan_id, p["version"], fid, source))
        held = positions(_q(j), plan_id)  # Invalid rolls the fill back
    _excursions(j, p["symbol"], held, now)
    return {"fill": fid, "positions": held}


def correct(j, fill_id: int, body, source: str = "app") -> dict:
    """A new fills row for one already there: {qty, price, ts, fees?}; kind and side stay."""
    _keys(body, {"qty", "price", "ts", "fees"}, {"qty", "price", "ts"})
    row = j.db.execute("SELECT * FROM fills WHERE id = ?", (fill_id,)).fetchone()
    if row is None:
        raise LookupError(fill_id)
    qty, price, fees = _number(body, "qty"), _number(body, "price"), _number(body, "fees", True)
    now = j.now()
    at = _when(body, now)
    root = row["correction_of"] or row["id"]
    p = plan_or_404(j, row["plan_id"])
    with j.db:
        cur = j.db.execute(
            "INSERT INTO fills(ts, filled_ts, plan_id, version, side, kind, qty, price, fees,"
            " source, correction_of) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (_utc(now), at, row["plan_id"], _version_at(j, row["plan_id"], at), row["side"],
             row["kind"], qty, price, fees, source, root))
        held = positions(_q(j), row["plan_id"])
    _excursions(j, p["symbol"], held, now)
    return {"fill": cur.lastrowid, "correction_of": root, "positions": held}


def _excursions(j, symbol: str, held: list[dict], now: datetime) -> None:
    """MAE and MFE, once, for each closed position whose fills have none yet.
    Runs after the fill commits: the tape scan holds no journal write lock."""
    seen = "SELECT 1 FROM excursions WHERE plan_id = ? AND fill_ids = ?"
    for p in held:
        ids = json.dumps(p["fill_ids"])
        if p["state"] != "closed" or j.db.execute(seen, (p["plan_id"], ids)).fetchone():
            continue
        found = bars.extremes(j.data, symbol, crypto(symbol), _ts(p["opened"]),
                              _ts(p["closed"]), now)
        mae = mfe = mae_r = mfe_r = None
        n, src, note = 0, "your tape", "no price source"
        if found:
            lo, hi, n, name = found
            sign = 1 if p["side"] == "LONG" else -1
            worst, best = (lo, hi) if sign == 1 else (hi, lo)
            mae = min(0.0, sign * (worst - p["avg_entry"]))
            mfe = max(0.0, sign * (best - p["avg_entry"]))
            if p["one_r"]:
                mae_r, mfe_r = round(mae / p["one_r"], 4), round(mfe / p["one_r"], 4)
            src = f"your tape, {name} " + {"finnhub": "regular-session prints",
                                           "moomoo": "snapshots"}.get(name, "ticks")
            note = None if p["one_r"] else p["note"]
        with j.db:
            if j.db.execute(seen, (p["plan_id"], ids)).fetchone():
                continue
            j.db.execute("INSERT INTO excursions(ts, plan_id, fill_ids, mae, mfe, mae_r, mfe_r,"
                         " n, source, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (_utc(now), p["plan_id"], ids, mae, mfe, mae_r, mfe_r, n, src, note))


def excursion(q, p: dict) -> dict | None:
    """The MAE/MFE journalled when position p closed, None while it is open."""
    rows = q("SELECT * FROM excursions WHERE plan_id = ? AND fill_ids = ? ORDER BY id",
             (p["plan_id"], json.dumps(p["fill_ids"])))
    return dict(rows[0]) if rows else None


# --- alert ratings ----------------------------------------------------------------------

RATINGS = ("useful", "noise")


def rate(j, outbox_id: int, body, source: str = "app") -> dict:
    """{rating: useful|noise} on a P1 or P2 alert; a new row each time, the newest counting.
    LookupError for no such alert; Invalid for a P0 (or anything else) and a bad rating."""
    from powerhouse.render import _rows  # render imports this module
    _keys(body, {"rating"}, {"rating"})
    if body["rating"] not in RATINGS:
        raise Invalid("rating is useful or noise.")
    row = _rows(j.data / "state" / "state.db", "SELECT priority FROM outbox WHERE id = ?",
                (outbox_id,))
    if not row:
        raise LookupError(outbox_id)
    if row[0]["priority"] not in ("P1", "P2"):
        raise Invalid("Only a P1 or P2 alert can be rated.")
    now = _utc(j.now())
    with j.db:
        cur = j.db.execute("INSERT INTO alert_ratings(ts, outbox_id, rating, source)"
                           " VALUES (?, ?, ?, ?)", (now, outbox_id, body["rating"], source))
    return {"rating": cur.lastrowid, "alert": f"alert:{outbox_id}", "rated": body["rating"],
            "ts": now}


# --- the end-of-day sheet ---------------------------------------------------------------

def sheet_day(now: datetime) -> date | None:
    """The latest trading day whose sheet is due by now."""
    day = now.astimezone(NEW_YORK).date()
    for back in range(10):
        d = day - timedelta(days=back)
        due = end_of_day(d)
        if due and due <= now:
            return d
    return None


def pending(q, day: date) -> list[dict]:
    """Plans copied up to day's sheet (within LOOKBACK trading days) with no "Did you enter
    it?" answered in the app since; the newest copy of each."""
    due = end_of_day(day)
    since = end_of_day(add_trading_days(day, -LOOKBACK)) or due - timedelta(days=7)
    out = {}
    for r in q("SELECT e.plan_id, e.ts, p.symbol FROM plan_events e JOIN plans p"
               " ON p.id = e.plan_id AND p.version = e.version WHERE e.kind = 'copy'"
               " AND e.ts > ? AND e.ts <= ? AND NOT EXISTS (SELECT 1 FROM eod_answers a"
               " WHERE a.question = 'entered' AND a.plan_id = e.plan_id AND a.source = 'app'"
               " AND a.ts >= e.ts) ORDER BY e.ts",
               (_utc(since), _utc(due))):
        out[r["plan_id"]] = {"plan_id": r["plan_id"], "symbol": r["symbol"], "copied": r["ts"],
                             "copied_at": f"{_ts(r['ts']).astimezone(NEW_YORK):%H:%M}"}
    return list(out.values())


def answered(q, day: date) -> list[str]:
    """Which of the three questions the app has an answer to for day."""
    got = {r["question"] for r in q("SELECT DISTINCT question FROM eod_answers WHERE day = ?"
                                    " AND source = 'app'", (day.isoformat(),))}
    return [k for k in QUESTIONS if k in got]


def started(q) -> datetime | None:
    """When the journal first recorded anything: no sheet is due for a day before it."""
    rows = q("SELECT min(ts) FROM (SELECT min(ts) AS ts FROM calls UNION ALL"
             " SELECT min(written_ts) FROM plans UNION ALL SELECT min(ts) FROM plan_events)")
    return _ts(rows[0][0]) if rows and rows[0][0] else None


def eod(j, body, source: str = "app") -> dict:
    """The sheet's answers: {day, entered: {plan_id: as_planned|changed|no}, what, why,
    feel}, any of them; each answer one row."""
    _keys(body, {"day", "entered", "what", "why", "feel"}, {"day"})
    try:
        day = date.fromisoformat(body["day"])
    except (TypeError, ValueError):
        raise Invalid("day is a date, YYYY-MM-DD.") from None
    now = j.now()
    due = end_of_day(day)
    if due is None:
        raise Invalid("day is not a trading day.")
    if due > now:
        raise Invalid(f"That sheet opens at {due.astimezone(NEW_YORK):%H:%M} ET.")
    entered = body.get("entered") or {}
    if not isinstance(entered, dict):
        raise Invalid("entered maps plan ids to as_planned, changed or no.")
    copied = {r["plan_id"] for r in _q(j)("SELECT DISTINCT plan_id FROM plan_events"
                                          " WHERE kind = 'copy' AND ts <= ?", (_utc(due),))}
    for pid, value in entered.items():
        if pid not in copied:
            raise Invalid(f"You did not copy {str(pid)[:40]} by that sheet.")
        if not isinstance(value, str) or value not in ENTERED:
            raise Invalid("entered is as_planned, changed or no.")
    what, why = _text(body, "what"), _text(body, "why")
    feel = body.get("feel")
    if feel is not None and (not isinstance(feel, str) or feel not in MOODS):
        raise Invalid("feel is one of " + ", ".join(MOODS) + ".")
    rows = [("entered", pid, v) for pid, v in entered.items()] + [
        (k, None, v) for k, v in (("what", what), ("why", why), ("feel", feel)) if v is not None]
    if not rows:
        raise Invalid("Nothing to journal: answer at least one question.")
    with j.db:
        j.db.executemany("INSERT INTO eod_answers(ts, day, question, plan_id, answer, source)"
                         " VALUES (?, ?, ?, ?, ?, ?)",
                         [(_utc(now), day.isoformat(), k, pid, v, source) for k, pid, v in rows])
    q = _q(j)
    left = pending(q, day) if day == sheet_day(now) else []
    return {"day": day.isoformat(), "journalled": len(rows),
            "answered": not left and answered(q, day) == list(QUESTIONS)}


def labels(q) -> dict:
    """Phase 2's labels: what the owner said in the app. Telegram's (source=telegram) never
    go in, as its bot terms bar building datasets from bot chats."""
    return {"eod_answers": [dict(r) for r in q(
                "SELECT * FROM eod_answers WHERE source = 'app' ORDER BY id")],
            "plan_events": [dict(r) for r in q(
                "SELECT * FROM plan_events WHERE source = 'app' ORDER BY id")],
            "fills": [dict(r) for r in q("SELECT * FROM fills WHERE source = 'app' ORDER BY id")],
            "alert_ratings": [dict(r) for r in q(
                "SELECT * FROM alert_ratings WHERE source = 'app' ORDER BY id")]}


def sheet_row(q, now: datetime) -> dict | None:
    """Today's Needs you row for the end-of-day sheet, until the app has answered it."""
    day = sheet_day(now)
    first = started(q)
    if day is None or first is None or first.astimezone(NEW_YORK).date() > day:
        return None
    plans, done = pending(q, day), answered(q, day)
    if not plans and done == list(QUESTIONS):
        return None
    due = end_of_day(day)
    parts = [f"End of day · {day:%a} {day.day} {day:%b}"]
    if plans:
        parts.append("did you enter " + ", ".join(dict.fromkeys(p["symbol"] for p in plans))
                     + "?")
    left = len(QUESTIONS) - len(done)
    if left:
        parts.append(f"{'then ' if plans else ''}{left} question{'s' * (left != 1)}")
    return {
        "id": f"eod:{day.isoformat()}", "glyph": "!", "text": " · ".join(parts),
        "source": "your journal", "age": age((now - due).total_seconds()),
        "row": f"{due.astimezone(NEW_YORK):%H:%M} sheet", "ack": False,
        "sheet": {
            "day": day.isoformat(), "due": _utc(due), "plans": plans,
            "entered": [{"value": k, "label": v} for k, v in ENTERED.items()],
            "questions": [{"id": k, "text": v} for k, v in QUESTIONS.items()],
            "moods": [{"value": k, "label": v} for k, v in MOODS.items()],
            "answered": done,
        },
    }


# --- GET /journal -----------------------------------------------------------------------

LIST_MAX = 200
BY = {"app": "you, in the app", "telegram": "you, via Telegram"}
REFS = {"event": "plan_events", "fill": "fills", "eod": "eod_answers",
        "excursion": "excursions"}  # a ref's prefix and the table behind it


def _px(v: float) -> str:
    return f"{v:,.2f}" if abs(v) >= 1 else f"{v:.6f}".rstrip("0")


def _qty(v: float) -> str:
    return f"{v:g}"


def _r(v: float | None) -> str:
    return "—" if v is None else f"{'+' if v >= 0 else '−'}{abs(v):.2f}R"


def journal(q, now: datetime) -> dict:
    """GET /journal: what was journalled about your plans, newest first, final strings.
    Free text you typed passes the same word guard as every surface."""
    from powerhouse.render import _say  # render imports this module
    sym = {r["id"]: r["symbol"] for r in q("SELECT id, symbol FROM plans")}
    out = []

    def add(ts, kind, text, source, ref):
        out.append((ts, ref, {"ref": ref, "kind": kind, "text": _say(text), "source": source,
                              "age": age((now - _ts(ts)).total_seconds())}))

    for r in q("SELECT id, version, written_ts, stage FROM plans"):
        what = "written" if r["version"] == 1 else "removed from plans.yaml" if (
            r["stage"] == "invalidated") else f"edited, version {r['version']}"
        add(r["written_ts"], "plan", f"{sym[r['id']]} · {r['id']} · plan {what}", "plans.yaml",
            f"plan:{r['id']}@{r['version']}")
    for r in q("SELECT * FROM plan_events WHERE kind != 'took_it'"):
        text = f"{sym.get(r['plan_id'], '?')} · {r['plan_id']} · " + (
            "plan text copied" if r["kind"] == "copy" else "skipped" + (
                f": {r['reason']}" if r["reason"] else ""))
        add(r["ts"], "copy" if r["kind"] == "copy" else "skip", text, BY[r["source"]],
            f"event:{r['id']}")
    for r in q("SELECT * FROM fills"):
        t = _ts(r["filled_ts"]).astimezone(NEW_YORK)
        at = f"{t:%a} {t.day} {t:%b %H:%M} ET"
        text = f"{sym.get(r['plan_id'], '?')} · {r['plan_id']} · {r['kind']} " \
            f"{_qty(r['qty'])} at {_px(r['price'])} · {at}" + (
                f" · fees {_px(r['fees'])}" if r["fees"] else "")
        if r["correction_of"]:
            text += f" · corrects fill:{r['correction_of']}"
        add(r["ts"], "correction" if r["correction_of"] else "fill", text, BY[r["source"]],
            f"fill:{r['id']}")
    for r in q("SELECT * FROM excursions"):
        text = f"{sym.get(r['plan_id'], '?')} · {r['plan_id']} · closed · " + (
            f"MAE {_r(r['mae_r'])} · MFE {_r(r['mfe_r'])}" if r["n"] else r["note"])
        add(r["ts"], "MAE/MFE", text, r["source"], f"excursion:{r['id']}")
    for r in q("SELECT * FROM eod_answers"):
        day = date.fromisoformat(r["day"])
        if r["question"] == "entered":
            said = f"did you enter {sym.get(r['plan_id'], r['plan_id'])}? " \
                f"{ENTERED.get(r['answer'], r['answer'])}"
        else:
            said = f"{QUESTIONS[r['question']]} " + (
                MOODS.get(r["answer"], r["answer"]) if r["question"] == "feel" else r["answer"])
        add(r["ts"], "end of day", f"{day:%a} {day.day} {day:%b} · {said}", BY[r["source"]],
            f"eod:{r['id']}")
    out.sort(key=lambda e: (_ts(e[0]), e[1]), reverse=True)
    return {"as_of": _utc(now), "entries": [e for _, _, e in out[:LIST_MAX]]}
