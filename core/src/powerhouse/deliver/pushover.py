"""Pushover emergency pushes for P0: priority 2 repeats every RETRY_S until acknowledged or
EXPIRE_S passes, through do-not-disturb. The app token travels in the body or query string,
where the redactor masks it."""

import json
import logging

API = "https://api.pushover.net/1"
VENDOR = "pushover"
RETRY_S = 120
EXPIRE_S = 10800
TEXT_MAX = 1024  # Pushover's message limit

log = logging.getLogger(__name__)


async def _call(request, url: str, **kw) -> dict | None:
    """The JSON reply of a call Pushover accepted, else None."""
    try:
        status, _, body = await request(url, VENDOR, **kw)
        if status == 200:
            return json.loads(body)
        log.warning("pushover HTTP %s", status)
    except Exception as e:
        log.warning("pushover failed: %r", e)
    return None


async def emergency(net, app: str, user: str, text: str) -> str | None:
    """The receipt of a new emergency push, or None if it failed."""
    form = {
        "token": app,
        "user": user,
        "message": text[:TEXT_MAX],
        "priority": "2",
        "retry": str(RETRY_S),
        "expire": str(EXPIRE_S),
    }
    reply = await _call(net.post, f"{API}/messages.json", data=form)
    return reply.get("receipt") if reply else None


async def acked(net, app: str, receipt: str) -> bool:
    reply = await _call(net.get, f"{API}/receipts/{receipt}.json", params={"token": app})
    return bool(reply and reply.get("acknowledged"))


async def cancel(net, app: str, receipt: str) -> None:
    """Stops the phone repeating a push that was acknowledged elsewhere."""
    await _call(net.post, f"{API}/receipts/{receipt}/cancel.json", data={"token": app})
