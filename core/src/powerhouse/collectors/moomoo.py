"""moomoo: quote snapshots of HK and US stocks from the owner's own OpenD.

Quotes only. Every POLL_S, one snapshot call per market (at most BATCH codes a call), so a
market OpenD refuses doesn't stop the other: open plans' symbols first, then ALWAYS, then the
watchlist (collectors.watched(): the owner's file, else their moomoo lists, moomoo_lists.py).
A market without quote right is logged once and skipped until the core restarts or the owner
signs in again, and so is a code OpenD rejects (one bad code fails the whole call, so a failed
call is asked again one code at a time). With OpenD down or signed out nothing beats and the
watchdog makes the feed blind, saying what to do (FIX); a sign-in starts it afresh. The tape
keeps KEEP of each changed snapshot; cache/moomoo/last.json keeps every symbol's last one,
changed or not, {ts, refused: [market], rows: {symbol: {price, prev_close, ts, seen, name}}},
for Today.
While OpenD is up it also reads the lists (every LISTS_S, a few groups a pass), each market's
earnings dates (once a day of that market) and, every HISTORY_S, daily bars (moomoo_history.step).
Every moomoo_quota.QUOTA_S (and on the first pass) it also writes state/moomoo_quota.json:
OpenD's quota and which symbols would get push quota (moomoo_quota.py). Every
moomoo_quota.STATE_S it reads OpenD's state (up, logged_out, down): a change rewrites that file
at once, and a long outage in an open session raises a P2 (moomoo_quota.Outage).
"""

import asyncio
import json
import logging
import os
import re
import threading
import time
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from powerhouse import collectors
from powerhouse.clock import NEW_YORK
from powerhouse.collectors import moomoo_lists, moomoo_quota
from powerhouse.feeds import load_feeds

SOURCE = "moomoo"
PORT = 11111  # OpenD's default API port
POLL_S = 30.0
BATCH = 400  # codes per snapshot call
ALWAYS = ("SPY", "QQQ")  # the market itself, whatever the lists hold
LISTS_S = 600.0
RETRY_S = 60.0  # the lists again after OpenD refused them
EARNINGS_RETRY_S = 3600.0
HISTORY_S = 60.0
PAST_NAMES = 30  # watchlist names with past bars; the 35 funds and these leave a third for plans
KEEP = ("code", "name", "update_time", "last_price", "open_price", "high_price", "low_price",
        "prev_close_price", "volume", "turnover", "suspension", "sec_status")
LAST = Path("cache") / "moomoo" / "last.json"
FIX = {"down": "open OpenD and sign in", "logged_out": "sign in to OpenD again",
       "up": "close OpenD and open it again"}
CONNECT_S = 10  # a call waits this long for OpenD before it fails
OK = 0  # futu's RET_OK
ZONES = {"HK": ZoneInfo("Asia/Hong_Kong"), "US": NEW_YORK}  # update_time is market time
# The refusal text comes from OpenD, not the SDK, so it is matched loosely.
NO_RIGHT = re.compile(r"right|permission|权限", re.IGNORECASE)
# Errors that say nothing about a code (OpenD down, rate limit): never asked one at a time.
DOWN = re.compile(r"connect|timeout|frequen|频率", re.IGNORECASE)

log = logging.getLogger(__name__)


def _open(data_dir: Path, host: str):
    """The SDK's quote context. Called in a worker thread: futu, imported on the main thread,
    swaps the SIGINT handler for an exit. Its file log opens at import under $HOME
    (%APPDATA% on Windows), so both point at <data>/work/moomoo while it loads: the core may
    make folders in work/, not in logs/ (whose ACL lets it add files only)."""
    logs = str(Path(data_dir) / "work" / SOURCE)
    # The swap is process-wide but lasts only for this import: once, at the collector's
    # start-up, in this worker thread. A thread reading HOME in that window sees the log dir.
    saved = {k: os.environ.get(k) for k in ("HOME", "APPDATA")}
    os.environ.update(HOME=logs, APPDATA=logs)
    try:
        from futu import OpenQuoteContext, SysConfig
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    SysConfig.set_all_thread_daemon(True)
    SysConfig.enable_console_log(False)  # stdout isn't redacted
    # Without a handler, logging.lastResort prints its warnings to stderr (phd.log) instead.
    logging.getLogger("FTConsoleLog").addHandler(logging.NullHandler())
    # Built in a daemon thread: its reconnect timers inherit that (set_all_thread_daemon
    # doesn't reach them), and one stuck in a connect that close() cut short would otherwise
    # hold up the core's exit.
    box = []
    t = threading.Thread(daemon=True, target=lambda: box.append(
        OpenQuoteContext(host=host, port=PORT, is_async_connect=True)))
    t.start()
    t.join()
    box[0].set_sync_query_connect_timeout(CONNECT_S)  # else a call waits for OpenD forever
    return box[0]


