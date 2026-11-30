"""FMP end-of-day bars for the watchlist, for ATR, at most 250 calls a day.

FMP bans training on its data and building an archive of it, so bars never go to the
tape: each symbol's latest fetch replaces <data>/cache/fmp/<SYMBOL>.json, and a file
older than 30 days is deleted. Today's call count and the symbols the plan doesn't cover
are kept in <data>/state/fmp.json, so a core restart doesn't reset them.
"""

import hashlib
import json
import logging
import os
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from powerhouse import collectors

SOURCE = "fmp"
URL = "https://financialmodelingprep.com/stable/historical-price-eod/full"
CHECK_S = 3600.0  # a new UTC day or a new watchlist name is fetched within the hour
DAILY_CALLS = 250  # the free plan's limit
HISTORY_DAYS = 60  # about 40 sessions: enough to seed a 14-day Wilder ATR
KEEP_S = 30 * 86400
NOT_COVERED = 402  # the free plan covers a sample of symbols only

log = logging.getLogger(__name__)


def _fetched_on(path: Path) -> date | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, UTC).date()
    except FileNotFoundError:
        return None


def _prune(cache: Path) -> None:
    for path in cache.glob("*.json"):
        if time.time() - path.stat().st_mtime > KEEP_S:
            path.unlink()
            log.info("fmp cache: %s expired, deleted", path.name)


def _write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(json.dumps(doc).encode("utf-8"))
    os.replace(tmp, path)


def _store(path: Path, symbol: str, body: bytes, licence: dict) -> None:
    _write(path, {
        "vendor": SOURCE,
        "symbol": symbol,
        "fetched_ts": datetime.now(UTC).isoformat(),
        "licence": licence,
        "sha256": hashlib.sha256(body).hexdigest(),
        "bars": json.loads(body),
    })


def _budget(path: Path, today: date) -> tuple[int, set[str]]:
    """Today's calls and uncovered symbols from an earlier run; none on a new day."""
    try:
        doc = json.loads(path.read_bytes())
        if doc["day"] == today.isoformat():
            return int(doc["calls"]), set(doc["uncovered"])
    except (OSError, ValueError, KeyError, TypeError):  # missing or damaged: start over
        pass
    return 0, set()


def _save(path: Path, day: date, calls: int, uncovered: set[str]) -> None:
    _write(path, {"day": day.isoformat(), "calls": calls, "uncovered": sorted(uncovered)})


async def run(net, tape, health, cfg: dict, stop) -> None:  # tape unused on purpose
    key = collectors.api_key(cfg, SOURCE)
    if not key:
        return
    data = Path(os.environ["PH_DATA_DIR"])
    cache, budget = data / "cache" / "fmp", data / "state" / "fmp.json"
    day = None
    while True:
        today = datetime.now(UTC).date()
        if today != day:
            day = today
            calls, uncovered = _budget(budget, today)
        _prune(cache)
        symbols = collectors.watchlist()
        if symbols:
            health.wake(SOURCE)
        else:
            health.idle(SOURCE)
        for symbol in symbols:
            path = cache / f"{symbol}.json"
            if symbol in uncovered or _fetched_on(path) == today:
                continue
            if calls >= DAILY_CALLS:
                break  # the rest wait for tomorrow
            calls += 1
            _save(budget, day, calls, uncovered)  # before the call: a restart mid-call counts it
            start = (today - timedelta(days=HISTORY_DAYS)).isoformat()
            params = {"symbol": symbol, "from": start, "apikey": key}
            try:
                status, _, body = await net.get(URL, SOURCE, params=params)
                if status in collectors.REJECTED:
                    collectors.key_rejected(health, SOURCE, cfg["env"], status)
                    return
                if status == 200:
                    _store(path, symbol, body, cfg["licence"])
                elif status == NOT_COVERED:
                    uncovered.add(symbol)  # not asked again today; ATR comes from the tape
                    _save(budget, day, calls, uncovered)
                    log.info("fmp: %s is not covered by the plan", symbol)
                else:
                    log.warning("fmp %s HTTP %s", symbol, status)
                    continue
                health.beat(SOURCE)  # FMP answered
            except Exception as e:  # a bad fetch waits for the next check
                log.warning("fmp %s: %r", symbol, e)
        if await collectors.wait(stop, CHECK_S):
            return
