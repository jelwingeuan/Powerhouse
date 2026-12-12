"""The Time Machine: the owner's plan replayed on sessions built from their own recorded bars.

A simulation built from the stock's own recent bars, not a prediction: earnings, news and
halts can do what those sessions never did. The owner writes the plan; this only replays it.

Ported from day-trader-skill's trader-timemachine (THIRD_PARTY.md): the same algorithm and the
same random draws, so a LONG matches upstream; a SHORT is its mirror.
  1. The pool: the last 60 full sessions before the plan's day on your tape, read through
     intraday.bars_until up to the entry bar's close (no lookahead, no backfill). US names:
     New York regular sessions of 78 five-minute bars, half days and gappy days left out.
     Crypto: UTC days of 288 five-minute bars. For every slot 1.. of the day, each session's
     bar as (open, high, low, close) / the previous bar's close.
  2. One replay starts at the entry and walks the rest of the session: for bar i it draws a
     slot j = i + randint(-window, window), kept in 1..slots-1, then one past bar from
     pool[j], scaled to the current price. The stop is checked before the target in every bar,
     so a bar that touches both counts as the stop.
  3. Outcomes: target or stop (whichever first), else "close" at until: the plan's flat_by,
     else the close (13:00 on a half day); the end of the UTC day for crypto. green = target
     first, or beyond the entry at until. R = the target's R, -1 at the stop, else
     (price at until - entry) / risk.
  4. 10,000 replays with seed 19 by default; the fan chart is a second run of 2,000 paths with
     the same seed; the histogram has 24 bins between the 1st and 99th percentile.
  5. History: the plan's own opening-range trigger re-run on each pool session, first close
     beyond the range inside the desk's entry window (with its min_volume_x) = entry, the same
     stop-first rule. A level is that day's price, so a level plan has no history.
Refused in plain words with fewer than 20 full sessions or an entry bar not on the tape.
"""

import hashlib
import json
import math
import random
import statistics
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

from powerhouse import desk, entries, intraday, triggers
from powerhouse.clock import NEW_YORK, regular_hours

SESSION_BARS = 78  # 9:30 to 16:00 in 5-minute bars
DAY_BARS = 288  # a UTC day in 5-minute bars (crypto)
OPEN_MIN = 9 * 60 + 30
MIN_SESSIONS = 20
POOL = 60  # the most recent full sessions in the pool
LOOKBACK = timedelta(days=95)  # 60 NYSE sessions with holidays; crypto reads POOL + 1 days
MAX_REPLAYS = 20000
SAMPLE_PATHS = 160
BAND_PATHS = 2000
BAND_Q = (0.05, 0.25, 0.5, 0.75, 0.95)
HIST_BINS = 24
COIN_FLIP = 0.05  # verdict thresholds, see verdict()
STRONG = 0.15
MANY_NEITHER = 0.40
STEP = timedelta(minutes=5)
LABEL = "Simulation from your own recorded bars of this symbol, not a prediction."


class Refused(Exception):
    """The run can't go ahead; its text says why, in plain words."""


