"""Collectors only fetch, stamp and store: `async def run(net, tape, health, cfg, stop)`."""

import asyncio
import json

RECONNECT_FLOOR_S = 5.0  # Kraken bans IPs that reconnect too often
RECONNECT_CAP_S = 300.0
SILENCE_S = 30.0  # a socket this quiet is dead: reconnect


async def wait(stop: asyncio.Event, seconds: float) -> bool:
    """Sleep up to `seconds`; True as soon as stop is set."""
    try:
        await asyncio.wait_for(stop.wait(), seconds)
        return True
    except TimeoutError:
        return False


def reconnect_delay(attempt: int) -> float:
    return min(RECONNECT_CAP_S, RECONNECT_FLOOR_S * 2**attempt)


def append_new(tape, source: str, feed: str, records, seen: set[str]) -> set[str]:
    """Append (symbol, source_ts, payload) records the previous poll didn't have.

    Returns this poll's keys, the `seen` for the next poll. A changed item is new.
    """
    keys = set()
    for symbol, source_ts, payload in records:
        key = json.dumps(payload, sort_keys=True)
        keys.add(key)
        if key not in seen:
            tape.append(source, feed, symbol, source_ts, payload)
    return keys
