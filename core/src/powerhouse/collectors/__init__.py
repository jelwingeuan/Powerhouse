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
OWN = "watchlist.yaml"
MOOMOO = "moomoo"
# How many of the owner's moomoo names are followed: OpenD's 100 push slots hold 33 names (3
# each), and every followed name adds snapshots to the tape all day. watchlist.yaml has no limit.
MOOMOO_NAMES = 30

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
    health.fail(source, f"{env} rejected (HTTP {status})", "check its key in Settings")


def write_json(path: Path, doc) -> None:
    """Replaces the file whole, so a reader never sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(json.dumps(doc).encode("utf-8"))
    os.replace(tmp, path)


def moomoo_list(data_dir: Path, what: str = "symbols") -> list[dict] | None:
    """[{symbol, name}] of state/moomoo_watchlist.json, the owner's moomoo lists as the moomoo
    collector last read them (moomoo_lists.py); None until it has. what="groups": by list."""
    try:
        doc = json.loads((Path(data_dir) / "state" / "moomoo_watchlist.json").read_bytes())
        return doc[what]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def watchlist(data_dir: Path | None = None) -> list[str]:
    """The tickers followed, in order, without repeats (watched() says whose list they are)."""
    return watched(data_dir)[0]


def watched(data_dir: Path | None = None) -> tuple[list[str], str | None]:
    """(tickers, OWN or MOOMOO): <data>/watchlist.yaml wins when it has entries; missing, empty
    or only comments, it's the first MOOMOO_NAMES of the owner's moomoo lists. ([], None): both
    are empty.

    Entries that aren't tickers are skipped. data_dir defaults to PH_DATA_DIR.
    """
    data = Path(data_dir or os.environ["PH_DATA_DIR"])
    try:
        doc = yaml.safe_load((data / OWN).read_text(encoding="utf-8"))
    except FileNotFoundError:
        doc = None
    except (OSError, yaml.YAMLError) as e:  # a half-saved edit: no symbols until it's fixed
        log.warning("watchlist.yaml unreadable: %s", e)
        return [], OWN
    if not doc:
        names = [r["symbol"] for r in moomoo_list(data) or []][:MOOMOO_NAMES]
        return names, MOOMOO if names else None
    if not isinstance(doc, list):
        log.warning("watchlist.yaml is not a list of tickers")
        return [], OWN
    names: list[str] = []
    for x in doc:
        s = str(x).strip().upper()
        if TICKER.match(s) and s not in names:
            names.append(s)
    return names, OWN
