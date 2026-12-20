"""Today's render model: the final strings every surface shows, computed here once.

today(data_dir, now, prices) reads the journal (the latest posture call, live plans and
their latest rule checks), the outbox (needs you: unacked P0, P1 for as long as the router
may still send it, and failed gates; a watchdog blind P0 only logs its episode, as the blind
banner and tray say it while it lasts), the watchdog's state/feeds.json, MODE and each plan
symbol's last price. A price past its stale limit becomes "stale 41s" with no value, never
a frozen number, and a blind feed blanks its plans' prices. Closest to trigger is sorted by
distance to the entry zone, never by confidence. Vendor and rules.yaml names are mapped to
labels, rule wording like "trades" becomes "entries", and upstream text with a banned
word left is withheld. From 16:15 ET (13:15 on half days) the end-of-day sheet is a needs
you row, with the sheet's questions, until it is answered in the app (entries.py). "flyout" holds the menu-bar panel's and tray flyout's rows.
"""

import json
import re
import sqlite3
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

from powerhouse import entries
from powerhouse.bars import _session_day
from powerhouse.clock import HONG_KONG, NEW_YORK, session_state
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
          "set account_size in rules.yaml": "set account size in Settings"}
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


class Prices(dict):
    """A tape listener: {SYMBOL: (price, source_ts, source)} of each last tick, so Today
    never rescans the tape. Equities count their market's regular session only, as quotes
    do, and within a session day a moomoo snapshot never replaces a Finnhub price: Finnhub
    stays first, as in bars."""

    def __call__(self, rec: dict) -> None:
        source = rec["source"]
        field, ts = PRICE.get((source, rec["feed"])), rec["source_ts"]
        if not field or not rec["symbol"] or not ts:
            return
        symbol = _norm(rec["symbol"])
        if source in EQUITY:
            old = self.get(symbol)
            day = _session_day(symbol, _ts(ts).astimezone(UTC))
            if day is None or (
                    old and old[2] in EQUITY and EQUITY.index(old[2]) < EQUITY.index(source)
                    and _session_day(symbol, _ts(old[1]).astimezone(UTC)) == day):
                return
        self[symbol] = (float(rec["payload"][field]), ts, source)


def _tick(data: Path, symbol: str, now: datetime, prices: dict | None):
    """The symbol's last tick from `prices`, else the tape (once): the newest across crypto
    sources, an equity's from the first source in PRICE order (Finnhub before moomoo)."""
    if prices is not None and symbol in prices:
        return prices[symbol]
    best = None
    day = now.astimezone(UTC).date()
    for back in range(QUOTE_DAYS + 1):
        for (source, feed), field in PRICE.items():
            path = data / "tape" / source / f"{day - timedelta(days=back)}.jsonl"
            hit = _closes(path, feed, field, source in EQUITY,
                          (symbol, symbol.replace("-", "/"))).get(symbol)
            if hit and hit[1] and (best is None or source not in EQUITY
                                   and _ts(hit[1]) > _ts(best[1])):
                best = (hit[0], hit[1], source)
        if best:
            break
    if prices is not None:
        prices[symbol] = best  # from now on the listener keeps it
    return best


def _px(v: float) -> str:
    return f"{v:,.2f}" if abs(v) >= 1 else f"{v:.6f}".rstrip("0")


