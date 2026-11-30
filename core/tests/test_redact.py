import logging

from aiohttp import ClientResponseError, RequestInfo
from multidict import CIMultiDict, CIMultiDictProxy
from yarl import URL

from powerhouse import __main__ as core

PLANTED = "pl4nted-s3cret-value"  # named in PH_SECRET_NAMES
UNLISTED = "unl1sted-key"  # not named anywhere: only its shape gives it away


def test_planted_key_never_reaches_the_log_file(tmp_path, monkeypatch):
    monkeypatch.setenv("FMP_API_KEY", PLANTED)
    monkeypatch.setenv("PH_SECRET_NAMES", "FMP_API_KEY,not a name")
    handler = core.log_handler(tmp_path)
    log = logging.getLogger("test.redact")
    log.propagate = False
    log.setLevel(logging.INFO)
    log.addHandler(handler)
    url = URL(f"wss://ws.finnhub.io?token={UNLISTED}")
    headers = CIMultiDictProxy(CIMultiDict({"X-Api-Key": UNLISTED}))
    refused = ClientResponseError(RequestInfo(url, "GET", headers, url), (), status=401)
    try:
        log.info("key %s", PLANTED)
        log.info("GET https://financialmodelingprep.com/stable/x?symbol=AAPL&apikey=%s", UNLISTED)
        log.info("GET https://api.stlouisfed.org/fred/series/observations?api_key=%s&x=1", UNLISTED)
        log.info("headers %s", {"Authorization": f"Bearer {UNLISTED}"})
        log.info("X-Finnhub-Token: %s", UNLISTED)
        log.warning("finnhub: %r", refused)  # how collectors log a failed request
        try:
            raise RuntimeError(f"HTTP 500 for ?apikey={PLANTED}") from KeyError(PLANTED)
        except RuntimeError:
            log.exception("poll failed")
    finally:
        log.removeHandler(handler)
        handler.close()
    text = (tmp_path / "logs" / "core.log").read_text(encoding="utf-8")
    assert PLANTED not in text and UNLISTED not in text
    assert "Traceback" in text and "RuntimeError: HTTP 500 for ?apikey=[REDACTED]" in text
    assert text.count("[REDACTED]") >= 9


def test_secrets_are_logged_by_name_and_length_only(monkeypatch, caplog):
    monkeypatch.setenv("FMP_API_KEY", PLANTED)
    monkeypatch.setenv("PH_SECRET_NAMES", "FMP_API_KEY")
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    caplog.set_level(logging.INFO)
    core.log_secrets({"fred": {"env": "FRED_API_KEY"}, "halts": {"env": None}})
    assert [r.getMessage() for r in caplog.records] == [
        f"secret FMP_API_KEY present (len {len(PLANTED)})",
        "FRED_API_KEY missing",
    ]
