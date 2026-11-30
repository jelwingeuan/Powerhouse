import asyncio
import time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from powerhouse.net import Net, RefusedHost


async def serve(routes):
    app = web.Application()
    app.add_routes(routes)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    return server


def test_refuses_hosts_off_the_allowlist_even_by_redirect():
    hits = []

    async def jump(request):
        raise web.HTTPFound(f"http://localhost:{request.url.port}/landed")

    async def landed(request):
        hits.append(request.path)
        return web.Response(text="should never be reached")

    async def go():
        server = await serve([web.get("/jump", jump), web.get("/landed", landed)])
        net = Net({"127.0.0.1"})
        try:
            with pytest.raises(RefusedHost):
                await net.get("https://orders.example.com/v2/orders", "x")
            with pytest.raises(RefusedHost):
                await net.ws_connect("wss://orders.example.com/stream", "x")
            # 127.0.0.1 is allowed; its redirect to localhost is not.
            with pytest.raises(RefusedHost):
                await net.get(f"http://127.0.0.1:{server.port}/jump", "x")
        finally:
            await net.close()
            await server.close()

    asyncio.run(go())
    assert hits == []


def test_429_waits_for_retry_after_then_retries():
    seen = []

    async def limited(request):
        seen.append(time.monotonic())
        if len(seen) == 1:
            return web.Response(status=429, headers={"Retry-After": "1"})
        return web.Response(text="ok")

    async def go():
        server = await serve([web.get("/", limited)])
        net = Net({"127.0.0.1"})
        try:
            return await net.get(f"http://127.0.0.1:{server.port}/", "stub")
        finally:
            await net.close()
            await server.close()

    status, _, body = asyncio.run(go())
    assert (status, body) == (200, b"ok")
    assert len(seen) == 2 and seen[1] - seen[0] >= 0.95


def test_min_interval_paces_one_vendor_only():
    seen = []

    async def ok(request):
        seen.append((request.query["v"], time.monotonic()))
        return web.Response(text="ok")

    async def go():
        server = await serve([web.get("/", ok)])
        net = Net({"127.0.0.1"}, {"slow": 0.3})
        url = f"http://127.0.0.1:{server.port}/"
        try:
            vendors = ("slow", "slow", "fast", "fast")
            await asyncio.gather(*(net.get(url + f"?v={v}", v) for v in vendors))
        finally:
            await net.close()
            await server.close()

    asyncio.run(go())
    slow = [t for v, t in seen if v == "slow"]
    fast = [t for v, t in seen if v == "fast"]
    assert slow[1] - slow[0] >= 0.28
    assert max(fast) < slow[1]  # the unpaced vendor didn't queue behind the paced one
