"""Triggers: the moment a plan's own setup fires on the intraday bars, and the plain ticket.

The owner writes the setup in plans.yaml; nothing here proposes one, and nothing is sent
anywhere: the ticket is text the owner copies into their own broker.
  - {id: T-1, symbol: TSLA, entry: 364.18, stop: 358.32, target: 370.04, flat_by: '15:55',
     trigger: {setup: orb, or_minutes: 15, interval: 5m, min_volume_x: 1.5}}
  - {..., trigger: {setup: level, level: 371.20, interval: 5m}}

Ported from day-trader-skill's trader-entry (THIRD_PARTY.md); a LONG matches it, a SHORT is
its mirror (a close below the range low or the level).
  orb    the range is the high and low of the session's first or_minutes (15: the 09:30, 09:35
         and 09:40 five-minute bars). It fires on the first closed bar after the range that
         CLOSES above the range high. A wick above it is not a trigger.
  level  the first closed bar that closes above the level.
  min_volume_x X: the bar also needs X times the average volume of the range bars.
A trigger's time is its bar's close (the 10:10 bar closes at 10:15) and its price that close,
to the cent. Bars come from intraday.bars_until: only bars closed by now, never the forming
one. A bar that closed before the trigger block was written is not a trigger: an edit to the
block re-arms it, an edit that leaves it alone (a new target) does not.

The entry window (rules.yaml desk: no_entries_before, default 09:45, no_entries_after,
default 15:30, New York) is judged at the bar's close: a close outside it is not a trigger,
and past the cutoff with none the setup is expired. On a 1 p.m. half day the cutoff moves up
with the close (15:30 becomes 12:30). Crypto has no regular session: level only, no window,
on the UTC day. Statuses: waiting, fired, expired, no-data, each for today's session.

flat_by: '15:55' (New York; moved up 3 hours on a 1 p.m. half day) rings a P1 alert at that
time, only for a plan the owner marked Took It today.
"""

import json
import logging
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from powerhouse import entries, exits, intraday
from powerhouse.clock import NEW_YORK, regular_hours
from powerhouse.router import insert_alert
from powerhouse.watchers import LABEL

log = logging.getLogger(__name__)

WINDOW = {"no_entries_before": "09:45", "no_entries_after": "15:30"}
OPEN, CLOSE = time(9, 30), time(16)
KEYS = {"setup", "or_minutes", "interval", "min_volume_x", "level"}


def _hhmm(text, what: str) -> time:
    try:
        h, m = str(text).strip().split(":")
        if len(m) != 2:
            raise ValueError
        return time(int(h), int(m))
    except (ValueError, TypeError):
        raise ValueError(f"{what} is a New York time in quotes, like '15:55' (got {text!r})") from None


def _short(t) -> str:
    return f"{t.hour}:{t.minute:02d}"


def _num(x, what: str) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not x > 0:
        raise ValueError(f"{what} is a number above 0")
    return float(x)


def parse(raw, crypto: bool) -> str | None:
    """A plans.yaml trigger block as canonical JSON text (defaults filled), None for none.
    ValueError with the plain reason."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("trigger is a block, like {setup: orb, interval: 5m}")
    extra = sorted(set(map(str, raw)) - KEYS)
    if extra:
        raise ValueError(f"trigger has no {extra[0]!r}: it takes {', '.join(sorted(KEYS))}")
    setup = str(raw.get("setup") or "").strip().lower()
    if setup not in ("orb", "level"):
        raise ValueError("trigger setup is orb or level")
    if crypto and setup == "orb":
        raise ValueError("crypto has no opening range: use setup level")
    interval = str(raw.get("interval") or "5m").strip()
    if interval not in intraday.STEP:
        raise ValueError("trigger interval is 1m or 5m")
    minutes = raw.get("or_minutes", 15)
    step = intraday.STEP[interval] // 60
    if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes <= 0 or minutes % step:
        raise ValueError(f"or_minutes is a whole number of {interval} bars, like 15")
    out = {"setup": setup, "interval": interval, "or_minutes": minutes}
    if setup == "level":
        if raw.get("level") is None:
            raise ValueError("setup level needs level: the price to close beyond")
        out["level"] = _num(raw["level"], "level")
    elif raw.get("level") is not None:
        raise ValueError("level is for setup level; orb's level is the range")
    if raw.get("min_volume_x") is not None:
        if crypto:
            raise ValueError("crypto bars carry no volume: drop min_volume_x")
        out["min_volume_x"] = _num(raw["min_volume_x"], "min_volume_x")
    return json.dumps(out, sort_keys=True, separators=(",", ":"))


def parse_flat_by(raw, crypto: bool) -> str | None:
    """'15:55' from plans.yaml's flat_by, None for none. ValueError with the plain reason."""
    if raw is None:
        return None
    if isinstance(raw, int) and not isinstance(raw, bool):  # YAML reads 15:55 unquoted as 955
        raise ValueError("flat_by needs quotes, like flat_by: '15:55'")
    if crypto:
        raise ValueError("crypto has no close: flat_by is for US names")
    t = _hhmm(raw, "flat_by")
    if not OPEN < t < CLOSE:
        raise ValueError("flat_by is a time in the regular session, before 16:00")
    return f"{t:%H:%M}"