def clock12(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return "%d:%02d %s" % (h % 12 or 12, m, "AM" if h < 12 else "PM")


# --- the simulation (upstream's sim.py) -------------------------------------------------------

def build_pool(sessions: list, slots: int = SESSION_BARS) -> list:
    """pool[i] = every past session's bar i as (o, h, l, c) / bar i-1's close, in date order."""
    pool = [[] for _ in range(slots)]
    for _, D in sessions:
        for i in range(1, slots):
            pc = D[i - 1]["c"]
            pool[i].append((D[i]["o"] / pc, D[i]["h"] / pc, D[i]["l"] / pc, D[i]["c"] / pc))
    return pool


def pct(a, q):
    return a[min(len(a) - 1, int(q * len(a)))]


def simulate(pool, entry, stop, target, k, last, replays=10000, seed=19, window=2, side="LONG"):
    """Monte Carlo replays of bars k+1..last. Same draws and order as upstream's sim.py."""
    long = side == "LONG"
    top = len(pool) - 1
    risk = (entry - stop) if long else (stop - entry)
    r_target = round(((target - entry) if long else (entry - target)) / risk, 4)

    def slot(rng, i):
        return i if window == 0 else min(top, max(1, i + rng.randint(-window, window)))

    rng = random.Random(seed)
    choice = rng.choice
    outcomes, closes, paths = [], [], []
    for n in range(replays):
        p = entry
        outcome = None
        keep = n < SAMPLE_PATHS
        path = [entry]
        for i in range(k + 1, last + 1):
            o, h, l, c = choice(pool[slot(rng, i)])
            hi, lo, cl = p * h, p * l, p * c
            if outcome is None:
                if long:
                    if lo <= stop:
                        outcome = "stop"  # both inside one bar: count the loss (conservative)
                    elif hi >= target:
                        outcome = "target"
                else:
                    if hi >= stop:
                        outcome = "stop"
                    elif lo <= target:
                        outcome = "target"
            p = cl
            if keep:
                path.append(round(p, 2))
        outcomes.append(outcome or "close")
        closes.append(p)
        if keep:
            paths.append(path)
    cnt = {x: outcomes.count(x) for x in ("target", "stop", "close")}
    green = sum(1 for o, p in zip(outcomes, closes)
                if o == "target" or (o == "close" and (p > entry if long else p < entry)))
    Rs = [r_target if o == "target" else -1.0 if o == "stop" else
          ((p - entry) if long else (entry - p)) / risk for o, p in zip(outcomes, closes)]
    srt = sorted(closes)
    # percentile bands per bar for the fan chart: a second run of 2,000 paths, same seed
    rng = random.Random(seed)
    choice = rng.choice
    allp = []
    for n in range(BAND_PATHS):
        p = entry
        path = [entry]
        for i in range(k + 1, last + 1):
            o, h, l, c = choice(pool[slot(rng, i)])
            p = p * c
            path.append(p)
        allp.append(path)
    bands = []
    for j in range(last - k + 1):
        col = sorted(pp[j] for pp in allp)
        bands.append([round(pct(col, q), 2) for q in BAND_Q])
    lo_, hi_ = pct(srt, 0.01), pct(srt, 0.99)
    W = (hi_ - lo_) / HIST_BINS
    bins = [0] * HIST_BINS
    for c in srt:
        b = int((c - lo_) / W) if W > 0 else 0
        if 0 <= b < HIST_BINS:
            bins[b] += 1
    return {
        "replays": replays, "seed": seed, "window": window, "bars_left": last - k,
        "p_target": round(cnt["target"] / replays, 4), "p_stop": round(cnt["stop"] / replays, 4),
        "p_neither": round(cnt["close"] / replays, 4), "p_green": round(green / replays, 4),
        "median_close": round(pct(srt, 0.5), 2), "p5_close": round(pct(srt, 0.05), 2),
        "p95_close": round(pct(srt, 0.95), 2), "avg_R": round(statistics.mean(Rs), 3),
        "r_at_target": r_target, "band_paths": BAND_PATHS, "bands": bands, "sample_paths": paths,
        "hist": {"lo": round(lo_, 2), "hi": round(hi_, 2), "bins": bins},
        "counts": {**cnt, "green": green},
    }


# --- stop rules and the history replay --------------------------------------------------------

def cents_away(x, long):
    """Round a stop to the cent, away from the entry: down for a LONG, up for a SHORT."""
    c = round(x * 100, 4)
    return (math.floor(c) if long else math.ceil(c)) / 100.0


def opening_range(D, n):
    """(high, low) of the first n bars of a session given as {slot: bar} or a list."""
    rows = [D[i] for i in range(n)]
    return max(b["h"] for b in rows), min(b["l"] for b in rows)


def rule_stop(rule, oh, ol, entry, long):
    r = rule["stop_rule"]
    if r == "or_mid":
        return cents_away((oh + ol) / 2, long)
    if r in ("or_low", "or_high"):
        return cents_away(ol if long else oh, long)
    frac = rule["stop_pct"] / 100.0
    return cents_away(entry * (1 - frac) if long else entry * (1 + frac), long)


def history_replay(sessions, rule, last, side="LONG", window=None):
    """The plan's rule on every past full session: entry = the first bar after the opening
    range to close beyond it, up to the until bar, then stop first, then target, bar by bar,
    else the close at until. window is (first, last) entry slots, the desk's entry window;
    None for upstream's (any bar after the range). min_volume_x as in triggers.evaluate."""
    long = side == "LONG"
    n = rule["or_minutes"] // 5
    lo, hi = window or (0, last)
    least = rule.get("min_volume_x")
    trades = []
    for d, D in sessions:
        oh, ol = opening_range(D, n)
        vols = [D[i]["v"] for i in range(n)] if least else []
        avg = sum(vols) / n if least and None not in vols else None
        kk = next((i for i in range(max(n, lo), min(last, hi) + 1)
                   if (D[i]["c"] > oh if long else D[i]["c"] < ol) and (not least or (
                       avg and D[i]["v"] is not None and D[i]["v"] / avg >= least))), None)
        if kk is None:
            continue
        e = round(D[kk]["c"], 2)
        s = rule_stop(rule, oh, ol, e, long)
        risk = (e - s) if long else (s - e)
        if risk <= 0:
            continue
        t = round(e + rule["target_r"] * risk, 2) if long else round(e - rule["target_r"] * risk, 2)
        oc = None
        for b in D[kk + 1:last + 1]:
            if (b["l"] <= s) if long else (b["h"] >= s):
                oc = "stop"
                break
            if (b["h"] >= t) if long else (b["l"] <= t):
                oc = "target"
                break
        cl = D[last]["c"]
        R = ((t - e) if long else (e - t)) / risk if oc == "target" else -1.0 if oc == "stop" else \
            ((cl - e) if long else (e - cl)) / risk
        trades.append({"date": d, "time": clock12(OPEN_MIN + 5 * (kk + 1)), "entry": e, "stop": s,
                       "target": t, "outcome": oc or "close", "R": round(R, 2)})
    return {
        "sessions": len(sessions), "triggered": len(trades),
        "target": sum(1 for x in trades if x["outcome"] == "target"),
        "stop": sum(1 for x in trades if x["outcome"] == "stop"),
        "close": sum(1 for x in trades if x["outcome"] == "close"),
        "green": sum(1 for x in trades if x["R"] > 0),
        "avg_R": round(statistics.mean(x["R"] for x in trades), 3) if trades else None,
        "rule": rule, "trades": trades,
    }


def history_rule(trigger: dict | None, today: dict, entry, stop, target,
                 long) -> tuple[dict | None, str]:
    """(rule, why none) for the history replay: the plan's trigger with its stop as the
    matching stop method, worked out from the plan day's own opening range as upstream's
    'auto' does (or_mid, or_low / or_high), else pct: the stop's distance as a percent."""
    if not trigger:
        return None, "the history replay needs a trigger block in the plan"
    risk = round((entry - stop) if long else (stop - entry), 2)
    rule = {"setup": trigger["setup"], "or_minutes": trigger["or_minutes"], "stop_rule": "pct",
            "target_r": round(((target - entry) if long else (entry - target))
                              / ((entry - stop) if long else (stop - entry)), 2),
            "stop_pct": round(100.0 * risk / entry, 4)}
    if trigger["setup"] == "level":
        return None, "a level is this day's price: past sessions are not replayed against it"
    if trigger["or_minutes"] % 5:
        return None, "the history replay runs on 5-minute bars: or_minutes must be a multiple of 5"
    n = trigger["or_minutes"] // 5
    if all(i in today for i in range(n)):
        oh, ol = opening_range(today, n)
        if abs(cents_away((oh + ol) / 2, long) - stop) < 0.005:
            rule["stop_rule"] = "or_mid"
        elif abs(cents_away(ol if long else oh, long) - stop) < 0.005:
            rule["stop_rule"] = "or_low" if long else "or_high"
    if rule["stop_rule"] != "pct":
        del rule["stop_pct"]
    if trigger.get("min_volume_x"):
        rule["min_volume_x"] = trigger["min_volume_x"]
    return rule, ""


# --- the verdict -------------------------------------------------------------------------------

def _until12(mc):
    t = mc.get("until") or "16:00"
    if t == "24:00":
        return "the end of the UTC day"
    return clock12(int(t[:2]) * 60 + int(t[3:]))


def lean(mc):
    """(gap, share, break_even): the target's share of the replays that hit one side, minus
    the share that breaks even at the target's R. None when nothing hit a side."""
    pt, ps = mc["p_target"], mc["p_stop"]
    if pt + ps <= 0:
        return None
    r = mc.get("r_at_target") or 1.0
    share, even = pt / (pt + ps), 1.0 / (1.0 + r)
    return share - even, share, even


def verdict(mc):
    """One line from the numbers: under 5 points from break-even "Close to a coin flip" (1R)
    or "Close to break-even"; 5 to 15 "Leans toward"; 15 or more "Strongly toward"."""
    pt, ps = mc["p_target"], mc["p_stop"]
    lv = lean(mc)
    if lv is None:
        return "No replay reached the target or the stop by %s: the price at %s decides every one." % (
            _until12(mc), _until12(mc))
    d, share, even = lv
    r = mc.get("r_at_target") or 1.0
    one_r = abs(r - 1.0) < 0.005
    if abs(d) < COIN_FLIP:
        head = "Close to a coin flip" if one_r else "Close to break-even"
    elif abs(d) < STRONG:
        head = "Leans toward the target" if d > 0 else "Leans toward the stop"
    else:
        head = "Strongly toward the target" if d > 0 else "Strongly toward the stop"
    odds = "target first %.1f %% vs stop first %.1f %%" % (100 * pt, 100 * ps)
    if one_r:
        return "%s: %s." % (head, odds)
    return ("%s: at %gR the target has to come first in %.0f %% of the replays that hit one side; "
            "it did in %.0f %% (%s)." % (head, round(r, 2), 100 * even, 100 * share, odds))


def verdict_notes(mc):
    """The lines right below the verdict, so nothing reads as one-sided."""
    notes = []
    pn = mc.get("p_neither", 0)
    if pn > MANY_NEITHER and lean(mc) is not None:
        notes.append("%.1f %% of the replays hit neither by %s; the price at %s decides those."
                     % (100 * pn, _until12(mc), _until12(mc)))
    lv = lean(mc)
    avg = mc.get("avg_R")
    if lv and abs(lv[0]) >= COIN_FLIP and avg is not None and avg != 0 and (avg > 0) != (lv[0] > 0):
        notes.append("Average R is %+.3f all the same: the replays that hit neither pull it the other way." % avg)
    return notes


# --- one run on your tape ----------------------------------------------------------------------

def options(body) -> dict:
    """POST /timemachine's body {entry?, at?, replays?, seed?}; entries.Invalid with the reason."""
    if not isinstance(body, dict):
        raise entries.Invalid("The body is a JSON object.")
    extra = sorted(set(body) - {"entry", "at", "replays", "seed"})
    if extra:
        raise entries.Invalid(f"Unknown field {extra[0]!r}: entry, at, replays and seed only.")

    def whole(k, lo, hi, default):
        v = body.get(k, default)
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            raise entries.Invalid(f"{k} is a whole number from {lo:,} to {hi:,}.")
        return v
    entry = body.get("entry")
    if entry is not None and (isinstance(entry, bool) or not isinstance(entry, (int, float))
                              or not 0 < entry < math.inf):
        raise entries.Invalid("entry is a price above 0.")
    at = body.get("at")
    if at is not None and not isinstance(at, str):
        raise entries.Invalid("at is the entry bar's close, like 2026-10-19T10:15.")
    if (entry is None) != (at is None):
        raise entries.Invalid("Give entry and at together, or neither to use the fired trigger.")
    return {"entry": entry and float(entry), "at": at,
            "replays": whole("replays", 1, MAX_REPLAYS, 10000),
            "seed": whole("seed", 0, 2**31 - 1, 19)}


def _at(text: str, crypto: bool) -> datetime:
    """The owner's entry time: ISO, a time without an offset read as New York (UTC for crypto)."""
    try:
        t = datetime.fromisoformat(text.strip())
    except ValueError:
        raise Refused(f"at is the entry bar's close, like 2026-10-19T10:15, not {text[:40]!r}") from None
    return (t if t.tzinfo else t.replace(tzinfo=UTC if crypto else NEW_YORK)).astimezone(UTC)


def fired(journal, plan: dict) -> dict | None:
    """The latest fire of the plan's current trigger block, as journalled by triggers.watch."""
    said = [r for r in triggers._said(journal, plan) if r["status"] == "fired"] if plan.get(
        "trigger") else []
    return max(said, key=lambda r: r["at"]) if said else None


def entry_slots(rules: dict | None, day) -> tuple[int, int]:
    """(first, last) slots of a full New York session whose close is inside the desk's entry
    window (rules.yaml desk: no_entries_before, no_entries_after), as triggers.evaluate."""
    rules = rules or {}
    try:
        before, after = (triggers._hhmm(rules.get(k) or triggers.WINDOW[k], k)
                         for k in ("no_entries_before", "no_entries_after"))
    except ValueError as e:
        raise Refused(str(e)) from None
    open_ = datetime.combine(day, triggers.OPEN, NEW_YORK)
    cutoff = triggers._moved(day, after, datetime.combine(day, triggers.CLOSE, NEW_YORK))
    first = -(-(datetime.combine(day, before, NEW_YORK) - open_) // STEP) - 1
    return first, (cutoff - open_) // STEP - 1


def replay(data_dir: Path, plan: dict, now: datetime, entry: float, at: datetime,
           replays: int = 10000, seed: int = 19, window: int = 2,
           rules: dict | None = None) -> tuple[dict, list]:
    """(the run's document, the bars it used: [("pool" or "entry", day, [bars])], the pool
    sessions and the entry bar). rules is rules.yaml's desk block (the history's entry
    window). Refused with the reason when it can't run."""
    sym, side = plan["symbol"], plan["side"]
    long = side == "LONG"
    stop, target = plan["stop"], plan["target"]
    if target is None:
        raise Refused("the plan needs a target to replay")
    if not ((stop < entry < target) if long else (target < entry < stop)):
        raise Refused(f"a {side} needs the stop {'under' if long else 'over'} the entry and the "
                      f"target {'over' if long else 'under'} it (stop {stop:g}, entry {entry:g},"
                      f" target {target:g})")
    coin = entries.crypto(sym)
    start = at - STEP  # the entry bar
    if coin:
        day = start.date()
        open_ = datetime.combine(day, time(), UTC)
        end, slots, zone = open_ + timedelta(days=1), DAY_BARS, UTC
    else:
        day = start.astimezone(NEW_YORK).date()
        hours = regular_hours(day)
        if hours is None:
            raise Refused(f"the market was closed on {day}")
        open_, end = hours
        if plan.get("flat_by"):
            end = min(end, triggers.flat_at(plan["flat_by"], day))
        slots, zone = SESSION_BARS, NEW_YORK
    local = at.astimezone(zone)
    if (at - open_) % STEP or not open_ < at <= open_ + slots * STEP:
        raise Refused(f"the entry time {local:%H:%M} is not the close of a 5-minute bar in the "
                      "session: use the bar's close, like 10:15")
    k = (at - open_) // STEP - 1
    last = (end - open_) // STEP - 1
    until = "24:00" if coin and end == open_ + timedelta(days=1) else f"{end.astimezone(zone):%H:%M}"
    if last <= k:
        raise Refused(f"nothing to replay after the {local:%H:%M} entry: the replay ends at {until}")
    bars = intraday.bars_until(data_dir, sym, "5m", min(at, now), crypto=coin,
                               since=open_ - (timedelta(days=POOL + 1) if coin else LOOKBACK))
    sessions = intraday.split_sessions(bars, coin)
    today = {(datetime.fromisoformat(b["start"]) - open_) // STEP: b
             for s in sessions if s["day"] == day.isoformat() for b in s["bars"]}
    if k not in today:
        have = [b for i, b in sorted(today.items()) if i < k]
        why = (f"the tape stops at the {datetime.fromisoformat(have[-1]['start']).astimezone(zone):%H:%M}"
               " bar" if have else "no bars for that day on your tape")
        raise Refused(f"the entry is not in the data: no 5-minute bar closing at {local:%H:%M} on "
                      f"{day} for {sym} ({why})")
    past = [s for s in sessions if s["day"] < day.isoformat()]
    full = [(s["day"], s["bars"]) for s in past if s["full"] and s["slots"] == slots][-POOL:]
    if len(full) < MIN_SESSIONS:
        raise Refused(f"the Time Machine needs {MIN_SESSIONS} full sessions of your own recorded "
                      f"bars; you have {len(full)} for {sym} before {day}")
    mc = simulate(build_pool(full, slots), entry, stop, target, k, last, replays, seed, window, side)
    del mc["sample_paths"]
    mc.update(until=until, pool_sessions=len(full), pool_from=full[0][0], pool_to=full[-1][0],
              band_times=[(open_ + STEP * (j + 1)).isoformat() for j in range(k, last + 1)])
    trigger = json.loads(plan["trigger"]) if plan.get("trigger") else None
    rule, why = history_rule(trigger, today, entry, stop, target, long)
    if rule:
        history = history_replay(full, rule, last, side, entry_slots(rules, day))
    else:
        history = {"sessions": len(full), "triggered": 0, "rule": None, "trades": [], "note": why}
    srcs = sorted({b["src"] for _, D in full for b in D})
    doc = {"symbol": sym, "side": side, "entry": entry, "at": at.isoformat(),
           "until": end.astimezone(UTC).isoformat(), "stop": stop, "target": target,
           "mc": mc, "history": history, "verdict": verdict(mc), "notes": verdict_notes(mc),
           "sessions": {"n": len(full), "from": full[0][0], "to": full[-1][0],
                        "last_asof": full[-1][1][-1]["asof"], "srcs": srcs,
                        "left_out": [s["day"] for s in past if s["day"] > full[0][0]
                                     and (not s["full"] or s["slots"] != slots)]}}
    used = [("pool", d, D) for d, D in full]
    return doc, used + [("entry", day.isoformat(), [today[k]])]


def _session_input(src: str, day: str, bars: list, stamp: str) -> dict:
    """A pool session as a point-in-time input: its day, tape refs and a hash of the bars used,
    not every bar."""
    ohlc = json.dumps([[b["o"], b["h"], b["l"], b["c"]] for b in bars], separators=(",", ":"))
    return {"source": f"{src} 5m session", "fetched_at": stamp, "as_of": bars[-1]["asof"],
            "payload": {"day": day, "bars": len(bars), "first_ref": bars[0]["ref"],
                        "last_ref": bars[-1]["ref"],
                        "sha256": hashlib.sha256(ohlc.encode("utf-8")).hexdigest()}}


def _scored(journal, plan: dict, at: str) -> bool:
    """Whether an earlier run of this plan version and entry time already carries a forecast."""
    for (reasoning,) in journal.db.execute(
            "SELECT reasoning FROM calls WHERE kind = 'timemachine' AND subject = ?"
            " AND prob_pct IS NOT NULL", (plan["symbol"],)):
        r = json.loads(reasoning)
        if (r.get("plan"), r.get("version"), r.get("at")) == (plan["id"], plan["version"], at):
            return True
    return False


def record(journal, data_dir: Path, plan: dict, opts: dict, now: datetime) -> int:
    """Run the plan and journal one 'timemachine' call on its symbol: verdict the lean line,
    prob_pct the target-first share of the replays that hit a side (reasoning's prob_event;
    None after until, or when this plan version and entry time already has one), the inputs
    the plan, the desk rules, the entry bar and the pool sessions. A refusal is journalled too
    ("refused")."""
    stamp = now.astimezone(UTC).isoformat()
    rules = desk._desk_rules(Path(data_dir))
    inputs = [{"source": "plan", "fetched_at": stamp, "as_of": plan["written_ts"], "payload": plan},
              {"source": "rules.yaml", "fetched_at": stamp, "as_of": stamp, "payload": rules}]
    reasoning = {"plan": plan["id"], "version": plan["version"], "seed": opts["seed"],
                 "replays": opts["replays"], "window": 2}
    verdict_, prob = "refused", None
    try:
        crypto = entries.crypto(plan["symbol"])
        if opts["at"] is not None:
            entry, at, origin = opts["entry"], _at(opts["at"], crypto), "you"
        else:
            hit = fired(journal, plan)
            if not hit:
                raise Refused("the plan's trigger has not fired: give the entry and its time")
            if json.loads(plan["trigger"])["interval"] != "5m":
                raise Refused("the Time Machine replays 5-minute bars and this trigger watches "
                              "1-minute bars: give the entry and its 5-minute bar's close")
            entry, at, origin = hit["price"], datetime.fromisoformat(hit["at"]), "trigger"
        reasoning.update(entry=entry, at=at.isoformat(), origin=origin)
        doc, used = replay(data_dir, plan, now, entry, at, opts["replays"], opts["seed"],
                           rules=rules)
        for src, day, bars in used:
            if src == "entry":
                inputs.append({"source": f"{bars[0]['src']} 5m bar", "fetched_at": stamp,
                               "as_of": bars[0]["asof"], "payload": bars[0]})
                continue
            for name in dict.fromkeys(b["src"] for b in bars):
                inputs.append(_session_input(name, day, [b for b in bars if b["src"] == name],
                                             stamp))
        c = doc["mc"]["counts"]
        prob = round(100 * c["target"] / (c["target"] + c["stop"]), 2) if c["target"] + c[
            "stop"] else None
        if prob is not None and (now >= datetime.fromisoformat(doc["until"]) or _scored(
                journal, plan, reasoning["at"])):
            prob = None  # one forecast an entry, stated before its outcome could be known
        verdict_ = doc["verdict"]
        reasoning.update(status="ok", counts=c, **doc)
        reasoning["prob_event"] = {"what": "target before stop of replays that hit one",
                                   "stop_first_in_bar": True, "until": doc["until"]}
    except Refused as e:
        reasoning.update(status="refused", refusal=str(e))
    return journal.record_call("timemachine", plan["symbol"], verdict_,
                               json.dumps(reasoning, ensure_ascii=False), inputs, [],
                               prob_pct=prob)


# --- scoring a forecast once its until has passed -----------------------------------------------

def actual(bars: list, at: datetime, until: datetime, side: str, stop: float,
           target: float, stated: datetime | None = None) -> str | None:
    """What the tape did after the entry bar: "target" or "stop" (whichever first, the stop
    first inside one bar, as simulate()), "neither" by until, or None while unknown (until not
    passed on the bars given, or a missing bar before either side was hit). "hindsight" when
    the bar that hit a side had closed by stated (the forecast's journal time): its outcome
    was known when it was made. bars: 5-minute bars oldest first, as intraday.bars_until;
    those outside (at, until] are skipped."""
    long = side == "LONG"
    want = at
    for b in bars:
        start = datetime.fromisoformat(b["start"])
        if start < at or datetime.fromisoformat(b["asof"]) > until:
            continue
        if start != want:
            return None  # a gap: what happened in it is not on the tape
        hit = "stop" if ((b["l"] <= stop) if long else (b["h"] >= stop)) else "target" if (
            (b["h"] >= target) if long else (b["l"] <= target)) else None
        if hit:
            known = stated is not None and datetime.fromisoformat(b["asof"]) <= stated
            return "hindsight" if known else hit
        want = start + STEP
    return "neither" if want >= until else None


def brier(pairs: list) -> float | None:
    """mean((p - y)^2) over (prob_pct, target first) pairs; None with none."""
    return statistics.fmean((p / 100 - y) ** 2 for p, y in pairs) if pairs else None
