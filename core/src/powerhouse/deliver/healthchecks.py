"""Healthchecks.io: one ping every PING_S while the core runs, in every mode, so a dead or
hung host alerts from outside. The ping URL is itself the secret, so it is never logged."""

import logging

from powerhouse import collectors

VENDOR = "healthchecks"
PING_S = 60.0

log = logging.getLogger(__name__)


async def run(net, url: str, stop) -> None:
    while True:
        try:
            status, _, _ = await net.get(url, VENDOR)
            if status != 200:
                log.warning("healthchecks ping HTTP %s", status)
        except Exception as e:
            log.warning("healthchecks ping failed: %r", e)
        if await collectors.wait(stop, PING_S):
            return