def _moved(day: date, t: time, close: datetime) -> datetime:
    """A time at or after an early close moves up with it: 15:30 becomes 12:30 before a 1 p.m.
    close (upstream's early_cutoff). One before the close stays."""
    at = datetime.combine(day, t, NEW_YORK)
    if at < close:
        return at
    moved = at - (datetime.combine(day, CLOSE, NEW_YORK) - close)
    return moved if moved.time() > OPEN else close.astimezone(NEW_YORK)


def flat_at(flat_by: str, day: date) -> datetime | None:
    """When flat_by rings on day (New York), None when the market is closed."""
    hours = regular_hours(day)
    return hours and _moved(day, _hhmm(flat_by, "flat_by"), hours[1])


def _end(b: dict) -> datetime:
    return datetime.fromisoformat(b["asof"])


def evaluate(bars: list[dict], now: datetime, trigger: dict, side: str, written: datetime,
             session: tuple[datetime, datetime] | None, rules: dict | None = None) -> dict:
    """The setup's status at now from one session's closed bars (oldest first). session is
    (open, close), None for crypto (no window, level only). Pure: the parity test calls it."""
    rules = rules or {}
    long = side == "LONG"
    step = timedelta(seconds=intraday.STEP[trigger["interval"]])
    orb = trigger["setup"] == "orb"
    beyond = "above" if long else "below"
    out = {"status": "waiting", "setup": trigger["setup"], "level": None, "at": None,
           "at_ny": None, "price": None, "ref": None, "why": "", "bar": None, "range": []}
    if session is None:
        before = cutoff = None
        or_end = None
    else:
        open_, close = session
        day = open_.astimezone(NEW_YORK).date()
        before = datetime.combine(day, _hhmm(rules.get("no_entries_before")
                                             or WINDOW["no_entries_before"], "no_entries_before"),
                                  NEW_YORK)
        cutoff = _moved(day, _hhmm(rules.get("no_entries_after") or WINDOW["no_entries_after"],
                                   "no_entries_after"), close)
        or_end = open_ + timedelta(minutes=trigger["or_minutes"])
        if now < open_:
            out["why"] = "the market opens at 9:30" + (
                f" and the range is set at {_short(or_end.astimezone(NEW_YORK))}" if orb else "")
            return out
    rng = [b for b in bars if or_end and datetime.fromisoformat(b["start"]) < or_end]
    vols = [b["v"] for b in rng]
    avg = sum(vols) / len(vols) if vols and None not in vols else None
    out["range"] = rng
    if orb:
        if now < or_end:
            out["why"] = (f"{len(rng)} of {trigger['or_minutes'] * 60 // int(step.total_seconds())}"
                          f" range bars closed; the range is set at "
                          f"{_short(or_end.astimezone(NEW_YORK))}")
            return out
        if not rng:
            return out | {"status": "no-data", "why": "no bars for the opening range on your tape"}
        level = max(b["h"] for b in rng) if long else min(b["l"] for b in rng)
        what = f"the range {'high' if long else 'low'} {level:.2f}"
    else:
        level = trigger["level"]
        what = f"your level {exits._num(level)}"
    out["level"] = round(level, 2)
    least = trigger.get("min_volume_x")
    hit = thin = None
    for b in bars:
        end = _end(b)
        if orb and datetime.fromisoformat(b["start"]) < or_end:
            continue
        if cutoff and (end < before or end > cutoff):
            continue
        if end <= written or not (b["c"] > level if long else b["c"] < level):
            continue
        vx = b["v"] / avg if avg and b["v"] is not None else None
        if least and (vx is None or vx < least):
            thin = b
            continue
        hit = b
        break
    if hit:
        end = _end(hit)
        start = datetime.fromisoformat(hit["start"]).astimezone(NEW_YORK)
        return out | {"status": "fired", "at": end.astimezone(UTC).isoformat(),
                      "at_ny": end.astimezone(NEW_YORK).isoformat(), "price": round(hit["c"], 2),
                      "ref": hit["ref"], "bar": hit,
                      "why": f"the {_short(start)} bar closed {beyond} {what}"}
    if not bars:
        return out | {"status": "no-data", "why": "no bars on your tape for this session yet"}
    if cutoff and now >= cutoff:
        early = session[1].astimezone(NEW_YORK).time() < CLOSE
        return out | {"status": "expired",
                      "why": f"no close {beyond} {what} by {_short(cutoff)}, the last time for a "
                             "new entry" + (" (1 p.m. half day)" if early else "")}
    last = bars[-1]
    start = _short(datetime.fromisoformat(last["start"]).astimezone(NEW_YORK))
    if thin is last:
        out["why"] = (f"the {start} bar closed {beyond} at {last['c']:.2f} but on "
                      f"{(last['v'] or 0) / avg if avg else 0:.2f}x the range's volume, under "
                      f"your {least:.2f}x")
    elif before and _end(last) < before and (last["c"] > level if long else last["c"] < level):
        out["why"] = (f"the {start} bar closed {beyond} at {last['c']:.2f}, but no entries "
                      f"before {_short(before)}")
    else:
        out["why"] = f"last close {last['c']:.2f} ({start} bar), {what}"
    return out


