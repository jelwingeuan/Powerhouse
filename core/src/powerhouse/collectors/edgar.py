"""SEC EDGAR current filings (Atom), polled every 30 s with the User-Agent the SEC requires."""

import logging
import os
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime

from powerhouse import collectors

SOURCE = "edgar"
# shortcut: 100 entries per 30 s poll can miss filings in the evening Form 4 rush;
# page with start= if it matters.
URL = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&output=atom&count=100"
POLL_S = 30.0
A = {"a": "http://www.w3.org/2005/Atom"}
CIK = re.compile(r"\((\d{10})\)")

log = logging.getLogger(__name__)


def _attr(entry: ET.Element, tag: str, name: str) -> str | None:
    el = entry.find(tag, A)
    return None if el is None else el.get(name)


def parse(body: bytes):
    """(cik, updated in UTC, payload) per entry, newest first as the feed lists them."""
    for e in ET.fromstring(body).iterfind("a:entry", A):
        title = e.findtext("a:title", "", A)
        updated = e.findtext("a:updated", None, A)
        cik = CIK.search(title)
        ts = updated and datetime.fromisoformat(updated).astimezone(UTC).isoformat()
        yield cik and cik[1], ts, {
            "id": e.findtext("a:id", None, A),
            "title": title,
            "form": _attr(e, "a:category", "term"),
            "link": _attr(e, "a:link", "href"),
            "updated": updated,
            "summary": e.findtext("a:summary", None, A),
        }


async def run(net, tape, health, cfg: dict, stop) -> None:
    user_agent = os.environ.get(cfg["env"])
    if not user_agent:
        log.warning("edgar off: %s is not set (the SEC requires a User-Agent)", cfg["env"])
        return
    seen: set[str] = set()
    while True:
        try:
            status, _, body = await net.get(URL, SOURCE, headers={"User-Agent": user_agent})
            if status == 200:
                seen = collectors.append_new(tape, SOURCE, "getcurrent", list(parse(body)), seen)
                health.beat(SOURCE)  # only a feed that parsed counts as alive
            else:
                log.warning("edgar HTTP %s", status)
        except Exception as e:  # a bad poll waits for the next one
            log.warning("edgar: %r", e)
        if await collectors.wait(stop, POLL_S):
            return
