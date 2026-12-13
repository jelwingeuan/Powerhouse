"""Practice: paper practice on a replay of a past session from your own recorded bars.

A practice session names a symbol and a past day your tape holds in full (every 5-minute bar
of the New York regular session for a US name, of the UTC day for crypto), never today. The
replay (GET /replay/{symbol}/{day}?until=HH:MM) serves that day's bars closed by until, read
through intraday.bars_until with until as the cut: nothing after until leaves the core, not
the day's high or low, not its bar count. The opening range comes once it has formed. Each
replay of a day journals its until in practice_seen when it is further than that day had
been watched, in any session: the core remembers how far each day has been watched.

Practice fills are journal rows about the replay, never sent anywhere (practice_sessions,
practice_fills and practice_seen, append-only like the owner's other tables). A fill's price
is the close of the replay bar that closed at its `at`, never a price the owner types. The
replay clock only moves forward: `at` is never earlier than how far its day has been
watched, nor than the session's latest fill, so a day watched to the end can't be practised
again from earlier. A fill's `at` counts as watched too, journalled before its price is
told, even when the fill is then refused. A correction is a new row pointing at the first,
on the same clock. Positions are derived the way entries.positions derives real ones: 1R is
the distance from the average entry to the stop of the first entry. Practice never touches
plans, real fills or positions, the desk risk checks, alerts, the scorecard or calibration:
none of them reads these tables.
"""

import re
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from powerhouse import entries, intraday, render
from powerhouse.clock import NEW_YORK, regular_hours
from powerhouse.entries import EPS, Invalid, _keys, _number, _text, _utc
from powerhouse.outcomes import _norm

LABEL = "A replay of a past session from your own recorded bars, practice only."
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9.-]{0,19}")
HM = re.compile(r"([01][0-9]|2[0-4]):([0-5][0-9])")
OR_MINUTES = 15
_FULL: dict = {}  # (data dir, symbol, day, cut): whether the tape holds that day in full


def _symbol(text) -> tuple[str, bool]:
    sym = _norm(text) if isinstance(text, str) else ""
    if not SYMBOL.fullmatch(sym):
        raise Invalid("symbol is a ticker like TSLA or BTC-USD.")
    return sym, entries.crypto(sym)


def _tz(coin: bool):
    return UTC if coin else NEW_YORK


def _today(now: datetime, coin: bool) -> date:
    return now.astimezone(_tz(coin)).date()


def _cut(now: datetime, coin: bool) -> datetime:
    """The start of today: the tape as it stood then decides which past days are full."""
    return datetime.combine(_today(now, coin), time(), _tz(coin)).astimezone(UTC)


def _hours(day: date, coin: bool) -> tuple[datetime, datetime] | None:
    if coin:
        opens = datetime.combine(day, time(), UTC)
        return opens, opens + timedelta(days=1)
    return regular_hours(day)


def days(data_dir: Path, symbol: str, now: datetime | None = None) -> list[str]:
    """The past days your tape can replay, oldest first: full sessions for US names, full
    UTC days for crypto. Never today."""
    sym, coin = _symbol(symbol)
    now = now or datetime.now(UTC)
    return [s["day"] for s in intraday.sessions(data_dir, sym, "5m", _cut(now, coin),
                                                crypto=coin) if s["full"]]


def _session_hours(data: Path, sym: str, coin: bool, day, now: datetime) -> tuple:
    """(open, close) of a day the tape can replay; Invalid in plain words otherwise."""
    try:
        day = date.fromisoformat(day) if isinstance(day, str) else None
    except ValueError:
        day = None
    if day is None:
        raise Invalid("day is a date, YYYY-MM-DD.")
    if day >= _today(now, coin):
        raise Invalid("Practice replays a past day, never today or later.")
    hours = _hours(day, coin)
    if hours is None:
        raise Invalid(f"{day} is not a trading day.")
    cut = _cut(now, coin)
    key = (str(data), sym, day, cut)
    if key not in _FULL:
        found = intraday.split_sessions(intraday.bars_until(
            data, sym, "5m", cut, crypto=coin, since=hours[0]), coin)
        _FULL[key] = any(s["day"] == day.isoformat() and s["full"] for s in found)
    if not _FULL[key]:
        raise Invalid(f"Your tape does not hold every bar of {sym} on {day}, so it cannot"
                      " replay that day.")
    return hours


def _interval(v) -> str:
    v = "5m" if v is None else v
    if v not in intraday.STEP:
        raise Invalid("interval is 1m or 5m.")
    return v


