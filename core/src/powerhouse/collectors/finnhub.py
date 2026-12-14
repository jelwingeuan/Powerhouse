"""Finnhub free tier: one trades websocket for the watchlist, plus the earnings calendar.

The free websocket takes 50 symbols on one connection: the first 50 on the watchlist.
HK names ("HK.00700") are left to moomoo, here and in the earnings calendar. With none,
nothing is subscribed and the feed idles. An error reply (over the symbol limit, say) is
logged and the socket kept, so what's subscribed stays subscribed.
"""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta

import aiohttp

from powerhouse import collectors

SOURCE = "finnhub"
URL = "wss://ws.finnhub.io"
EARNINGS_URL = "https://finnhub.io/api/v1/calendar/earnings"
BUDGET = 50  # symbols on the free websocket
WATCHLIST_S = 60.0  # how often the watchlist is re-read
HEARTBEAT_S = 30.0  # websocket pings: a socket that misses a pong is closed
EARNINGS_DAYS = 30
DAY_S = 86400.0
RETRY_S = 3600.0

log = logging.getLogger(__name__)


class KeyRejected(Exception):
    def __init__(self, status: int):
        super().__init__(status)
        self.status = status


def _watchlist() -> list[str]:
    return [s for s in collectors.watchlist() if not s.startswith("HK.")]


def _ts(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).isoformat()


async def _sync(ws, subscribed: list[str]) -> list[str]:
    """Unsubscribe what left the first 50, then subscribe what joined them.

    In that order, so a swap never asks for a 51st symbol, which Finnhub would refuse.
    """
    names = _watchlist()
    want = names[:BUDGET]
    if want != subscribed and len(names) > BUDGET:
        log.warning("watchlist has %d symbols; finnhub takes the first %d", len(names), BUDGET)
    for s in subscribed:
        if s not in want:
            await ws.send_json({"type": "unsubscribe", "symbol": s})
    for s in want:
        if s not in subscribed:
            await ws.send_json({"type": "subscribe", "symbol": s})
    return want


async def _stream(net, tape, health, key: str, stop) -> None:
    loop = asyncio.get_running_loop()
    attempt = 0
    while not stop.is_set():
        if not _watchlist():
            health.idle(SOURCE)
            if await collectors.wait(stop, WATCHLIST_S):
                return
            continue
        health.wake(SOURCE)
        try:
            url = f"{URL}?token={key}"
            async with await net.ws_connect(url, SOURCE, heartbeat=HEARTBEAT_S) as ws:
                subscribed: list[str] = []
                next_sync = 0.0
                while not stop.is_set():
                    if loop.time() >= next_sync:
                        subscribed = await _sync(ws, subscribed)
                        next_sync = loop.time() + WATCHLIST_S
                        if not subscribed:
                            break  # the watchlist emptied: idle
                    try:
                        msg = await ws.receive(timeout=WATCHLIST_S)
                    except TimeoutError:
                        continue  # a quiet market; the heartbeat proves the socket
                    if msg.type != aiohttp.WSMsgType.TEXT:
                        log.warning("finnhub socket closed: %s", msg.type.name)
                        break
                    m = json.loads(msg.data)
                    if m.get("type") == "trade":
                        attempt = 0  # the subscription works
                        for t in m["data"]:
                            tape.append(SOURCE, "trade", t["s"], _ts(t["t"]), t)
                        health.beat(SOURCE)  # only trades count: pings would hide a stall
                    elif m.get("type") == "error":
                        log.warning("finnhub error: %s", m.get("msg"))
        except aiohttp.WSServerHandshakeError as e:
            if e.status in collectors.REJECTED:
                raise KeyRejected(e.status) from None
            log.warning("finnhub handshake HTTP %s", e.status)
        except Exception as e:  # never let one bad frame or socket end the collector
            log.warning("finnhub: %r", e)
        if await collectors.wait(stop, collectors.reconnect_delay(attempt)):
            return
        attempt += 1


async def _earnings(net, tape, key: str, stop) -> None:
    """Daily: the next 30 days of earnings dates for watchlist symbols (M5's earnings gate).

    Each good poll also tapes an earnings_window record {from, to, symbols}: a symbol it
    covered with no earnings record has no report in the window, not an unknown date.
    """
    seen: set[str] = set()
    while True:
        fetched = False
        symbols = set(_watchlist())
        if symbols:
            today = datetime.now(UTC).date()
            params = {
                "from": today.isoformat(),
                "to": (today + timedelta(days=EARNINGS_DAYS)).isoformat(),
                "token": key,
            }
            try:
                status, _, body = await net.get(EARNINGS_URL, SOURCE, params=params)
                if status in collectors.REJECTED:
                    raise KeyRejected(status)
                if status == 200:
                    rows = [
                        (e["symbol"], None, e)
                        for e in json.loads(body)["earningsCalendar"]
                        if e["symbol"] in symbols
                    ]
                    seen = collectors.append_new(tape, SOURCE, "earnings", rows, seen)
                    window = {"from": params["from"], "to": params["to"],
                              "symbols": sorted(symbols)}
                    tape.append(SOURCE, "earnings_window", None, None, window)
                    fetched = True
                else:
                    log.warning("finnhub earnings HTTP %s", status)
            except KeyRejected:
                raise
            except Exception as e:  # a bad poll waits for the retry
                log.warning("finnhub earnings: %r", e)
        if await collectors.wait(stop, DAY_S if fetched else RETRY_S):
            return


async def run(net, tape, health, cfg: dict, stop) -> None:
    key = collectors.api_key(cfg, SOURCE)
    if not key:
        return
    try:
        async with asyncio.TaskGroup() as tg:
            tg.create_task(_stream(net, tape, health, key, stop))
            tg.create_task(_earnings(net, tape, key, stop))
    except* KeyRejected as group:  # both halves may hit it; report it once
        collectors.key_rejected(health, SOURCE, cfg["env"], group.exceptions[0].status)
