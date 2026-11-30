"""Kraken v2 public websocket: ticker for the configured symbols; heartbeats come with it."""

import json
import logging

import aiohttp

from powerhouse import collectors

SOURCE = "kraken"
URL = "wss://ws.kraken.com/v2"

log = logging.getLogger(__name__)


async def run(net, tape, health, cfg: dict, stop) -> None:
    attempt = 0
    while not stop.is_set():
        try:
            async with await net.ws_connect(URL, SOURCE) as ws:
                params = {"channel": "ticker", "symbol": cfg["symbols"]}
                await ws.send_json({"method": "subscribe", "params": params})
                while not stop.is_set():
                    msg = await ws.receive(timeout=collectors.SILENCE_S)
                    if msg.type != aiohttp.WSMsgType.TEXT:
                        log.warning("kraken socket closed: %s", msg.type.name)
                        break
                    m = json.loads(msg.data)
                    if m.get("success") is False:
                        log.warning("kraken %s failed: %s", m.get("method"), m.get("error"))
                    elif m.get("channel") == "ticker":
                        attempt = 0  # the subscription works
                        for t in m["data"]:
                            tape.append(SOURCE, "ticker", t["symbol"], t.get("timestamp"), t)
                        health.beat(SOURCE)  # only ticks count: heartbeats would hide a stall
        except Exception as e:  # never let one bad frame or socket end the collector
            log.warning("kraken: %r", e)
        # Backoff with a 5 s floor, even after a clean close, so reconnects never storm.
        if await collectors.wait(stop, collectors.reconnect_delay(attempt)):
            return
        attempt += 1
