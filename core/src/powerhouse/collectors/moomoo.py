"""moomoo: quote snapshots of the HK and US watchlist stocks from the owner's own OpenD.

Quotes only. Every POLL_S, one snapshot call per market (at most BATCH codes a call), so a
market OpenD refuses doesn't stop the other. A market without quote right is logged once and
skipped until the core restarts, and so is a code OpenD rejects (one bad code fails the whole
call, so a failed call is asked again one code at a time). With OpenD down nothing beats and
the cadence makes the feed blind. Finnhub stays the first source for US prices; HK prices come only from here.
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
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from powerhouse import collectors
from powerhouse.clock import NEW_YORK
from powerhouse.collectors import moomoo_quota
from powerhouse.feeds import load_feeds

SOURCE = "moomoo"
PORT = 11111  # OpenD's default API port
POLL_S = 30.0
BATCH = 400  # codes per snapshot call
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
    if not update_time:
        return None
    return datetime.fromisoformat(update_time).replace(tzinfo=zone).astimezone(UTC).isoformat()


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


async def run(net, tape, health, cfg: dict, stop) -> None:
    feeds = load_feeds()
    crypto = {s.replace("/", "-") for n in ("coinbase", "kraken")
              for s in feeds[n].get("symbols") or []}
    data_dir = Path(os.environ["PH_DATA_DIR"])
    ctx = await asyncio.to_thread(CONTEXT, data_dir, cfg["hosts"][0])
    seen: dict[str, set[str]] = {m: set() for m in ZONES}
    said: dict[str, str] = {}  # the last error logged per market, so a long outage logs once
    refused: set[str] = set()
    rejected: set[str] = set()  # codes OpenD rejected, skipped until restart
    last: dict[str, float] = {}  # each symbol's last snapshot price, for the quota report
    held: dict[str, datetime] = {}  # the quota report's allocated slots and since when
    due = 0.0  # monotonic time of the next quota report
    state, state_due = "up", 0.0  # OpenD's last state and when to read it again
    outage = moomoo_quota.Outage(data_dir)
    try:
        while not stop.is_set():
            markets = _codes(collectors.watchlist(), crypto)
            if not markets:
                health.idle(SOURCE)
            else:
                health.wake(SOURCE)
                good = False
                for market, codes in markets.items():
                    ask = [c for c in codes if c not in rejected]
                    if market in refused or not ask:
                        continue
                    try:
                        ok, data, bad = await asyncio.to_thread(
                            _snapshot, ctx, ask, market not in said)
                        for code, text in bad.items():
                            log.warning("moomoo %s skipped until restart: %s", code, text)
                            rejected.add(code)
                        if ok:
                            rows = [(codes[r["code"]], _utc(r["update_time"], ZONES[market]), r)
                                    for r in data if r["code"] in codes]
                            seen[market] = collectors.append_new(
                                tape, SOURCE, "snapshot", rows, seen[market])
                            last.update((s, r["last_price"]) for s, _, r in rows
                                        if r.get("last_price"))
                            said.pop(market, None)
                            good = True
                        elif NO_RIGHT.search(data):
                            log.warning("moomoo %s off until restart: %s", market, data)
                            refused.add(market)
                        elif said.get(market) != data:
                            log.warning("moomoo %s: %s", market, data)
                            said[market] = data
                    except Exception as e:  # one bad row or poll never ends the collector
                        log.warning("moomoo %s: %r", market, e)
                if good:
                    health.beat(SOURCE)
                elif set(markets) <= refused:
                    health.fail(SOURCE, f"no quote right for {', '.join(sorted(refused))}")
            if time.monotonic() >= state_due:
                state_due = time.monotonic() + moomoo_quota.STATE_S
                got = await asyncio.to_thread(moomoo_quota.opend, ctx)
                if got != state:
                    state, due = got, 0.0  # written at once
                try:
                    await asyncio.to_thread(outage.update, state, datetime.now(UTC))
                except Exception as e:  # the alert never ends the collector
                    log.warning("moomoo outage: %r", e)
            if time.monotonic() >= due:
                due = time.monotonic() + moomoo_quota.QUOTA_S
                try:
                    await asyncio.to_thread(moomoo_quota.report, ctx, data_dir, crypto, last,
                                            held, datetime.now(UTC), state)
                except Exception as e:  # the report never ends the collector
                    log.warning("moomoo quota: %r", e)
            if await collectors.wait(stop, POLL_S):
                return
    finally:
        ctx.close()