def _clock(text, day: date, hours: tuple, coin: bool, key: str) -> datetime:
    """HH:MM on day (New York for US names, UTC for crypto), inside the session."""
    m = HM.fullmatch(text) if isinstance(text, str) else None
    t = m and datetime.combine(day, time(), _tz(coin)) + timedelta(
        hours=int(m[1]), minutes=int(m[2]))
    if not t or not hours[0] <= t <= hours[1]:
        lo, hi = (f"{h.astimezone(_tz(coin)):%H:%M}" for h in hours)
        raise Invalid(f"{key} is a time from {lo} to {'24:00' if coin else hi}"
                      f" {'UTC' if coin else 'New York time'} that day, like {lo}.")
    return t.astimezone(UTC)


def _cut_bars(data: Path, sym: str, coin: bool, interval: str, hours: tuple,
              until: datetime) -> list[dict]:
    """The day's bars closed by until, read with until as the cut."""
    return [b for b in intraday.bars_until(data, sym, interval, until, crypto=coin,
                                           since=hours[0])
            if datetime.fromisoformat(b["start"]) < hours[1]]


def replay(j, symbol: str, day, until=None, interval=None) -> dict:
    """GET /replay/{symbol}/{day}?until=HH:MM&interval=: the day's bars closed by until (the
    open when not given), and the opening range once formed (US names). Nothing later. Before
    they leave the core, until is journalled as how far the day has been watched."""
    data, now = j.data, j.now()
    sym, coin = _symbol(symbol)
    interval = _interval(interval)
    hours = _session_hours(data, sym, coin, day, now)
    d = hours[0].astimezone(_tz(coin)).date()
    cut = hours[0] if until is None else _clock(until, d, hours, coin, "until")
    got = _cut_bars(data, sym, coin, interval, hours, cut)
    with j.db:
        _watch(j, sym, d.isoformat(), cut.astimezone(UTC).isoformat(), now)
    rng = None if coin else intraday.opening_range(
        {"bars": got, "open": hours[0].isoformat()}, OR_MINUTES)
    return {"symbol": sym, "day": d.isoformat(), "interval": interval,
            "tz": "UTC" if coin else NEW_YORK.key, "open": hours[0].isoformat(),
            "close": hours[1].isoformat(), "until": cut.isoformat(),
            "time": f"{cut.astimezone(_tz(coin)):%H:%M}" if cut < hours[1] or not coin
            else "24:00", "bars": got,
            "opening_range": rng and {"high": rng[0], "low": rng[1], "minutes": OR_MINUTES},
            "label": LABEL, "disclaimer": render.NOT_ADVICE,
            "as_of": _utc(now)}


# --- the journal --------------------------------------------------------------------------

def _q(j):
    return lambda sql, args=(): j.db.execute(sql, args).fetchall()


def _watch(j, sym: str, day: str, until: str, now: datetime) -> str | None:
    """How far sym's day had been watched (a replay's until or a fill's at, UTC), in any
    session; until is journalled when it is further. Inside the caller's transaction."""
    seen = j.db.execute("SELECT max(until) FROM practice_seen WHERE symbol = ? AND day = ?",
                        (sym, day)).fetchone()[0]
    if seen is None or until > seen:
        j.db.execute("INSERT INTO practice_seen(ts, symbol, day, until) VALUES (?, ?, ?, ?)",
                     (_utc(now), sym, day, until))
    return seen


def start(j, body) -> dict:
    """POST /practice {symbol, day, interval?, setup?, note?}: one practice session."""
    _keys(body, {"symbol", "day", "interval", "setup", "note"}, {"symbol", "day"})
    sym, coin = _symbol(body["symbol"])
    interval = _interval(body.get("interval"))
    now = j.now()
    hours = _session_hours(j.data, sym, coin, body["day"], now)
    setup, note = _text(body, "setup"), _text(body, "note")
    day = hours[0].astimezone(_tz(coin)).date().isoformat()
    with j.db:
        cur = j.db.execute("INSERT INTO practice_sessions(ts, symbol, day, interval, setup,"
                           " note) VALUES (?, ?, ?, ?, ?, ?)",
                           (_utc(now), sym, day, interval, setup, note))
    return _session(_q(j), _row(j, cur.lastrowid))


def _row(j, sid: int) -> dict:
    row = j.db.execute("SELECT * FROM practice_sessions WHERE id = ?", (sid,)).fetchone()
    if row is None:
        raise LookupError(sid)
    return dict(row)


