"""The one network client: refuses hosts not in feeds.yaml or egress.yaml, paces vendors,
backs off on 429."""

import asyncio
from pathlib import Path

import aiohttp
import yaml

RETRIES = 5
BACKOFF_S = 1.0  # first wait after a 429 without Retry-After; doubles each time
EGRESS = Path(__file__).with_name("egress.yaml")


class RefusedHost(Exception):
    pass


class Net:
    def __init__(self, allowlist: set[str], min_interval: dict[str, float] | None = None):
        """allowlist: the feeds' hosts. The service hosts in egress.yaml are always added."""
        service = yaml.safe_load(EGRESS.read_text(encoding="utf-8"))["core"]
        self.allowlist = {h.lower() for h in (*allowlist, *service)}
        self.min_interval = min_interval or {}
        self._last: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._session: aiohttp.ClientSession | None = None

    async def _guard(self, req, handler):
        # A session middleware runs before every connect: redirects and ws handshakes too.
        if req.url.host not in self.allowlist:
            raise RefusedHost(req.url.host)
        return await handler(req)

    async def _pace(self, vendor: str) -> None:
        gap = self.min_interval.get(vendor)
        if not gap:
            return
        loop = asyncio.get_running_loop()
        async with self._locks.setdefault(vendor, asyncio.Lock()):
            delay = self._last.get(vendor, -gap) + gap - loop.time()
            if delay > 0:
                await asyncio.sleep(delay)
            self._last[vendor] = loop.time()

    def _sess(self) -> aiohttp.ClientSession:
        if self._session is None:
            # No total timeout: it would cut long-lived websockets. Reads still time out.
            timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=30)
            self._session = aiohttp.ClientSession(timeout=timeout, middlewares=(self._guard,))
        return self._session

    async def get(self, url: str, vendor: str, **kw) -> tuple[int, dict, bytes]:
        return await self.request("GET", url, vendor, **kw)

    async def post(self, url: str, vendor: str, **kw) -> tuple[int, dict, bytes]:
        return await self.request("POST", url, vendor, **kw)

    async def request(self, method: str, url: str, vendor: str, **kw) -> tuple[int, dict, bytes]:
        for attempt in range(RETRIES):
            await self._pace(vendor)
            async with self._sess().request(method, url, **kw) as r:
                body = await r.read()
            if r.status != 429 or attempt == RETRIES - 1:
                return r.status, r.headers, body
            try:
                wait = float(r.headers.get("Retry-After", ""))
            except ValueError:  # missing, or an HTTP date
                wait = BACKOFF_S * 2**attempt
            await asyncio.sleep(wait)

    async def ws_connect(self, url: str, vendor: str, **kw) -> aiohttp.ClientWebSocketResponse:
        await self._pace(vendor)
        return await self._sess().ws_connect(url, **kw)

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None