def armed(versions: list[dict]) -> datetime:
    """When the latest version's trigger block was written: the first of the latest unbroken
    run of versions (oldest first) with this same block."""
    first = versions[-1]
    for v in reversed(versions):
        if v["trigger"] != first["trigger"]:
            break
        first = v
    return datetime.fromisoformat(first["written_ts"])


def state(plan: dict, data_dir: Path, now: datetime, rules: dict | None = None,
          written: datetime | None = None) -> dict:
    """{status: waiting|fired|expired|no-data, setup, level, at (the bar's close, UTC), at_ny,
    price, ref, why, bar, range} for today's session of a plan row with a trigger. rules is
    rules.yaml's desk block (the entry window); written is armed() (else the version's time)."""
    trigger = json.loads(plan["trigger"])
    crypto = entries.crypto(plan["symbol"])
    written = written or datetime.fromisoformat(plan["written_ts"])
    if crypto:
        day = now.astimezone(UTC).date()
        session, since = None, datetime.combine(day, time(), UTC)
    else:
        day = now.astimezone(NEW_YORK).date()
        session = regular_hours(day)
        if session is None:
            return {"status": "no-data", "setup": trigger["setup"], "level": None, "at": None,
                    "at_ny": None, "price": None, "ref": None, "bar": None, "range": [],
                    "why": "the market is closed today"}
        since = session[0]
    bars = intraday.bars_until(data_dir, plan["symbol"], trigger["interval"], now,
                               crypto=crypto, since=since)
    mine = next((s["bars"] for s in intraday.split_sessions(bars, crypto)
                 if s["day"] == day.isoformat()), [])
    st = evaluate(mine, now, trigger, plan["side"], written, session, rules)
    if crypto:
        st["why"] += " · crypto: level only, no entry window, on the UTC day"
    return st


def ticket(plan: dict, st: dict, rules: dict | None, flat: datetime | None) -> str | None:
    """"LONG 8 TSLA · stop 358.32 · target 370.04 · flat by 15:55" once fired, else None.
    Units are exits.units with the desk rules at the trigger price."""
    if st["status"] != "fired":
        return None
    num = exits._num
    u = exits.units(st["price"], plan["stop"], rules or {}, entries.crypto(plan["symbol"]))
    parts = [f"{plan['side']} {num(u['units']) + ' ' if u['units'] else ''}{plan['symbol']}",
             f"stop {num(plan['stop'])}"]
    if plan.get("target") is not None:
        parts.append(f"target {num(plan['target'])}")
    if flat:
        parts.append(f"flat by {flat.astimezone(NEW_YORK):%H:%M}")
    if not u["units"]:
        parts.append(u["reason"])
    return " · ".join(parts)


# --- watching: the core runs watch() once a minute, after a bar closes -----------------------

def live(journal, today: date) -> list[dict]:
    """The latest version of each live plan that has a trigger or a flat_by."""
    return [dict(r) for r in journal.db.execute(
        "SELECT * FROM plans p WHERE stage != 'invalidated' AND expiry_day >= ?"
        " AND (trigger IS NOT NULL OR flat_by IS NOT NULL)"
        " AND version = (SELECT max(version) FROM plans WHERE id = p.id) ORDER BY id",
        (today.isoformat(),))]


