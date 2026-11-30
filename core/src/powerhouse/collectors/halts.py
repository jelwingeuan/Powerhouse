"""Nasdaq Trader trade halts RSS, polled once a minute and never faster."""

import logging
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

from powerhouse import collectors

SOURCE = "halts"
URL = "https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts"
POLL_S = 60.0
NEW_YORK = ZoneInfo("America/New_York")

log = logging.getLogger(__name__)


def _halt_ts(p: dict) -> str | None:
    """HaltDate + HaltTime are New York time, milliseconds optional. pubDate is only the day."""
    try:
        day = datetime.strptime(p["HaltDate"], "%m/%d/%Y").date()
        t = time.fromisoformat(p["HaltTime"])
    except (KeyError, ValueError):
        return None
    return datetime.combine(day, t, NEW_YORK).astimezone(UTC).isoformat()


def parse(body: bytes):
    """(symbol, halt time in UTC, payload) per item. Payload: every field but the HTML table."""
    for item in ET.fromstring(body).iter("item"):
        p = {
            c.tag.rpartition("}")[2]: (c.text or "").strip() for c in item if c.tag != "description"
        }
        yield p.get("IssueSymbol") or None, _halt_ts(p), p


async def run(net, tape, health, cfg: dict, stop) -> None:
    seen: set[str] = set()
    while True:
        try:
            status, _, body = await net.get(URL, SOURCE)
            if status == 200:
                seen = collectors.append_new(tape, SOURCE, "tradehalts", list(parse(body)), seen)
                health.beat(SOURCE)  # only a feed that parsed counts as alive
            else:
                log.warning("halts HTTP %s", status)
        except Exception as e:  # a bad poll waits for the next one
            log.warning("halts: %r", e)
        if await collectors.wait(stop, POLL_S):
            return