def _priced(j, s: dict, kind: str, side: str, body: dict) -> dict:
    """A fill row's checked values: at a bar close, its price that bar's close, the stop (and
    target) of an entry on the right side of it."""
    if "price" in body:
        raise Invalid("price is the replay bar's close; it is never typed.")
    if side not in ("LONG", "SHORT"):
        raise Invalid("side is LONG or SHORT.")
    qty = _number(body, "qty")
    coin = entries.crypto(s["symbol"])
    hours = _hours(date.fromisoformat(s["day"]), coin)
    at = _clock(body.get("at"), date.fromisoformat(s["day"]), hours, coin, "at")
    bar = [b for b in _cut_bars(j.data, s["symbol"], coin, s["interval"], hours, at)
           if datetime.fromisoformat(b["asof"]) == at]
    if not bar:
        raise Invalid(f"No {s['interval']} bar of yours closed at {body['at']} that day: at is"
                      " a bar's close on the replay.")
    with j.db:  # committed before at's price is told, so a refused fill still counts as watched
        seen = _watch(j, s["symbol"], s["day"], at.isoformat(), j.now())
        if seen and at.isoformat() < seen:
            raise Invalid("The replay clock only moves forward: you have already watched this"
                          f" day's replay to {_hm(s, seen)}, so a practice fill is at"
                          f" {_hm(s, seen)} or later.")
    price = bar[0]["c"]
    stop = target = None
    if kind == "entry":
        if "stop" not in body:
            raise Invalid("An entry needs a stop.")
        stop = _number(body, "stop")
        target = _number(body, "target") if body.get("target") is not None else None
        sign = 1 if side == "LONG" else -1
        if sign * (price - stop) <= 0:
            raise Invalid(f"A {side.lower()}'s stop goes {'under' if sign > 0 else 'over'} the"
                          f" entry, {price:g} at that bar's close.")
        if target is not None and sign * (target - price) <= 0:
            raise Invalid(f"A {side.lower()}'s target goes {'over' if sign > 0 else 'under'}"
                          f" the entry, {price:g} at that bar's close.")
    elif body.get("stop") is not None or body.get("target") is not None:
        raise Invalid("stop and target go on an entry.")
    return {"at": at.isoformat(), "qty": qty, "price": price, "stop": stop, "target": target}


def _write(j, s: dict, row: dict) -> dict:
    """Inserts one fills row on the replay clock; Invalid rolls it back."""
    now = j.now()
    with j.db:
        last = j.db.execute("SELECT max(at) FROM practice_fills WHERE session_id = ?",
                            (s["id"],)).fetchone()[0]
        if last and row["at"] < last:
            raise Invalid("The replay clock only moves forward: at is not before"
                          f" {_hm(s, last)}, your latest fill in this session.")
        cur = j.db.execute(
            "INSERT INTO practice_fills(session_id, ts, at, side, kind, qty, price, stop,"
            " target, correction_of) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (s["id"], _utc(now), row["at"], row["side"], row["kind"], row["qty"],
             row["price"], row["stop"], row["target"], row.get("correction_of")))
        # again under the write lock: a replay served since _priced's check can't let it through
        seen = j.db.execute("SELECT max(until) FROM practice_seen WHERE symbol = ? AND day = ?",
                            (s["symbol"], s["day"])).fetchone()[0]
        if seen and row["at"] < seen:
            raise Invalid("The replay clock only moves forward: you have already watched this"
                          f" day's replay to {_hm(s, seen)}, so a practice fill is at"
                          f" {_hm(s, seen)} or later.")
        held = _positions(_q(j), s)  # Invalid rolls the fill back
    return {"fill": cur.lastrowid, "session": s["id"], "at": row["at"], "time": _hm(s, row["at"]),
            "price": row["price"], "positions": held}


def fill(j, session_id: int, body) -> dict:
    """POST /practice/{session}/fill {kind, side, qty, at (HH:MM, a bar close), stop (on an
    entry), target?}."""
    s = _row(j, session_id)
    _keys(body, {"kind", "side", "qty", "at", "stop", "target", "price"},
          {"kind", "side", "qty", "at"})
    if body["kind"] not in ("entry", "exit"):
        raise Invalid("kind is entry or exit.")
    row = _priced(j, s, body["kind"], body["side"], body)
    return _write(j, s, {**row, "kind": body["kind"], "side": body["side"]})


def correct(j, fill_id: int, body) -> dict:
    """POST /practice/fill/{id}/correct {qty, at, stop?, target?}: a new row for one already
    there, on the same clock; kind and side stay."""
    first = j.db.execute("SELECT * FROM practice_fills WHERE id = ?", (fill_id,)).fetchone()
    if first is None:
        raise LookupError(fill_id)
    _keys(body, {"qty", "at", "stop", "target", "price"}, {"qty", "at"})
    s = _row(j, first["session_id"])
    row = _priced(j, s, first["kind"], first["side"], body)
    out = _write(j, s, {**row, "kind": first["kind"], "side": first["side"],
                        "correction_of": first["correction_of"] or first["id"]})
    return {**out, "correction_of": first["correction_of"] or first["id"]}


# --- positions ----------------------------------------------------------------------------

