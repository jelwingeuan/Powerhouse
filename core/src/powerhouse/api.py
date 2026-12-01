"""The app's loopback API: GET /today, and /ws pushing the same render model when it changes.

127.0.0.1 only, port 47821 (PH_API_PORT overrides). Every request carries the token the
core writes at each start to state/app.token, as "Authorization: Bearer <token>", or on
/ws as the WebSocket subprotocol (a webview can't set headers there). Read-only.
"""

import asyncio
import contextlib
import hmac
import json
import logging
import os
import secrets
from datetime import UTC, datetime
from pathlib import Path

from aiohttp import WSCloseCode, web

from powerhouse import render

log = logging.getLogger(__name__)

PORT = 47821
PUSH_S = 1.0  # at most one push a second
DATA, TOKEN, PRICES = web.AppKey("data", Path), web.AppKey("token", str), web.AppKey("prices", dict)
CLIENTS = web.AppKey("clients", set)


def write_token(data_dir: Path) -> str:
    """32 random bytes, hex, in a new state/app.token (0640). On Mac a new file takes its
    folder's group, which the installer makes admin, so admins' apps can read it; on
    Windows the data folder's ACL lets users read it."""
    token = secrets.token_hex(32)
    path = Path(data_dir) / "state" / "app.token"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    try:
        os.write(fd, token.encode("ascii"))
    finally:
        os.close(fd)
    os.chmod(path, 0o640)
    return token


def _match(given: str, token: str) -> bool:
    return hmac.compare_digest(given.strip().encode(), token.encode())


@web.middleware
async def _auth(request: web.Request, handler):
    token = request.app[TOKEN]
    if request.path == "/ws":
        offered = request.headers.get("Sec-WebSocket-Protocol", "").split(",")
        ok = any(_match(p, token) for p in offered)
    else:
        kind, _, given = request.headers.get("Authorization", "").partition(" ")
        ok = kind == "Bearer" and _match(given, token)
    if not ok:
        raise web.HTTPUnauthorized()
    return await handler(request)


async def _model(app: web.Application) -> dict:
    return await asyncio.to_thread(render.today, app[DATA], datetime.now(UTC), app[PRICES])


async def _today(request: web.Request) -> web.Response:
    return web.json_response(await _model(request.app))


async def _ws(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse(protocols=(request.app[TOKEN],))
    await ws.prepare(request)
    request.app[CLIENTS].add(ws)
    try:
        await ws.send_str(json.dumps(await _model(request.app)))
        async for _ in ws:  # the app sends nothing; this waits for the close
            pass
    finally:
        request.app[CLIENTS].discard(ws)
    return ws


async def _push(app: web.Application) -> None:
    last = None
    while True:
        await asyncio.sleep(PUSH_S)
        if not app[CLIENTS]:
            last = None
            continue
        try:
            text = json.dumps(await _model(app))
        except Exception:  # e.g. the journal briefly locked: the next second retries
            log.exception("render failed")
            continue
        if text != last:
            last = text
            for ws in list(app[CLIENTS]):
                with contextlib.suppress(Exception):  # a closing client
                    await ws.send_str(text)


async def _pusher(app: web.Application):
    task = asyncio.create_task(_push(app))
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


async def _close_clients(app: web.Application) -> None:
    for ws in list(app[CLIENTS]):
        await ws.close(code=WSCloseCode.GOING_AWAY)


async def start(data_dir: Path, prices: dict | None = None, port: int | None = None):
    """Writes a new token and serves; returns the runner (runner.cleanup() stops it)."""
    app = web.Application(middlewares=[_auth])
    app[DATA], app[TOKEN], app[PRICES] = Path(data_dir), write_token(data_dir), prices
    app[CLIENTS] = set()
    app.router.add_get("/today", _today)
    app.router.add_get("/ws", _ws)
    app.cleanup_ctx.append(_pusher)
    app.on_shutdown.append(_close_clients)
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=2)
    await runner.setup()
    port = int(os.environ.get("PH_API_PORT", PORT)) if port is None else port
    try:
        await web.TCPSite(runner, "127.0.0.1", port).start()
    except OSError:  # the port taken: no API, and no pusher left running
        await runner.cleanup()
        raise
    return runner