CONTEXT = _open  # tests swap in a fake


def _codes(names: list[str], crypto: set[str]) -> dict[str, dict[str, str]]:
    """{market: {moomoo code: watchlist symbol}}: "HK.00700" as is, "AAPL" as "US.AAPL"."""
    out: dict[str, dict[str, str]] = {}
    for s in names:
        if s in crypto:
            continue
        market = "HK" if s.startswith("HK.") else "US"
        out.setdefault(market, {})[s if market == "HK" else f"US.{s}"] = s
    return out


def _utc(update_time: str, zone: ZoneInfo) -> str | None:
    """None without a time ("" or "N/A"): one such row never costs its market the others."""
    try:
        at = datetime.fromisoformat(update_time)
    except (ValueError, TypeError):
        return None
    return at.replace(tzinfo=zone).astimezone(UTC).isoformat()


def _snapshot(ctx, codes: list[str], split: bool = True
              ) -> tuple[bool, list[dict] | str, dict[str, str]]:
    """One market's rows as JSON-safe dicts (NaN as null) and the codes OpenD rejected
    ({code: error text}), or OpenD's error text. split=False skips asking code by code
    after a failed batch, while the same unexplained error repeats."""
    rows: list[dict] = []
    rejected: dict[str, str] = {}
    for i in range(0, len(codes), BATCH):
        part = codes[i:i + BATCH]
        ret, data = ctx.get_market_snapshot(part)
        if ret == OK:
            rows += json.loads(data.to_json(orient="records"))
            continue
        if (not split or len(part) == 1 or NO_RIGHT.search(str(data))
                or DOWN.search(str(data))):
            return False, str(data), {}
        got: list[dict] = []
        for code in part:
            ret, one = ctx.get_market_snapshot([code])
            if ret == OK:
                got += json.loads(one.to_json(orient="records"))
            elif NO_RIGHT.search(str(one)) or DOWN.search(str(one)):
                return False, str(one), {}
            else:
                rejected[code] = str(one)
        if not got:  # no code answers alone either: the market's trouble, not a code's
            return False, str(data), {}
        rows += got
    return True, rows, rejected


def _names(data_dir: Path, crypto: set[str], now: datetime) -> list[str]:
    """Open plans' symbols, ALWAYS, then the watchlist."""
    want = moomoo_quota.wanted(data_dir, crypto, {}, now)
    plans = [s for s, why, _ in want if not why.startswith("watchlist")]
    return list(dict.fromkeys([*plans, *ALWAYS, *(s for s, _, _ in want)]))


def _history(ctx, data_dir: Path, crypto: set[str], now: datetime) -> None:
    from powerhouse.collectors import moomoo_history  # here, so its trouble stays its own

    want = moomoo_quota.wanted(data_dir, crypto, {}, now)
    watch = [s for s, why, _ in want if why.startswith("watchlist")]
    plans = [s for s, why, _ in want if not why.startswith("watchlist")]
    moomoo_history.step(ctx, data_dir, now, [*plans, *watch[:PAST_NAMES]])


