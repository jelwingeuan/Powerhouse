"""Scrubs keys and secret values from every log record before a handler writes it."""

import logging
import os
import re

NAME = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
MASK = "[REDACTED]"
PATTERNS = (
    # apikey= (FMP), api_key= (FRED), token= (Finnhub REST and its websocket URL)
    (re.compile(r"(?i)\b(api_?key|token)=[^&\s'\"]+"), rf"\1={MASK}"),
    # A Telegram bot token, which sits in the URL path: /bot123456:ABC-def/sendMessage
    (re.compile(r"/bot\d+:[\w-]+"), f"/bot{MASK}"),
    # Header values, as a header line, a dict or a repr: name, separator, optional scheme
    (
        re.compile(
            r"(?i)\b(authorization|x-api-key|x-finnhub-token)(['\"]?\s*[:=]\s*['\"]?)"
            r"(?:(?:bearer|basic|token)\s+)?[^\s'\",}]+"
        ),
        rf"\1\2{MASK}",
    ),
)


def secret_names() -> list[str]:
    """PH_SECRET_NAMES (comma-separated, set by phd at spawn), malformed names skipped."""
    raw = os.environ.get("PH_SECRET_NAMES", "")
    return [n for n in (s.strip() for s in raw.split(",")) if NAME.match(n)]


class Redact(logging.Filter):
    """Masks the value of every env var named in PH_SECRET_NAMES, and key-shaped text."""

    def __init__(self):
        super().__init__()
        values = {os.environ.get(n) for n in secret_names()} - {None, ""}
        self.values = sorted(values, key=len, reverse=True)  # longest first

    def scrub(self, text: str) -> str:
        for value in self.values:
            text = text.replace(value, MASK)
        for pattern, repl in PATTERNS:
            text = pattern.sub(repl, text)
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg, record.args = self.scrub(record.getMessage()), None
        # Format the traceback here, so the handler writes the scrubbed text instead.
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = self.scrub(record.exc_text)
        if record.stack_info:
            record.stack_info = self.scrub(record.stack_info)
        return True