def _hm(s: dict, at: str) -> str:
    """HH:MM on the day's clock; a crypto day's last close is 24:00, as on the replay."""
    t = datetime.fromisoformat(at).astimezone(_tz(entries.crypto(s["symbol"])))
    return "24:00" if t.date().isoformat() > s["day"] else f"{t:%H:%M}"


def _fills(q, sid: int) -> list[dict]:
    """A session's fills as they count: the newest row of each correction chain, by at."""
    last: dict[int, dict] = {}
    for r in q("SELECT * FROM practice_fills WHERE session_id = ? ORDER BY id", (sid,)):
        r = dict(r)
        r["root"] = r["correction_of"] or r["id"]
        last[r["root"]] = r
    return sorted(last.values(), key=lambda r: (r["at"], r["root"]))


def _positions(q, s: dict) -> list[dict]:
    """A session's positions, oldest first; Invalid if an exit is more than is open or a fill
    is on the other side of the open position."""
    out, cur = [], None
    for f in _fills(q, s["id"]):
        if cur and f["side"] != cur["entries"][0]["side"]:
            raise Invalid(f"Your open practice position is {cur['entries'][0]['side']}: close"
                          " it before one on the other side.")
        if f["kind"] == "entry":
            cur = cur or {"entries": [], "exits": []}
            cur["entries"].append(f)
            continue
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
    return [_position(s, p) for p in out]


def _position(s: dict, p: dict) -> dict:
    ins, outs = p["entries"], p["exits"]
    first = ins[0]
    qty_in, qty_out = sum(f["qty"] for f in ins), sum(f["qty"] for f in outs)
    avg = sum(f["qty"] * f["price"] for f in ins) / qty_in
    closed = qty_out >= qty_in * (1 - EPS)
    sign = 1 if first["side"] == "LONG" else -1
    one_r = sign * (avg - first["stop"])
    r = note = None
    if one_r <= 0:
        note = "your stop is not beyond your average entry, so 1R is not defined"
    elif closed:
        pnl = sign * (sum(f["qty"] * f["price"] for f in outs) - qty_in * avg)
        r = round(pnl / (one_r * qty_in), 4)
    return {
        "session": s["id"], "symbol": s["symbol"], "day": s["day"],
        "setup": s["setup"] or "no setup", "side": first["side"],
        "state": "closed" if closed else "open", "opened": first["at"],
        "closed": outs[-1]["at"] if closed else None,
        "closed_ts": outs[-1]["ts"] if closed else None,
        "open_qty": 0.0 if closed else round(qty_in - qty_out, 10), "qty": qty_in,
        "avg_entry": round(avg, 10),
        "avg_exit": round(sum(f["qty"] * f["price"] for f in outs) / qty_out, 10)
        if outs else None,
        "stop": first["stop"], "target": first["target"],
        "one_r": round(one_r, 10) if one_r > 0 else None, "r": r, "note": note,
        "fill_ids": [f["id"] for f in ins + outs], "practice": True,
    }


def positions(q) -> list[dict]:
    """Every practice position, by session then oldest first, each tagged practice: True."""
    return [p for s in q("SELECT * FROM practice_sessions ORDER BY id")
            for p in _positions(q, dict(s))]


# --- GET /practice ------------------------------------------------------------------------

LIST_MAX = 200


def _session(q, s: dict) -> dict:
    fills = _fills(q, s["id"])
    last = max((f["at"] for f in q("SELECT at FROM practice_fills WHERE session_id = ?",
                                   (s["id"],))), default=None)
    seen = max((r["until"] for r in q("SELECT until FROM practice_seen WHERE symbol = ? AND"
                                      " day = ?", (s["symbol"], s["day"]))), default=None)
    return {"id": s["id"], "ts": s["ts"], "symbol": s["symbol"], "day": s["day"],
            "interval": s["interval"],
            "setup": s["setup"] and render._say(s["setup"]),
            "note": s["note"] and render._say(s["note"]),
            "clock": last, "time": last and _hm(s, last), "seen": seen and _hm(s, seen),
            "fills": [{"id": f["id"], "ts": f["ts"], "at": f["at"], "time": _hm(s, f["at"]),
                       "side": f["side"], "kind": f["kind"], "qty": f["qty"],
                       "price": f["price"], "stop": f["stop"], "target": f["target"],
                       "correction_of": f["correction_of"]} for f in fills],
            "positions": [{**p, "setup": render._say(p["setup"])} for p in _positions(q, s)]}


def view(q, now: datetime) -> dict:
    """GET /practice: practice sessions newest first, with their fills, positions and R, and
    how far each one's day has been watched (seen)."""
    rows = q("SELECT * FROM practice_sessions ORDER BY id DESC LIMIT ?", (LIST_MAX,))
    return {"as_of": _utc(now), "label": LABEL, "disclaimer": render.NOT_ADVICE,
            "sessions": [_session(q, dict(s)) for s in rows]}
