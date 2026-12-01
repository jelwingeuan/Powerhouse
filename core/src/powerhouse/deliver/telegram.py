"""Telegram Bot API: sendMessage and getUpdates long polling. The bot token sits in the URL
path, so nothing here logs a URL."""

import json
import logging

API = "https://api.telegram.org"
VENDOR = "telegram"
POLL_S = 25  # the long-poll wait, under Net's 30 s read timeout

log = logging.getLogger(__name__)


async def send(net, token: str, chat_id: str, text: str, silent: bool = False) -> bool:
    body = {"chat_id": chat_id, "text": text, "disable_notification": silent}
    try:
        status, _, _ = await net.post(f"{API}/bot{token}/sendMessage", VENDOR, json=body)
    except Exception as e:
        log.warning("telegram sendMessage failed: %r", e)
        return False
    if status != 200:
        log.warning("telegram sendMessage HTTP %s", status)
    return status == 200


async def updates(net, token: str, offset: int | None) -> list[dict] | None:
    """New messages, waiting up to POLL_S for one. None when the call failed."""
    params = {"timeout": POLL_S, "allowed_updates": '["message"]'}
    if offset is not None:
        params["offset"] = offset  # confirms every update before it
    try:
        status, _, body = await net.get(f"{API}/bot{token}/getUpdates", VENDOR, params=params)
        if status == 200:
            return json.loads(body)["result"]
        log.warning("telegram getUpdates HTTP %s", status)
    except Exception as e:
        log.warning("telegram getUpdates failed: %r", e)
    return None
