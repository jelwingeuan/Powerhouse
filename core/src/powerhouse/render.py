"""Today's render model: the final strings every surface shows, computed here once.

today(data_dir, now, prices) reads the journal (the latest posture call, live plans and
their latest rule checks), the outbox (needs you: unacked P0, P1 for as long as the router
may still send it, and failed gates; a watchdog blind P0 only logs its episode, as the blind
banner and tray say it while it lasts), the watchdog's state/feeds.json, MODE and each plan
symbol's last price. A price past its stale limit becomes "stale 41s" with no value, never
a frozen number, and a blind feed blanks its plans' prices while their market is open; once
it's shut, the last price shows with its time ("close · Fri"). Closest to trigger is sorted by
distance to the entry zone, never by confidence. "watch" holds up to WATCH names of the
watchlist not already there, with the change from the previous close; "setup" what is set up
and the next step, read from state files only. Vendor and rules.yaml names are mapped to
labels, rule wording like "trades" becomes "entries", and upstream text with a banned
word left is withheld. From 16:15 ET (13:15 on half days) the end-of-day sheet is a needs
you row, with the sheet's questions, until it is answered in the app (entries.py). "next" is
what to do now, best first, each {"id", "text"}: the app shows the first one it can. "flyout"
holds the menu-bar panel's and tray flyout's rows.
"""

import json
import re
import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

from powerhouse import collectors, entries
from powerhouse.bars import _session_day
from powerhouse.clock import (HONG_KONG, MARKET, NEW_YORK, add_trading_days, regular_hours,
                              session_state)
from powerhouse.collectors.moomoo_history import DAILY, NEEDS
from powerhouse.feeds import load_feeds
from powerhouse.mode import read_mode
from powerhouse.outcomes import NO_PRICE, QUOTE_DAYS, _closes, _norm
from powerhouse.posture import NOT_ENOUGH
from powerhouse.router import P1_EXPIRE, age
from powerhouse.watchers import LABEL as FEED_LABEL
from powerhouse.watchers import EQUITY, PRICE

NOT_ADVICE = "Analysis and education, not financial advice."
LABEL = {**FEED_LABEL, "fred": "FRED", "fmp": "FMP", "monty": "Monty CSVs"}
CRYPTO = ("coinbase", "kraken")
LIVE = ("moomoo", "finnhub")  # a US price: moomoo while it's fresh, Finnhub as the backup
WATCH = 12
CONFIRMED_S = 900  # OpenD's word that a last trade still stands counts this long after it
AT_CLOSE = timedelta(minutes=5)  # a last trade this near the close is the close
OPEND_FRESH = timedelta(minutes=15)  # an older state/moomoo_quota.json says nothing
STALE_S = {"us": 60, "crypto": 30}  # a price's limit (UI spec): US regular hours, crypto
SINCE = timedelta(hours=24)
MIN_N = 30  # scored posture calls at a level before its hold rate shows
FEW = "too few calls yet"
ALLOWED = "new entries allowed"
VERDICT = {ALLOWED: "New entries allowed.", "cash priority": "Cash priority."}
PAUSE = {"PAUSE_ALERTS": "alerts", "PAUSE_LLM": "AI"}
UNKNOWN = "earnings date unknown"
GATES = ("sizing", "drawdown", "earnings", "discipline")  # the first failure shown
REASON = {"set account_size and risk_pct in rules.yaml": "set 1R in Settings",
          "set account_size in rules.yaml": "set account size in Settings",
          "market_regime recommendation is CASH_PRIORITY": "the market check says cash priority",
          "market_regime artifact not provided": "today's market check isn't in yet"}
BANNED = re.compile(r"(?i)buy|sell|trade|send|execute|place")
WORDING = ((re.compile(r"(?i)\bpre-trade[- ]"), ""), (re.compile(r"(?i)\btrades\b"), "entries"),
           (re.compile(r"(?i)\btrade\b"), "entry"))  # mapped first, then withheld if still banned


def _say(text: str) -> str:
    for pattern, label in WORDING:
        text = pattern.sub(label, text)
    return "(withheld)" if BANNED.search(text) else text