async def run(net, tape, health, cfg: dict, stop) -> None:
    feeds = load_feeds()
    crypto = {s.replace("/", "-") for n in ("coinbase", "kraken")
              for s in feeds[n].get("symbols") or []}
    data_dir = Path(os.environ["PH_DATA_DIR"])
    ctx = await asyncio.to_thread(CONTEXT, data_dir, cfg["hosts"][0])
    seen: dict[str, set[str]] = {m: set() for m in ZONES}
    said: dict[str, str] = {}  # the last error logged per market or job: a long outage logs once
    refused: set[str] = set()
    rejected: set[str] = set()  # codes OpenD rejected, skipped until restart
    names: list[str] = []
    last: dict[str, dict] = {}  # each symbol's last snapshot, LAST's rows
    held: dict[str, datetime] = {}  # the quota report's allocated slots and since when
    due = lists_due = history_due = 0.0  # monotonic times of the next runs
    groups: list[str] = []  # the watchlist groups this round has still to ask
    # The day each market's earnings dates were read (its own day, as a computer's sleep stops
    # the monotonic clock), and when to try again after a refusal.
    earned: dict[str, date] = {}
    earnings_due = dict.fromkeys(ZONES, 0.0)
    state, state_due = None, 0.0  # OpenD's last state and when to read it again
    outage = moomoo_quota.Outage(data_dir)

    async def job(what: str, fn, *args) -> tuple[bool, object]:
        """(True, fn's answer) from a worker thread. An error never ends the collector."""
        try:
            got = await asyncio.to_thread(fn, *args)
            said.pop(what, None)
            return True, got
        except Exception as e:
            if said.get(what) != repr(e):
                log.warning("moomoo %s: %r", what, e)
                said[what] = repr(e)
            return False, None

    try:
        while not stop.is_set():
            if time.monotonic() >= state_due:
                state_due = time.monotonic() + moomoo_quota.STATE_S
                got = await asyncio.to_thread(moomoo_quota.opend, ctx)
                if got != state:
                    state, due = got, 0.0  # written at once
                    if state == "up":  # signed in, perhaps to another account: ask it all anew
                        health.restart(SOURCE, FIX[state])
                        for asked in (refused, rejected, said, groups, earned):
                            asked.clear()
                        lists_due, earnings_due = 0.0, dict.fromkeys(ZONES, 0.0)
                    else:
                        health.down(SOURCE, FIX[state])
                await job("outage", outage.update, state, datetime.now(UTC))
            if state == "up" and time.monotonic() >= lists_due:
                ok, _ = await job("lists", moomoo_lists.refresh, ctx, data_dir, datetime.now(UTC),
                                  groups)
                if not groups:  # else the rest of them on the next pass
                    lists_due = time.monotonic() + (LISTS_S if ok else RETRY_S)
            ok, got = await job("symbols", _names, data_dir, crypto, datetime.now(UTC))
            names = got if ok else names
            markets = _codes(names, crypto)
            good = False
            for market, codes in markets.items():
                ask = [c for c in codes if c not in rejected]
                if market in refused or not ask:
                    continue
                try:
                    ok, data, bad = await asyncio.to_thread(
                        _snapshot, ctx, ask, market not in said and state == "up")
                    for code, text in bad.items():
                        log.warning("moomoo %s skipped until restart: %s", code, text)
                        rejected.add(code)
                    if ok:
                        rows = [(codes[r["code"]], _utc(r["update_time"], ZONES[market]),
                                 {k: r.get(k) for k in KEEP})
                                for r in data if r["code"] in codes and r["last_price"]]
                        seen[market] = collectors.append_new(
                            tape, SOURCE, "snapshot", rows, seen[market])
                        now = datetime.now(UTC).isoformat()
                        last.update((s, {"price": r["last_price"], "ts": ts, "seen": now,
                                         "prev_close": r["prev_close_price"], "name": r["name"]})
                                    for s, ts, r in rows if ts)
                        said.pop(market, None)
                        good = True
                    # Signed out reads like a missing right: only OpenD's state, asked now, tells.
                    elif NO_RIGHT.search(data) and state == "up" and (
                            await asyncio.to_thread(moomoo_quota.opend, ctx)) == "up":
                        log.warning("moomoo %s off until restart: %s", market, data)
                        refused.add(market)
                    elif said.get(market) != data:
                        log.warning("moomoo %s: %s", market, data)
                        said[market] = data
                except Exception as e:  # one bad row or poll never ends the collector
                    log.warning("moomoo %s: %r", market, e)
            if good:
                health.beat(SOURCE)
                last = {s: last[s] for s in names if s in last}
                await job("last prices", collectors.write_json, data_dir / LAST, {
                    "ts": datetime.now(UTC).isoformat(), "refused": sorted(refused), "rows": last})
            elif markets and set(markets) <= refused:
                none = f"no quote right for {', '.join(sorted(refused))}"
                try:
                    health.fail(SOURCE, none, f"this moomoo account has {none}")
                except Exception as e:  # e.g. a locked state.db: it's blind all the same
                    log.warning("moomoo: %r", e)
            if state == "up":
                for market, zone in ZONES.items():
                    day = datetime.now(zone).date()
                    if earned.get(market) != day and time.monotonic() >= earnings_due[market]:
                        ok, _ = await job(f"{market} earnings", moomoo_lists.earnings, ctx,
                                          data_dir, market, zone, datetime.now(UTC))
                        if ok:
                            earned[market] = day
                        else:
                            earnings_due[market] = time.monotonic() + EARNINGS_RETRY_S
                        break  # one market a pass: 5 calls, inside any limit
                if time.monotonic() >= history_due:
                    history_due = time.monotonic() + HISTORY_S
                    await job("history", _history, ctx, data_dir, crypto, datetime.now(UTC))
            if time.monotonic() >= due:
                due = time.monotonic() + moomoo_quota.QUOTA_S
                await job("quota", moomoo_quota.report, ctx, data_dir, crypto,
                          {s: r["price"] for s, r in last.items()}, held, datetime.now(UTC),
                          state)
            if await collectors.wait(stop, POLL_S):
                return
    finally:
        ctx.close()