def _said(journal, plan: dict) -> list[dict]:
    """The trigger calls journalled for this plan's current trigger block."""
    out = []
    for (reasoning,) in journal.db.execute(
            "SELECT reasoning FROM calls WHERE kind = 'trigger' AND subject = ?",
            (plan["symbol"],)):
        r = json.loads(reasoning)
        if r.get("plan") == plan["id"] and r.get("trigger") == plan["trigger"]:
            out.append(r)
    return out


def _bar_input(b: dict, interval: str, now: datetime) -> dict:
    return {"source": f"{b['src']} {interval} bar", "fetched_at": now.isoformat(),
            "as_of": b["asof"], "payload": b}


def watch(data_dir: Path, now: datetime, journal, outbox, rules: dict | None = None) -> None:
    """Evaluate every live plan's trigger and flat_by at now. The first fire of a trigger block
    in a session: one P1 alert and one 'trigger' call with the trigger bar and the range bars.
    An expiry: one call a session, no alert. flat_by: a P1 at its time on a day the plan was marked Took It."""
    ny = now.astimezone(NEW_YORK)
    for plan in live(journal, ny.date()):
        try:
            if plan["trigger"]:
                _trigger(data_dir, now, journal, outbox, rules, plan)
            if plan["flat_by"]:
                _flat(now, journal, outbox, plan)
        except Exception:  # one bad plan never stops the others
            log.exception("trigger watch of %s failed", plan["id"])


def _trigger(data_dir, now, journal, outbox, rules, plan) -> None:
    said = _said(journal, plan)
    day = (now.astimezone(UTC) if entries.crypto(plan["symbol"]) else
           now.astimezone(NEW_YORK)).date().isoformat()
    if any(r["status"] == "fired" and r["day"] == day for r in said):
        return
    versions = journal.db.execute("SELECT trigger, written_ts FROM plans WHERE id = ?"
                                  " AND version <= ? ORDER BY version",
                                  (plan["id"], plan["version"])).fetchall()
    st = state(plan, data_dir, now, rules, armed(versions))
    if st["status"] not in ("fired", "expired") or (st["status"] == "expired" and any(
            r["status"] == "expired" and r["day"] == day for r in said)):
        return
    trigger = json.loads(plan["trigger"])
    stamp = now.astimezone(UTC).isoformat()
    if st["status"] == "fired":
        age_s = (now - datetime.fromisoformat(st["at"])).total_seconds()
        insert_alert(outbox, "P1", "plan", plan["symbol"], f"trigger fired at {st['price']:.2f}",
                     f"your plan {plan['id']} · {trigger['setup']}",
                     LABEL.get(st["bar"]["src"], st["bar"]["src"]), age_s, now)
    inputs = [{"source": "plan", "fetched_at": stamp, "as_of": plan["written_ts"],
               "payload": plan},
              {"source": "rules.yaml", "fetched_at": stamp, "as_of": stamp,
               "payload": {k: (rules or {}).get(k) for k in WINDOW}}]
    inputs += [_bar_input(b, trigger["interval"], now) for b in st["range"]]
    if st["bar"]:
        inputs.append(_bar_input(st["bar"], trigger["interval"], now))
    reasoning = {"plan": plan["id"], "version": plan["version"], "trigger": plan["trigger"],
                 "day": day,
                 **{k: st[k] for k in ("status", "setup", "level", "at", "at_ny", "price", "ref",
                                       "why")}}
    journal.record_call("trigger", plan["symbol"], st["status"],
                        json.dumps(reasoning, ensure_ascii=False), inputs, [])


def _flat(now, journal, outbox, plan) -> None:
    ny = now.astimezone(NEW_YORK)
    at, hours = flat_at(plan["flat_by"], ny.date()), regular_hours(ny.date())
    if not at or not at <= now < hours[1]:
        return
    start = datetime.combine(ny.date(), time(), NEW_YORK).astimezone(UTC).isoformat()
    took = journal.db.execute("SELECT 1 FROM plan_events WHERE plan_id = ? AND kind = 'took_it'"
                              " AND ts >= ?", (plan["id"], start)).fetchone()
    if took:
        insert_alert(outbox, "P1", "plan", plan["symbol"], f"flat by {at:%H:%M}",
                     f"your plan {plan['id']}", "your plan", (now - at).total_seconds(), now)
