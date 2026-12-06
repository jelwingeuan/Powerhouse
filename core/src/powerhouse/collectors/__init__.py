"""Collectors only fetch, stamp and store: `async def run(net, tape, health, cfg, stop)`."""

import asyncio
import json
import logging
import os
import re
from pathlib import Path

import yaml

RECONNECT_FLOOR_S = 5.0  # Kraken bans IPs that reconnect too often
RECONNECT_CAP_S = 300.0
SILENCE_S = 30.0  # a socket this quiet is dead: reconnect
REJECTED = (401, 403)  # the key is wrong or lacks access: the feed turns off
TICKER = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,14}$")

log = logging.getLogger(__name__)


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


def api_key(cfg: dict, source: str) -> str | None:
    """The feed's key from env (phd injects it), or None after one "off" line."""
    key = os.environ.get(cfg["env"])
    if not key:
        log.warning("%s off: %s missing", source, cfg["env"])
    return key


def key_rejected(health, source: str, env: str, status: int) -> None:
    """The vendor refused the key: the feed goes off and blind until a new key restarts it."""
    log.warning("%s off: %s rejected (HTTP %s)", source, env, status)
    health.fail(source, f"{env} rejected (HTTP {status})")


def watchlist(data_dir: Path | None = None) -> list[str]:
    """Tickers in <data>/watchlist.yaml, in order, without repeats. Missing or empty: [].

    Entries that aren't tickers are skipped. data_dir defaults to PH_DATA_DIR.
    """
    path = Path(data_dir or os.environ["PH_DATA_DIR"]) / "watchlist.yaml"
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, yaml.YAMLError) as e:  # a half-saved edit: no symbols until it's fixed
        log.warning("watchlist.yaml unreadable: %s", e)
        return []
    if not isinstance(doc, list):
        if doc is not None:
            log.warning("watchlist.yaml is not a list of tickers")
        return []
    names: list[str] = []
    for x in doc:
        s = str(x).strip().upper()
        if TICKER.match(s) and s not in names:
            names.append(s)
    return names
