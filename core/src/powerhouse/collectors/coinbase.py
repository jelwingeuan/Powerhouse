"""Coinbase Advanced Trade public websocket: ticker_batch and heartbeats.

ticker_batch has the ticker schema but comes every 5 s; ticker sends one message per trade.
"""

import json
import logging

import aiohttp

from powerhouse import collectors

SOURCE = "coinbase"
URL = "wss://advanced-trade-ws.coinbase.com"

log = logging.getLogger(__name__)


async def run(net, tape, health, cfg: dict, stop) -> None:
    attempt = 0
    while not stop.is_set():
        try:
            async with await net.ws_connect(URL, SOURCE) as ws:
                await ws.send_json(
                    {"type": "subscribe", "product_ids": cfg["symbols"], "channel": "ticker_batch"}
                )
                await ws.send_json({"type": "subscribe", "channel": "heartbeats"})
                seq = None
                while not stop.is_set():
                    msg = await ws.receive(timeout=collectors.SILENCE_S)
                    if msg.type != aiohttp.WSMsgType.TEXT:
                        log.warning("coinbase socket closed: %s", msg.type.name)
                        break
                    m = json.loads(msg.data)
                    if m.get("type") == "error":
                        log.warning("coinbase error: %s", m.get("message"))
                        break
                    # sequence_num counts every message on this connection, all channels together.
                    if seq is not None and m["sequence_num"] != seq + 1:
                        log.warning("coinbase gap %s -> %s, resubscribing", seq, m["sequence_num"])
                        break
                    seq = m["sequence_num"]
                    if m["channel"] == "ticker_batch":
                        attempt = 0  # the subscription works
                        for event in m["events"]:
                            for t in event["tickers"]:
                                tape.append(SOURCE, "ticker", t["product_id"], m["timestamp"], t)
                        health.beat(SOURCE)  # only ticks count: heartbeats would hide a stall
        except Exception as e:  # never let one bad frame or socket end the collector
            log.warning("coinbase: %r", e)
        if await collectors.wait(stop, collectors.reconnect_delay(attempt)):
            return
        attempt += 1
