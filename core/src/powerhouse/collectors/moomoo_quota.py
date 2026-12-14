"""moomoo quota: what the owner's OpenD allows, and which symbols would get push quota.

Every QUOTA_S the moomoo collector reads, on its own quote context, the subscription quota
of its connection and the history K-line quota (reads only, nothing is subscribed yet), and
writes state/moomoo_quota.json for Health:
  {ts, opend: up|logged_out|down, subscription: {used, left} | null,
   history: {used, left, symbols: [{code, ts}]} | null,
   allocation: [{symbol, subtypes, why}], missed: [{symbol, why}]}
Open plans come first (why "plan P-1", or "trigger P-2" with a trigger block), closest to
their entry zone first and those without a price last, then the watchlist in file order
("watchlist 3", its place in the file). A symbol gets all of SUBTYPES or none. A slot is held
at least HOLD_S, as OpenD refuses to drop a subscription younger than that; a held symbol
nothing wants any more keeps its slot with why HELD.
Every STATE_S it also asks OpenD's global state: down (no answer), logged_out (answering but
not signed in to quotes) or up. A change rewrites the file at once. Down or logged out for
OUTAGE of an open HK or US regular session raises one P2 per outage (Outage).
"""

import json
import logging
import os
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from powerhouse import collectors, render
from powerhouse.clock import NEW_YORK, session_state
from powerhouse.router import insert_alert, open_outbox

SUBTYPES = ["K_1M", "QUOTE", "TICKER"]  # one subscription unit each
HOLD_S = 60
QUOTA_S = 300.0  # the file is written this often, never more
OK = 0  # futu's RET_OK
# history's request_time is a bare time string; read as OpenD's own time, UTC+8 (assumed).
OPEND_TIME = ZoneInfo("Asia/Shanghai")
HELD = "held: OpenD keeps a slot at least a minute"
DOWN = "OpenD is down"
SIGNED_OUT = "OpenD is signed out"
STATE_S = 60.0  # OpenD's global state is read this often, never more
OUTAGE = timedelta(minutes=2)
SESSIONS = ("hk_equity", "us_equity")
SAY = {"up": "OpenD up", "down": "OpenD is closed", "logged_out": "Sign in to OpenD again"}
STOPPED = {"down": "Open OpenD: moomoo quotes stopped",
           "logged_out": "Sign in to OpenD again: moomoo quotes stopped"}

log = logging.getLogger(__name__)


def allocate(wanted: list[tuple[str, str, float | None]], left: int,
             held: dict[str, datetime], now: datetime) -> tuple[list[dict], list[dict]]:
    """(allocation, missed) for wanted (symbol, why, distance to the entry zone or None) with
    `left` subscription units. held is {symbol: since} of the slots allocated before."""
    order = sorted(wanted, key=lambda w: (w[1].startswith("watchlist"), w[2] is None, w[2] or 0))
    first: dict[str, str] = {}
    for symbol, why, _ in order:
        first.setdefault(symbol, why)
    keep = [s for s, since in held.items() if (now - since).total_seconds() < HOLD_S]
    room = left - len(SUBTYPES) * len(keep)
    allocation, missed = [], []
    for symbol, why in first.items():
        fits = symbol not in keep and room >= len(SUBTYPES)
        if fits:
            room -= len(SUBTYPES)
        if fits or symbol in keep:
            allocation.append({"symbol": symbol, "subtypes": SUBTYPES, "why": why})
        else:
            missed.append({"symbol": symbol, "why": f"no room: needs {len(SUBTYPES)} "
                                                    f"subscriptions, {max(room, 0)} left"})
    allocation += [{"symbol": s, "subtypes": SUBTYPES, "why": HELD} for s in keep
                   if s not in first]
    return allocation, missed


def _symbol(code: str) -> str:
    """OpenD's code as the Powerhouse symbol: "US.AAPL" is "AAPL", "HK.00700" stays."""
    return code.removeprefix("US.")


def _utc(text: str) -> str | None:
    if not text:
        return None
    t = datetime.fromisoformat(text)
    return (t if t.tzinfo else t.replace(tzinfo=OPEND_TIME)).astimezone(UTC).isoformat()