def _ts(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _int(pattern: str, text: str | None) -> int | None:
    m = re.search(pattern, text or "")
    return int(m[1]) if m else None


def _rows(path: Path, sql: str, args=()) -> list:
    """Rows from a database that exists; rendering never creates or migrates one."""
    if not path.exists():
        return []
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        return db.execute(sql, args).fetchall()
    except sqlite3.OperationalError:  # a table not there yet: nothing to show
        return []
    finally:
        db.close()


def _prefer(old, new) -> bool:
    """Whether the tick `new` replaces `old`: the one place the live price order is decided.
    Between the two US sources moomoo wins until its price is STALE_S older than Finnhub's,
    and again as soon as it isn't. Otherwise the newer tick wins."""
    if old is None:
        return True
    gap = (_ts(new[1]) - _ts(old[1])).total_seconds()
    if {old[2], new[2]} == set(LIVE):
        return gap > STALE_S["us"] if old[2] == LIVE[0] else gap >= -STALE_S["us"]
    return gap >= 0


class Prices(dict):
    """A tape listener: {SYMBOL: (price, source_ts, source)} of each last tick, so Today
    never rescans the tape. Equities count their market's regular session only, as quotes
    do, in _prefer's order."""

    def __call__(self, rec: dict) -> None:
        source = rec["source"]
        field, ts = PRICE.get((source, rec["feed"])), rec["source_ts"]
        if not field or not rec["symbol"] or not ts:
            return
        symbol = _norm(rec["symbol"])
        tick = (float(rec["payload"][field]), ts, source)
        if source in EQUITY and (_session_day(symbol, _ts(ts).astimezone(UTC)) is None
                                 or not _prefer(self.get(symbol), tick)):
            return
        self[symbol] = tick


def _snapshots(data: Path) -> dict:
    """The moomoo collector's cache/moomoo/last.json: {refused, rows}."""
    try:
        doc = json.loads((data / "cache" / "moomoo" / "last.json").read_bytes())
        return {"refused": list(doc["refused"]), "rows": dict(doc["rows"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"refused": [], "rows": {}}


def _tick(data: Path, symbol: str, now: datetime, prices: dict | None):
    """The symbol's last tick from `prices`, else the tape (once), in _prefer's order."""
    if prices is not None and symbol in prices:
        return prices[symbol]
    best = None
    day = now.astimezone(UTC).date()
    for back in range(QUOTE_DAYS + 1):
        for (source, feed), field in PRICE.items():
            path = data / "tape" / source / f"{day - timedelta(days=back)}.jsonl"
            hit = _closes(path, feed, field, source in EQUITY,
                          (symbol, symbol.replace("-", "/"))).get(symbol)
            if hit and hit[1] and _prefer(best, (*hit, source)):
                best = (*hit, source)
        if best:
            break
    if prices is not None:
        prices[symbol] = best  # from now on the listener keeps it
    return best


def _latest(tick, row: dict | None):
    """The tick, or moomoo's last snapshot of the symbol when _prefer takes that: (price, ts,
    source, seen). seen is when OpenD last gave it, changed or not; it comes at any hour."""
    snap = row and (row["price"], row["ts"], "moomoo", row["seen"])
    return snap if snap and _prefer(tick, snap) else tick


def _px(v: float) -> str:
    return f"{v:,.2f}" if abs(v) >= 1 else f"{v:.6f}".rstrip("0")


def _session(asset: str, ts: datetime) -> tuple[date, datetime]:
    """(day, close) of the regular session an equity price at ts belongs to: the last one that
    had opened. Before the open and after the close, a last price is that session's."""
    market = MARKET[asset]
    day = ts.astimezone(HONG_KONG if asset == "hk_equity" else NEW_YORK).date()
    hours = regular_hours(day, market)
    while not hours or ts < hours[0]:
        day -= timedelta(days=1)
        hours = regular_hours(day, market)
    return day, hours[1]


def _price(tick, feeds: tuple, status: dict, asset: str, now: datetime) -> dict:
    """asset: "crypto", "us_equity" or "hk_equity", whose session the price follows."""
    watched = [f for f in feeds if f in status]
    shut = asset != "crypto" and session_state(asset, now) != "regular"
    blind = bool(watched) and all(status[f]["blind"] for f in watched) and not (shut and tick)
    none = "no price yet" if any(status[f].get("starting") for f in watched) else NO_PRICE
    out = {"value": None, "text": "feed blind" if blind else none,
           "source": LABEL[tick[2] if tick else (watched or feeds)[0]],
           "age": "" if blind else "never", "ring": 1.0, "stale": False, "blind": blind}
    if tick is None or blind:  # blind: the timing fields go blank
        return out
    value, ts = tick[0], _ts(tick[1])
    seen = _ts(tick[3]) if len(tick) > 3 else ts
    age_s = (now - ts).total_seconds()
    out["age"] = age(age_s)
    if shut:
        day, close = _session(asset, ts)
        said = f"{day:%a}" if (now.date() - day).days < 7 else f"{day.day} {day:%b}"
        at = ts.astimezone(HONG_KONG if asset == "hk_equity" else NEW_YORK)
        when = "close" if max(ts, seen) >= close - AT_CLOSE else f"last {at:%H:%M}"
        return {**out, "value": value, "text": _px(value), "age": f"{when} · {said}", "ring": 0.0}
    limit = STALE_S["crypto" if asset == "crypto" else "us"]
    waited = (now - seen).total_seconds()
    if waited > limit or age_s > max(limit, CONFIRMED_S if seen > ts else 0):
        return {**out, "text": f"stale {age(age_s)}", "stale": True}
    return {**out, "value": value, "text": _px(value), "ring": round(max(0.0, waited) / limit, 3)}


def _change(tick, row: dict | None, price: dict, asset: str, now: datetime) -> dict | None:
    """The price against moomoo's previous close, or None when that isn't known for the
    price's own session, or may already be the price itself (before the open)."""
    prev, value = (row or {}).get("prev_close"), price["value"]
    if value is None or asset == "crypto" or not isinstance(prev, (int, float)) or prev <= 0 or (
            _session(asset, _ts(tick[1])) != _session(asset, _ts(row["ts"]))) or (
            value == prev and session_state(asset, now) != "regular"):
        return None
    pct = round((value / prev - 1) * 100, 2) + 0.0
    return {"value": pct, "text": f"{pct:+.2f}%".replace("-", "−") if pct else "0.00%",
            "of": "previous close"}


def _rail(side: str, stop: float, lo: float, hi: float, target: float | None,
          price: float | None) -> dict:
    """Rail positions, 0 at the stop and 1 at the target, for LONG and SHORT alike. With no
    target the rail ends one stop distance past the zone's far edge."""
    far = hi if side == "LONG" else lo
    span = ((target if target is not None else 2 * far - stop) - stop) or 1.0

    def at(x: float) -> float:
        return round(min(1.0, max(0.0, (x - stop) / span)), 4)

    a, b = at(lo), at(hi)
    return {"pos": None if price is None else at(price), "entry_lo": min(a, b),
            "entry_hi": max(a, b)}


def _verdict(journal: Path, now: datetime) -> dict:
    out = {"text": NOT_ENOUGH, "rule": None, "record": FEW, "change": None, "inputs": None,
           "age": None}
    last = _rows(journal, "SELECT ts, verdict, reasoning FROM calls WHERE kind = 'posture'"
                          " ORDER BY id DESC LIMIT 1")
    if not last:
        return out
    ts, verdict, why = last[0]
    m = re.search(r"\d+ of \d+ inputs", why or "")
    out["inputs"] = m and m[0]
    out["age"] = age((now - _ts(ts)).total_seconds())  # a call that stopped coming shows it
    if verdict not in VERDICT:
        return out
    ceiling, band = _int(r"ceiling (\d+)%", why), _int(r"band (\d+)", why)
    change = f"Net exposure up to {ceiling}%"
    day = datetime.combine(_ts(ts).astimezone(NEW_YORK).date(), time(), NEW_YORK)
    prev = _rows(journal, "SELECT ts, verdict, reasoning FROM calls WHERE kind = 'posture'"
                 " AND ts < ? ORDER BY id DESC LIMIT 1", (day.astimezone(UTC).isoformat(),))
    if prev:
        pts, pverdict, pwhy = prev[0]
        pceiling = _int(r"ceiling (\d+)%", pwhy)
        if (pverdict, pceiling) == (verdict, ceiling):
            change += " · unchanged"
        else:
            was = f"{pceiling}%" if pverdict == verdict else (
                pverdict if pverdict in VERDICT else "not enough data")
            d = _ts(pts).astimezone(NEW_YORK)
            change += f" · was {was} until {d:%a} {d.day} {d:%b}"
    return {**out, "text": VERDICT[verdict], "rule": "by your posture rule",
            "record": _record(journal, verdict, band), "change": change}


def _record(journal: Path, verdict: str, band: int | None) -> str:
    """Held if SPY's +5 close is on the verdict's side of the call's price, same band."""
    held = n = 0
    for why, close, payload in _rows(
            journal, "SELECT c.reasoning, o.value, i.payload_json FROM calls c"
            " JOIN outcomes o ON o.call_id = c.id AND o.horizon = 5 AND o.value IS NOT NULL"
            " JOIN inputs i ON i.snapshot_id = c.snapshot_id AND i.source LIKE '%quote'"
            " WHERE c.kind = 'posture' AND c.verdict = ?", (verdict,)):
        price = json.loads(payload).get("price")
        if price is None or _int(r"band (\d+)", why) != band:
            continue
        n += 1
        held += close >= price if verdict == ALLOWED else close < price
    return f"held {round(100 * held / n)}% at this level, n {n}" if n >= MIN_N else FEW


def _alerts(data: Path, now: datetime) -> tuple[list, list, list]:
    """(needs you, since you last looked, open P0 rows) from the outbox."""
    needs, since, p0 = [], [], []
    rated = {r["outbox_id"]: r["rating"] for r in _rows(
        data / "state" / "journal.db", "SELECT outbox_id, rating FROM alert_ratings ORDER BY id")}
    for r in _rows(data / "state" / "state.db",
                   "SELECT * FROM outbox WHERE status != 'suppressed' AND (created_ts >= ?"
                   " OR (priority = 'P0' AND status != 'acked' AND kind IS NOT 'blind'))"
                   " ORDER BY id DESC",
                   ((now - SINCE).astimezone(UTC).isoformat(),)):
        lines = r["text"].splitlines()
        blind = re.fullmatch(r"WATCHER BLIND: (\S+), (.*)", lines[0])
        if blind:
            text, source = f"Blind · {LABEL.get(blind[1], blind[1])} · {blind[2]}", "watchdog"
        else:
            text = _say(lines[0])
            source = _say(lines[2].rsplit(" · ", 1)[0]) if len(lines) > 2 else "Powerhouse"
        created = _ts(r["created_ts"])
        when = age((now - created).total_seconds())
        p, item = r["priority"], f"alert:{r['id']}"
        # A P1 or P2 alert carries your latest rating (null: not rated yet) for Useful/Noise.
        rating = {"rating": rated.get(r["id"])} if p in ("P1", "P2") and not blind else {}
        # A blind P0 is never pinned: no ack clears it on the $0 stack, and the banner and
        # tray say the blindness for exactly as long as it lasts.
        if r["status"] != "acked" and r["kind"] != "blind" and (
                p == "P0" or p == "P1" and now - created < P1_EXPIRE):
            needs.append({"id": item, "glyph": "◉" if p == "P0" else "!", "text": text,
                          "source": source, "age": when, "row": f"J-{r['id']}", "ack": True, **rating})
            if p == "P0":
                p0.append((r, text))
        else:
            since.append({"id": item, "text": f"{text} · {source} · {when}", **rating})
    needs.sort(key=lambda n: n["glyph"] != "◉")  # P0 first; newest first within each
    return needs, since, p0


def failed(gates: list[dict]) -> list[str]:
    """What each gate a rule check failed says, in GATES order: "earnings gate · date unknown"."""
    bad = sorted((g for g in gates if not g["ok"]),
                 key=lambda g: GATES.index(g["gate"]) if g["gate"] in GATES else len(GATES))
    return [f"{g['gate']} gate · {_say(REASON.get(g['reason'], g['reason']).replace('_', ' '))}"
            for g in bad]


def _gates(journal: Path, plans: list[dict], now: datetime) -> list[dict]:
    """One row per live plan whose latest rule check failed a gate."""
    want, found = {p["id"]: p for p in plans}, {}
    for r in _rows(journal, "SELECT id, ts, reasoning FROM calls WHERE kind = 'rule_check'"
                            " ORDER BY id DESC"):
        if len(found) == len(want):
            break
        try:
            body = json.loads(r["reasoning"])
            plan = body.get("plan")
        except (ValueError, AttributeError):  # not a rule check's JSON: never this one
            continue
        if plan in want:
            found.setdefault(plan, (r, body))
    out = []
    for pid, (r, body) in sorted(found.items()):
        bad = failed(body["gates"])
        if not bad:
            continue
        more = f" · +{len(bad) - 1} more" if len(bad) > 1 else ""
        # Reads "!", as in /plan.
        unknown = all(g["ok"] or g["reason"] == UNKNOWN for g in body["gates"])
        out.append({
            "id": f"gate:{pid}", "glyph": "!" if unknown else "✕",
            "text": f"{want[pid]['symbol']} · {pid} · {bad[0]}{more}",
            "source": "rule check", "age": age((now - _ts(r["ts"])).total_seconds()),
            "row": f"J-{r['id']}", "ack": False, "failed": bad,
        })
    return out


@lru_cache
def _pairs() -> frozenset:
    feeds = load_feeds()
    return frozenset(s.replace("/", "-") for n in CRYPTO for s in feeds[n].get("symbols") or [])


def _asset(symbol: str) -> tuple[str, tuple]:
    """(asset class, its price sources): HK names are moomoo only, on the HKEX session."""
    if symbol in _pairs():
        return "crypto", CRYPTO
    return ("hk_equity", LIVE[:1]) if symbol.startswith("HK.") else ("us_equity", LIVE)


def _closest(data: Path, plans: list[dict], status: dict, now: datetime, prices,
             kept: dict) -> list:
    rows = []
    for p in plans:
        symbol = _norm(p["symbol"])
        asset, sources = _asset(symbol)
        tick = _latest(_tick(data, symbol, now, prices), kept.get(symbol))
        price = _price(tick, sources, status, asset, now)
        v, lo, hi = price["value"], p["entry_lo"], p["entry_hi"]
        gap = max(lo - v, v - hi, 0.0) / v if v else None
        rows.append(((gap is None, gap or 0.0, p["id"]), {
            "plan_id": p["id"], "symbol": p["symbol"], "side": p["side"], "stop": p["stop"],
            "entry": hi if p["side"] == "LONG" else lo, "target": p["target"],
            "zone": {"lo": lo, "hi": hi}, "price": price,
            "rail": _rail(p["side"], p["stop"], lo, hi, p["target"], v),
        }))
    return [row for _, row in sorted(rows, key=lambda r: r[0])]


def _watch(names: list[str], closest: list, status: dict, now: datetime, prices,
           kept: dict) -> list:
    """The first WATCH watchlist names not in closest, in the list's order. Never from the
    tape: a scan for each name would take too long."""
    near = {_norm(c["symbol"]) for c in closest}
    out = []
    for symbol in [s for s in names if s not in near][:WATCH]:
        asset, sources = _asset(symbol)
        row = kept.get(symbol)
        tick = _latest((prices or {}).get(symbol), row)
        price = _price(tick, sources, status, asset, now)
        name = (row or {}).get("name") or ""
        out.append({"symbol": symbol, "name": "" if BANNED.search(name) else name,
                    "price": price, "change": _change(tick, row, price, asset, now)})
    return out


def _lists(data: Path, names: list[str]) -> str:
    """Which of the owner's moomoo lists the followed names come from."""
    groups = collectors.moomoo_list(data, "groups") or []
    if len(groups) < 2:  # moomoo's own list of everything, or the only one
        return "your moomoo watchlist."
    used = [g["name"] for g in groups
            if {r["symbol"] for r in g["symbols"] or []} & set(names)]
    said = [n for n in used if not BANNED.search(n)][:3]
    rest, unread = len(used) - len(said), sum(g["symbols"] is None for g in groups)
    return (f"your moomoo lists {', '.join(said)}{f' and {rest} more' * (rest > 0)}." if said
            else f"{len(used)} of your moomoo lists.") + f" {unread} not read yet." * (unread > 0)


def _setup(data: Path, journal: Path, status: dict, ready: bool, names: list[str],
           whose: str | None, refused: list[str], now: datetime) -> dict:
    """What is set up and the one thing to do for each part that isn't, from what the core's
    own files say (whether the service runs is the app's to know)."""
    feed, opend, spent = status.get("moomoo"), None, False
    try:
        doc = json.loads((data / "state" / "moomoo_quota.json").read_bytes())
        if feed and now - _ts(doc["ts"]) <= OPEND_FRESH:
            opend, spent = doc["opend"], (doc.get("history") or {}).get("left") == 0
    except (OSError, ValueError, KeyError, TypeError):
        pass
    steps = []

    def step(name: str, state: str, text: str, action: str | None = None) -> None:
        steps.append({"id": name, "state": state, "text": text, "action": action})

    if feed:
        step("allowed", "done", "Powerhouse may read moomoo quotes.")
    else:
        step("allowed", "todo", "Powerhouse isn't allowed to read moomoo quotes yet.",
             "Allow moomoo quotes.")
    if opend == "up":
        step("opend", "done", "OpenD is open and signed in.")
    elif opend == "logged_out":
        step("opend", "todo", "OpenD is open but signed out.", "Sign in to OpenD.")
    elif feed and not opend:
        step("opend", "working", "Looking for OpenD.")
    else:
        step("opend", "todo", "OpenD isn't open." if feed else "OpenD brings moomoo's quotes.",
             "Open OpenD and sign in.")
    up = opend == "up"
    if up and feed["last_tick"] and not feed["blind"] and not feed.get("starting"):
        step("quotes", "done", "moomoo prices are coming in." + (
            f" This account has no {' or '.join(refused)} prices." if refused else ""))
    elif up and feed["blind"]:
        fix = feed.get("fix") or "open OpenD and sign in"
        step("quotes", "todo", "moomoo prices stopped.", f"{fix[0].upper()}{fix[1:]}.")
    else:
        step("quotes", "working" if up else "todo", "Waiting for the first prices." if up else
             "Prices start once OpenD is signed in.")
    funds = {s for need in NEEDS.values() for s in need}
    n, m = sum((data / DAILY / f"{s}.json").exists() for s in funds), len(funds)
    step("history", "done" if n == m else "working" if up else "todo",
         f"Daily history loaded: {n} of {m} market funds." + (
             " OpenD's 7-day history allowance is used up, so the rest come as it frees up."
             if spent and n < m else "") if n or up else
         "Daily history loads once OpenD is signed in.")
    step("posture", "done" if ready else "working" if up else "todo",
         "Market posture is ready." if ready else "Market posture comes after the daily history.")
    if names:
        mine = whose == collectors.OWN
        total = len(names) if mine else len(collectors.moomoo_list(data) or names)
        some = f"the first {len(names)} of {total}" if total > len(names) else str(total)
        step("watchlist", "done", f"Following {some} name{'s' * (total != 1)} from "
             + ("watchlist.yaml." if mine else _lists(data, names)))
    elif up and collectors.moomoo_list(data) is None:
        step("watchlist", "working", "Reading your moomoo watchlist.")
    else:
        step("watchlist", "todo", "Your watchlist is empty.", "Add stocks to it in moomoo.")
    if _rows(journal, "SELECT 1 FROM plans LIMIT 1"):
        step("plan", "done", "Your first plan is written.")
    else:
        step("plan", "todo", "No plan yet. Its levels are yours to write.",
             "Write your first plan.")
    return {"done": all(s["state"] == "done" for s in steps), "steps": steps}


def _feeds(data: Path, now: datetime) -> tuple[dict, float | None]:
    """state/feeds.json's feeds and how long ago the watchdog wrote it (None: never)."""
    try:
        doc = json.loads((data / "state" / "feeds.json").read_bytes())
        return doc["feeds"], (now - _ts(doc["ts"])).total_seconds()
    except (OSError, ValueError, KeyError, TypeError):
        return {}, None


def _last_tick(f: dict, lag: float | None) -> str:
    # Never ticked: its silence counts from when the core started, so it reads "never".
    return age(f["age_s"] + (lag or 0.0)) if f["last_tick"] else "never"


def _stopped(status: dict) -> list[str]:
    """What the owner can fix: "moomoo stopped: open OpenD and sign in", a line for each fix."""
    fixes: dict[str, list[str]] = {}
    for n, f in status.items():
        if f["blind"] and f.get("fix"):
            fixes.setdefault(f["fix"], []).append(LABEL.get(n, n))
    return [f"{', '.join(names)} stopped: {fix}" for fix, names in fixes.items()]


def _banner(status: dict, lag: float | None) -> str | None:
    """One line for the banner and the tray, the same on every surface: what stopped and what
    to do about it, or since when. Coarse ages (5m, not 5m 12s), so neither the banner's live
    region nor the tray changes every second."""
    said = [f"{LABEL.get(n, n)} · last tick {_last_tick(f, lag)}" for n, f in status.items()
            if f["blind"] and not f.get("fix")]
    said = _stopped(status) + (["Blind · " + " · ".join(said)] if said else [])
    return " · ".join(said) + " · timing calls off" if said else None


def feed_state(f: dict) -> str:
    return "blind" if f["blind"] else "idle" if f["idle"] else (
        "starting" if f.get("starting") else "ok")


def _mode(data: Path) -> dict:
    label = read_mode(data)
    words = {"RUN": "Running", "FULL_STOP": "Stopped"}.get(label) or (
        "Paused: " + " + ".join(PAUSE[p] for p in label.split("+")))
    return {"label": label, "words": words}


def _next(needs: list, status: dict, setup: dict, plans: list[dict], mode: dict,
          now: datetime) -> list[dict]:
    """What to do now, best first: every candidate that applies. plans: the live ones, nearest
    to their trigger first. No ages in a text, so it doesn't change every second."""
    out = []

    def add(item: str, text: str) -> None:
        out.append({"id": item, "text": _say(text.replace(" · ", ", ").rstrip(".") + ".")})

    for n in needs:
        if n["id"].startswith("alert:"):
            add(n["id"], n["text"].replace(" · ", ": ", 1))
    stopped = _stopped(status)
    for text in stopped:
        add("feed", text)
    steps = {s["id"]: s for s in setup["steps"]}
    todo = next((s for s in (steps["opend"], steps["quotes"]) if s["action"]), None)
    if steps["allowed"]["state"] != "done":
        add("connect", f"{steps['allowed']['text']} {steps['allowed']['action']}")
    elif todo and not any("OpenD" in text for text in stopped):
        add("setup", f"{todo['text']} {todo['action']}")

    def sheet() -> None:
        add(eod["id"], f"The end-of-day questions for {day:%a} {day.day} {day:%b} are waiting.")

    eod = next((n for n in needs if n["id"].startswith("eod:")), None)
    day = eod and date.fromisoformat(eod["sheet"]["day"])
    fresh = eod and now < regular_hours(add_trading_days(day, 1))[0]
    if fresh:
        sheet()
    gates = {n["id"]: n for n in needs if n["id"].startswith("gate:")}
    rows = [(p, gates[f"gate:{p['id']}"]) for p in plans if f"gate:{p['id']}" in gates]
    blocked = set()
    for p, n in rows:
        if n["glyph"] != "!":
            blocked.add(p["id"])
            reasons = [f.split(" · ", 1)[1] for f in n["failed"]]
            add(n["id"], f"{p['symbol']} is blocked: {next(r for r in reasons if r != UNKNOWN)}")
    today = now.astimezone(NEW_YORK).date()
    soon = add_trading_days(today, 2) if plans else today
    for p in sorted(plans, key=lambda p: p["expiry_day"]):
        ends = date.fromisoformat(p["expiry_day"])
        if ends <= soon and p["id"] not in blocked:
            add(f"plan:{p['id']}", f"Your {p['symbol']} plan ends " + (
                "today." if ends == today else f"on {ends:%a} {ends.day} {ends:%b}."))
    if eod and not fresh:
        sheet()
    if steps["plan"]["state"] == "todo":
        add("write", "You have no plan yet. Its levels are yours to write.")
    for p, n in rows:
        if n["glyph"] == "!":
            add(n["id"], f"{p['symbol']} can't be checked: {UNKNOWN}.")
    if steps["watchlist"]["state"] == "todo":
        add("setup", f"{steps['watchlist']['text']} {steps['watchlist']['action']}")
    if not out and not any(f["blind"] for f in status.values()) and mode["label"] == "RUN":
        add("calm", "Nothing needs you. This is a normal day.")
    return out


def _tray(mode: dict, needs: list, p0: list, blind: list, banner: str | None,
          todo: list) -> dict:
    if p0:
        r, text = p0[0]
        if r["kind"] == "plan" and r["instrument"]:
            title = f"STOP {r['instrument']}"
            return {"state": "p0", "title": title,
                    "tooltip": f"{title} · {(r['event'] or '').removeprefix('stop ')}"}
        return {"state": "p0", "title": "P0", "tooltip": text}
    if mode["label"] == "FULL_STOP":
        return {"state": "full_stop", "title": "Stopped",
                "tooltip": "Stopped · only you can re-arm"}
    if blind:
        return {"state": "blind", "title": blind[0], "tooltip": banner}
    if mode["label"] != "RUN":
        what = mode["words"].removeprefix("Paused: ")
        return {"state": "paused", "title": what[:1].upper() + what[1:],
                "tooltip": f"{mode['words']} · watchers running"}
    # moomoo is the owner's choice: not connecting it needs nobody, and is a calm day too.
    if needs:
        first = next(t["text"] for t in todo if t["id"] != "connect")
        return {"state": "attention", "title": None,
                "tooltip": f"{len(needs)} need{'s' * (len(needs) == 1)} you: {first}"}
    return {"state": "calm", "title": None, "tooltip": todo[0]["text"] if todo and (
        todo[0]["id"] != "connect") else "Nothing needs you"}


def today(data_dir: Path, now: datetime, prices: dict | None = None) -> dict:
    """The model GET /today serves. prices: a Prices listener's dict, else the tape is read."""
    data = Path(data_dir)
    journal = data / "state" / "journal.db"
    plans = [dict(r) for r in _rows(
        journal, "SELECT * FROM plans p WHERE stage != 'invalidated' AND expiry_day >= ?"
        " AND version = (SELECT max(version) FROM plans WHERE id = p.id) ORDER BY id",
        (now.astimezone(NEW_YORK).date().isoformat(),))]
    status, lag = _feeds(data, now)
    needs, since, p0 = _alerts(data, now)
    sheet = entries.sheet_row(lambda sql, args=(): _rows(journal, sql, args), now)
    needs += ([sheet] if sheet else []) + _gates(journal, plans, now)
    blind = [LABEL.get(n, n) for n, f in status.items() if f["blind"]]
    feeds = []
    for name, f in status.items():
        a = f["age_s"] + (lag or 0.0)
        ring = 1.0 if f["blind"] else 0.0 if f["idle"] or not f["limit_s"] else min(
            1.0, a / f["limit_s"])
        feeds.append({"feed": LABEL.get(name, name),
                      "state": feed_state(f),
                      "age": _last_tick(f, lag), "ring": round(ring, 3)})
    banner = _banner(status, lag)
    quiet = None
    if not needs and not blind:
        new = [f["feed"] for f in feeds if f["state"] == "starting"]
        quiet = "Nothing needs you" + (f" · starting: {', '.join(new)}" if new else
                                       f" · all feeds checked {age(lag)} ago" if lag is not None
                                       else "")
    mode = _mode(data)
    verdict, events = _verdict(journal, now), []
    kept = _snapshots(data)
    closest = _closest(data, plans, status, now, prices, kept["rows"])
    names, whose = collectors.watched(data)
    setup = _setup(data, journal, status, verdict["rule"] is not None, names, whose,
                   kept["refused"], now)
    near = {c["plan_id"]: k for k, c in enumerate(closest)}
    todo = _next(needs, status, setup, sorted(plans, key=lambda p: near[p["id"]]), mode, now)
    return {
        "as_of": now.astimezone(UTC).isoformat(timespec="seconds"),
        "mode": mode,
        "verdict": verdict,
        "next": todo,
        "needs_you": needs,
        "since": {"items": since, "caught_up": True},  # no fold yet: the list holds all of it
        "closest": closest,
        "watch": _watch(names, closest, status, now, prices, kept["rows"]),
        "setup": setup,
        "events": events,  # no event calendar in the core yet
        "feeds": feeds,
        "blind": blind,
        "banner": banner,
        "quiet_line": quiet,
        "tray": _tray(mode, needs, p0, blind, banner, todo),
        "flyout": {  # status only: no disclaimer on the panel or flyout
            "verdict": verdict["text"],
            "p0": next((n for n in needs if n["glyph"] == "◉"), None),  # the newest
            "since": len(since),
            "closest": closest[:2],
            "next_event": events[0] if events else None,
            "mode": mode["words"],
            "ai": "AI off",  # no AI in the core yet: Ask has nothing to ask
        },
        "disclaimer": NOT_ADVICE,
    }