def _price(tick, feeds: tuple, status: dict, asset: str, now: datetime) -> dict:
    """asset: "crypto", "us_equity" or "hk_equity", whose session the price follows."""
    watched = [f for f in feeds if f in status]
    blind = bool(watched) and all(status[f]["blind"] for f in watched)
    out = {"value": None, "text": "feed blind" if blind else NO_PRICE,
           "source": LABEL[tick[2] if tick else feeds[0]], "age": "" if blind else "never",
           "ring": 1.0, "stale": False, "blind": blind}
    if tick is None or blind:  # blind: the timing fields go blank
        return out
    value, ts, _ = tick
    age_s = (now - _ts(ts)).total_seconds()
    out["age"] = age(age_s)
    if asset != "crypto" and session_state(asset, now) != "regular":
        day = _ts(ts).astimezone(HONG_KONG if asset == "hk_equity" else NEW_YORK)
        return {**out, "value": value, "text": _px(value), "age": f"close · {day:%a}", "ring": 0.0}
    limit = STALE_S["crypto" if asset == "crypto" else "us"]
    if age_s > limit:
        return {**out, "text": f"stale {age(age_s)}", "stale": True}
    return {**out, "value": value, "text": _px(value), "ring": round(max(0.0, age_s) / limit, 3)}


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
        bad = sorted((g for g in body["gates"] if not g["ok"]),
                     key=lambda g: GATES.index(g["gate"]) if g["gate"] in GATES else len(GATES))
        if not bad:
            continue
        reason = _say(REASON.get(bad[0]["reason"], bad[0]["reason"]).replace("_", " "))
        more = f" · +{len(bad) - 1} more" if len(bad) > 1 else ""
        unknown = all(g["reason"] == UNKNOWN for g in bad)  # reads "!", as in /plan
        out.append({
            "id": f"gate:{pid}", "glyph": "!" if unknown else "✕",
            "text": f"{want[pid]['symbol']} · {pid} · {bad[0]['gate']} gate · {reason}{more}",
            "source": "rule check", "age": age((now - _ts(r["ts"])).total_seconds()),
            "row": f"J-{r['id']}", "ack": False,
        })
    return out


def _closest(data: Path, plans: list[dict], status: dict, now: datetime, prices) -> list:
    feeds = load_feeds()
    pairs = {s.replace("/", "-") for n in CRYPTO for s in feeds[n].get("symbols") or []}
    rows = []
    for p in plans:
        symbol = _norm(p["symbol"])
        asset = "crypto" if symbol in pairs else (  # HK names: moomoo only, HKEX session
            "hk_equity" if symbol.startswith("HK.") else "us_equity")
        sources = {"crypto": CRYPTO, "hk_equity": ("moomoo",), "us_equity": EQUITY}[asset]
        tick = _tick(data, symbol, now, prices)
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


def _banner(status: dict, lag: float | None) -> str | None:
    """One line for the banner and the tray, the same on every surface. Coarse ages (5m,
    not 5m 12s), so neither the banner's live region nor the tray changes every second."""
    said = [f"{LABEL.get(n, n)} · last tick {_last_tick(f, lag)}"
            for n, f in status.items() if f["blind"]]
    return "Blind · " + " · ".join(said) + " · timing calls off" if said else None


def _mode(data: Path) -> dict:
    label = read_mode(data)
    words = {"RUN": "Running", "FULL_STOP": "Stopped"}.get(label) or (
        "Paused: " + " + ".join(PAUSE[p] for p in label.split("+")))
    return {"label": label, "words": words}


def _tray(mode: dict, needs: list, p0: list, blind: list, banner: str | None) -> dict:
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
    if needs:
        return {"state": "attention", "title": None,
                "tooltip": f"{len(needs)} need{'s' * (len(needs) == 1)} you: {needs[0]['text']}"}
    return {"state": "calm", "title": None, "tooltip": "Nothing needs you"}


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
                      "state": "blind" if f["blind"] else "idle" if f["idle"] else "ok",
                      "age": _last_tick(f, lag), "ring": round(ring, 3)})
    banner = _banner(status, lag)
    quiet = None
    if not needs and not blind:
        quiet = "Nothing needs you" + (f" · all feeds checked {age(lag)} ago" if lag is not None
                                       else "")
    mode = _mode(data)
    verdict, events = _verdict(journal, now), []
    closest = _closest(data, plans, status, now, prices)
    return {
        "as_of": now.astimezone(UTC).isoformat(timespec="seconds"),
        "mode": mode,
        "verdict": verdict,
        "needs_you": needs,
        "since": {"items": since, "caught_up": True},  # no fold yet: the list holds all of it
        "closest": closest,
        "events": events,  # no event calendar in the core yet
        "feeds": feeds,
        "blind": blind,
        "banner": banner,
        "quiet_line": quiet,
        "tray": _tray(mode, needs, p0, blind, banner),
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