def read(ctx) -> tuple[str, dict | None, dict | None]:
    """(opend, subscription, history) from OpenD. Never raises: an error is a null block."""
    try:
        ret, sub = ctx.query_subscription(is_all_conn=False)
    except Exception as e:
        log.warning("moomoo quota: %r", e)
        ret = -1
    if ret != OK:
        return "down", None, None
    history = None
    try:
        ret, data = ctx.get_history_kl_quota(get_detail=True)
        if ret == OK:
            used, left, detail = data
            history = {"used": int(used), "left": int(left),
                       "symbols": [{"code": _symbol(d["code"]), "ts": _utc(d["request_time"])}
                                   for d in detail]}
    except Exception as e:
        log.warning("moomoo history quota: %r", e)
    return "up", {"used": int(sub["own_used"]), "left": int(sub["remain"])}, history


def opend(ctx) -> str:
    """OpenD's state from get_global_state (a read): "up", "logged_out" or "down".
    Never raises. The SDK documents qot_logined as '1'/'0' but returns a bool."""
    try:
        ret, data = ctx.get_global_state()
    except Exception as e:
        log.warning("moomoo state: %r", e)
        return "down"
    if ret != OK:
        return "down"
    return "up" if data.get("qot_logined") in (True, "1") else "logged_out"


class Outage:
    """One P2 per outage: OpenD down or logged out for OUTAGE of an open HK or US regular
    session (time outside both sessions doesn't count). When OpenD is up again the outage ends
    and its alert, if still waiting for the digest, is cleared (suppressed)."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.since: datetime | None = None  # when the in-session outage started
        self.alert: int | None = None  # this outage's outbox row

    def update(self, state: str, now: datetime) -> None:
        if state == "up":
            if self.alert is not None:
                with closing(open_outbox(self.data_dir)) as db, db:
                    db.execute("UPDATE outbox SET status = 'suppressed' WHERE id = ?"
                               " AND status IN ('queued', 'held')", (self.alert,))
            self.since = self.alert = None
            return
        if not any(session_state(m, now) == "regular" for m in SESSIONS):
            self.since = None
            return
        self.since = self.since or now
        if self.alert is None and now - self.since >= OUTAGE:
            why = f"{SAY[state]} since {self.since.astimezone(NEW_YORK):%H:%M} ET"
            with closing(open_outbox(self.data_dir)) as db:
                self.alert = insert_alert(db, "P2", "opend", None, STOPPED[state], why, "moomoo",
                                          (now - self.since).total_seconds(), now)


def wanted(data_dir: Path, crypto: set[str], last: dict[str, float],
           now: datetime) -> list[tuple[str, str, float | None]]:
    """Open plans (latest version, not invalidated, not past expiry_day) with their distance
    from the last price to the entry zone as a fraction of the price, then the watchlist."""
    out = []
    for p in render._rows(
            Path(data_dir) / "state" / "journal.db",
            "SELECT id, symbol, entry_lo, entry_hi, trigger FROM plans p"
            " WHERE stage != 'invalidated' AND expiry_day >= ?"
            " AND version = (SELECT max(version) FROM plans WHERE id = p.id) ORDER BY id",
            (now.astimezone(NEW_YORK).date().isoformat(),)):
        if p["symbol"] in crypto:
            continue
        price = last.get(p["symbol"])
        gap = max(p["entry_lo"] - price, price - p["entry_hi"], 0) / price if price else None
        out.append((p["symbol"], f"{'trigger' if p['trigger'] else 'plan'} {p['id']}", gap))
    out += [(s, f"watchlist {i}", None) for i, s in enumerate(collectors.watchlist(data_dir), 1)
            if s not in crypto]
    return out


def report(ctx, data_dir: Path, crypto: set[str], last: dict[str, float],
           held: dict[str, datetime], now: datetime, state: str = "up") -> dict:
    """Reads OpenD, allocates, updates held and writes state/moomoo_quota.json atomically.
    The budget is what this connection could hold: its own subscriptions plus what is left.
    state is opend()'s last answer; a failed quota read says "down" whatever it was."""
    got, sub, history = read(ctx)
    state = state if got == "up" else got
    if state != "up":  # OpenD's subscriptions went with it
        held.clear()
    allocation, missed = allocate(wanted(data_dir, crypto, last, now),
                                  sub["used"] + sub["left"] if sub and state == "up" else 0,
                                  held, now)
    if state != "up":
        missed = [m | {"why": DOWN if state == "down" else SIGNED_OUT} for m in missed]
    since = {a["symbol"]: held.get(a["symbol"], now) for a in allocation}
    held.clear()
    held.update(since)
    doc = {"ts": now.astimezone(UTC).isoformat(), "opend": state, "subscription": sub,
           "history": history, "allocation": allocation, "missed": missed}
    path = Path(data_dir) / "state" / "moomoo_quota.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(json.dumps(doc).encode("utf-8"))
    os.replace(tmp, path)
    return doc
