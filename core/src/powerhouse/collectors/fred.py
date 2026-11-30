"""FRED/ALFRED observations with every vintage, so the journal sees what was known then.

Each tape record is one vintage of one observation: its value and the real-time period
(realtime_start to realtime_end) in which FRED published that value.
"""

import json
import logging
from datetime import UTC, datetime, timedelta

from powerhouse import collectors

SOURCE = "fred"
URL = "https://api.stlouisfed.org/fred/series/observations"
POLL_S = 86400.0
RETRY_S = 3600.0
# Observations this recent, with every vintage of each. CPI's yearly seasonal revision
# reaches back 5 years; revisions to older observations are not collected.
HISTORY_DAYS = 5 * 365

log = logging.getLogger(__name__)


def _params(series: str, key: str) -> dict:
    start = (datetime.now(UTC).date() - timedelta(days=HISTORY_DAYS)).isoformat()
    return {
        "series_id": series,
        "api_key": key,
        "file_type": "json",
        "observation_start": start,
        # The real-time window starts with the first observation, so no vintage of these
        # observations is clipped, and it never ends: every vintage, not just today's.
        "realtime_start": start,
        "realtime_end": "9999-12-31",
    }


async def run(net, tape, health, cfg: dict, stop) -> None:
    key = collectors.api_key(cfg, SOURCE)
    if not key:
        return
    seen: set[str] = set()
    while True:
        ok = True
        for series in cfg["symbols"]:
            try:
                status, _, body = await net.get(URL, SOURCE, params=_params(series, key))
                # FRED answers an unregistered key with a 400 that names api_key.
                if status in collectors.REJECTED or (status == 400 and b"api_key" in body):
                    collectors.key_rejected(health, SOURCE, cfg["env"], status)
                    return
                if status != 200:
                    log.warning("fred %s HTTP %s", series, status)
                    ok = False
                    continue
                rows = [
                    (series, o["realtime_start"], {"series_id": series, **o})
                    for o in json.loads(body)["observations"]
                ]
                # Kept across polls, so a series that failed once isn't taped twice.
                seen |= collectors.append_new(tape, SOURCE, "observations", rows, seen)
            except Exception as e:  # a bad poll waits for the retry
                log.warning("fred %s: %r", series, e)
                ok = False
        if ok:
            health.beat(SOURCE)  # every series parsed
        if await collectors.wait(stop, POLL_S if ok else RETRY_S):
            return
