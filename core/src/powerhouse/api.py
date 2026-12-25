"""The app's loopback API: GET /today, and /ws pushing the same render model when it changes.

127.0.0.1 only, port 47821 (PH_API_PORT overrides). Every request carries the token the
core writes at each start to state/app.token, as "Authorization: Bearer <token>", or on
/ws as the WebSocket subprotocol (a webview can't set headers there).

Two writes, both only ever safer: POST /ack/<id> acknowledges an open P0 or P1 (id: the
outbox id, or the Needs you row's "alert:<id>"), as a phone ack does, and delivery then
stops the phone's Pushover repeats; POST /mode/safer {"to": PAUSE_ALERTS | PAUSE_LLM |
FULL_STOP} adds a pause or stops, never lifts one (re-arm is the app's re-arm sheet). A
write takes application/json only, and a browser Origin other than the app's own is
refused, so no web page can make one.

GET /analysis/{view}?from=&to= (New York dates) serves an analysis view (analysis.py),
computed off the event loop and cached until its input files or the minute change, with an
ETag (If-None-Match gets a 304). Like the writes, it refuses a browser Origin other than
the app's own. Views not built yet, and plans the journal doesn't have, answer 404.

GET /record/{ref} serves the L3 record behind a marker or a point (analysis.record): a
journal row, or a tape record with its payload only where its licence allows relaying it.
Read-only, with the same token and Origin rule; a ref outside analysis.REF answers 400, an
unknown one 404.

The journal's writes for entries and exits (entries.py), each what the owner did in their
own broker, typed in after the fact: POST /plan/{id}/copy (a copy stamp), /plan/{id}/took-it
(one fill they state), /plan/{id}/skip ({reason} optional), /fill/{id}/correct (a new row)
and /eod (the end-of-day sheet's answers). Same token, Origin rule and JSON only; refused
with 400 and the reason, 404 for an unknown plan or fill. None of them can place, route or
reach anything: they only append journal rows. Logged by route, id and status only.
POST /alert/{id}/rate {"rating": "useful" | "noise"} journals the owner's rating of a P1 or
P2 alert (id: the outbox id or "alert:<id>"), a new row each time; a P0 is refused (400).
POST /timemachine/{plan_id} {entry?, at?, replays? (up to 20,000), seed? (19)} replays the
plan on sessions built from your own recorded bars (timemachine.py), from its fired trigger
or the entry and time given, journals one 'timemachine' call and answers the view GET
/analysis/timemachine/{plan_id} serves. Same token, Origin rule and JSON only.
Practice (practice.py), a replay of a past session from your own recorded bars, practice
only: GET /replay/{symbol} (the days your tape can replay), GET /replay/{symbol}/{day}
?until=HH:MM&interval=1m|5m (that day's bars closed by until, nothing later; it journals how
far that day has been watched, and no practice fill goes earlier), GET /practice (practice
sessions, fills, positions and R), POST /practice (start one), POST
/practice/{session}/fill and POST /practice/fill/{id}/correct. Its fills are journal rows
about the replay; nothing is sent anywhere. Same token, Origin rule and JSON only.
GET /journal lists those rows and plan versions, newest first, as final strings; read-only,
with the same token and Origin rule. GET /analysis/health serves the Health screen's model
(health_view.py: feeds, moomoo quota, data quality) like the other views, with an ETag.

Once a minute, app or no app, the pusher also saves what Today showed (shown.py).
"""

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from pathlib import Path

from aiohttp import WSCloseCode, web

from powerhouse import analysis, entries, practice, render, shown, timemachine
from powerhouse.journal import Journal
from powerhouse.clock import NEW_YORK
from powerhouse.mode import read_mode, trip

log = logging.getLogger(__name__)

PORT = 47821
PUSH_S = 1.0  # at most one push a second
DATA, TOKEN, PRICES = web.AppKey("data", Path), web.AppKey("token", str), web.AppKey("prices", dict)
CLIENTS, TAPE = web.AppKey("clients", set), web.AppKey("tape", object)
CACHE, SHOWN = web.AppKey("cache", dict), web.AppKey("shown", shown.Shown)
TAURI = frozenset({"tauri://localhost", "http://tauri.localhost", "https://tauri.localhost"})
SAFER = ("PAUSE_ALERTS", "PAUSE_LLM", "FULL_STOP")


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
async def _origin(request: web.Request, handler):
    """Writes (every POST) and /analysis and /record reads: a request with an Origin must come from the
    app's webview, and its CORS preflight (which carries no token) is answered here. No
    Origin: not a browser."""
    if request.method not in ("POST", "OPTIONS") and not request.path.startswith(
            ("/analysis/", "/record/", "/replay/")) and request.path not in (
                "/journal", "/practice"):
        return await handler(request)
    origin = request.headers.get("Origin")
    if (origin is not None and origin not in TAURI) or (request.method == "OPTIONS" and not origin):
        log.warning("app API: refused %s %r from origin %r", request.method, request.path[:40],
                    origin and origin[:80])
        raise web.HTTPForbidden()
    cors = {"Access-Control-Allow-Origin": origin, "Vary": "Origin",
            "Access-Control-Expose-Headers": "ETag"} if origin else {}
    if request.method == "OPTIONS":
        return web.Response(status=204, headers={
            **cors, "Access-Control-Allow-Methods": "GET, POST",
            "Access-Control-Allow-Headers": "Authorization, Content-Type, If-None-Match"})
    try:
        response = await handler(request)
    except web.HTTPException as e:  # e.g. 401: the app still reads why
        e.headers.update(cors)
        raise
    response.headers.update(cors)
    return response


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


async def _model(app: web.Application, now: datetime | None = None) -> dict:
    return await asyncio.to_thread(render.today, app[DATA], now or datetime.now(UTC), app[PRICES])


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


def _no(status: int, reason: str) -> web.Response:
    return web.json_response({"error": reason}, status=status)


def _answer(app: web.Application, view: str, frm, to, now: datetime) -> tuple[bytes, str]:
    """(JSON body, ETag) of a view, recomputed only when its inputs or the minute change. The
    view sees the minute too, so its ages agree with as_of and a recompute keeps the ETag."""
    now = now.replace(second=0, microsecond=0)
    key = (frm, to, now, analysis.stamp(app[DATA]))
    hit = app[CACHE].get(view)
    if hit and hit[0] == key:
        return hit[1], hit[2]
    model = analysis.find(view)(app[DATA], now, frm, to)  # LookupError: no such plan
    body = json.dumps(model, ensure_ascii=False).encode("utf-8")
    etag = f'"{hashlib.sha256(body).hexdigest()[:32]}"'
    app[CACHE][view] = (key, body, etag)
    return body, etag


async def _analysis(request: web.Request) -> web.Response:
    view = request.match_info["view"]
    if analysis.find(view) is None:
        return _no(404, "No such plan." if view.startswith("plan/") else "Not built yet.")
    now = datetime.now(UTC)
    try:
        frm, to = (date.fromisoformat(request.query[k]) if k in request.query else None
                   for k in ("from", "to"))
    except ValueError:
        return _no(400, "from and to are dates, YYYY-MM-DD.")
    if any(d and not date(1990, 1, 1) <= d <= date(2100, 12, 31) for d in (frm, to)):
        return _no(400, "from and to must fall between 1990 and 2100.")
    if frm and frm > (to or now.astimezone(NEW_YORK).date()):
        return _no(400, "from is after to.")
    try:
        body, etag = await asyncio.to_thread(_answer, request.app, view, frm, to, now)
    except LookupError:
        return _no(404, "No such plan.")
    asked = request.headers.get("If-None-Match", "").split(",")
    if etag in (a.strip().removeprefix("W/") for a in asked):
        return web.Response(status=304, headers={"ETag": etag})
    return web.Response(body=body, content_type="application/json", charset="utf-8",
                        headers={"ETag": etag})


async def _record(request: web.Request) -> web.Response:
    ref = request.match_info["ref"]
    if not analysis.REF.fullmatch(ref):
        return _no(400, "Not a record reference.")
    rec = await asyncio.to_thread(analysis.record, request.app[DATA], ref)
    if rec is None:
        return _no(404, "No such record.")
    return web.json_response(rec)


def ack(data_dir: Path, rid: int, now: datetime) -> int:
    """Acks outbox row rid as a phone ack does: 200 (also if already acked), 404 for no such
    row, 409 for a row with nothing to acknowledge (P2, P3, suppressed or a blind P0)."""
    path = Path(data_dir) / "state" / "state.db"
    if not path.exists():
        return 404
    db = sqlite3.connect(path, timeout=5)
    try:
        with db:
            row = db.execute("SELECT priority, kind, status FROM outbox WHERE id=?",
                             (rid,)).fetchone()
            if row is None:
                return 404
            priority, kind, status = row
            if priority not in ("P0", "P1") or kind == "blind" or status == "suppressed":
                return 409
            db.execute("UPDATE outbox SET status='acked', acked_ts=?"
                       " WHERE id=? AND status!='acked'",
                       (now.astimezone(UTC).isoformat(timespec="seconds"), rid))
        return 200
    except sqlite3.OperationalError:  # no outbox yet
        return 404
    finally:
        db.close()


async def _ack(request: web.Request) -> web.Response:
    if request.content_type != "application/json":
        return _no(415, "JSON only.")
    rid = request.match_info["id"]
    m = re.fullmatch(r"(?:alert:)?([0-9]{1,18})", rid)
    status = 409 if rid.startswith("gate:") else 404 if not m else (
        await asyncio.to_thread(ack, request.app[DATA], int(m[1]), datetime.now(UTC)))
    log.warning("app: acknowledge %r -> %d", rid[:40], status)
    if status == 404:
        return _no(404, "No such alert.")
    if status == 409:
        return _no(409, "Only an open P0 or P1 alert can be acknowledged.")
    return web.json_response({"acked": f"J-{int(m[1])}"})


async def _safer(request: web.Request) -> web.Response:
    if request.content_type != "application/json":
        return _no(415, "JSON only.")
    try:
        body = await request.json()
    except ValueError:
        body = None
    to = body.get("to") if isinstance(body, dict) else None
    if to not in SAFER:
        log.warning("app: refused a mode change that isn't safer")
        return _no(400, "The app can only pause or full stop here. Re-arm in the re-arm sheet.")
    data = request.app[DATA]
    changed = trip(data, to, f"app: {to}", request.app[TAPE])
    log.warning("app: safer %s -> %s%s", to, read_mode(data), "" if changed else " (unchanged)")
    return web.json_response({"mode": read_mode(data)})



async def _journal(request: web.Request) -> web.Response:
    path = request.app[DATA] / "state" / "journal.db"
    model = await asyncio.to_thread(
        entries.journal, lambda sql, args=(): render._rows(path, sql, args), datetime.now(UTC))
    return web.json_response(model)


WRITES = {"copy": entries.copy, "took-it": entries.took_it, "skip": entries.skip}


def _journal_write(data: Path, fn, *args):
    j = Journal(data)
    try:
        return fn(j, *args)
    finally:
        j.close()


async def _entries(request: web.Request) -> web.Response:
    """POST /plan/{id}/{copy|took-it|skip}, /fill/{id}/correct, /alert/{id}/rate and /eod."""
    what, key = request.match_info.get("what", "eod"), request.match_info.get("id", "")
    status = 500
    try:
        if request.content_type != "application/json":
            status = 415
            return _no(415, "JSON only.")
        try:
            body = await request.json()
        except ValueError:
            status = 400
            return _no(400, "The body is not JSON.")
        if what == "correct":
            if not re.fullmatch(r"[0-9]{1,18}", key):
                raise LookupError(key)
            fn, args = entries.correct, (int(key), body)
        elif what == "rate":
            m = re.fullmatch(r"(?:alert:)?([0-9]{1,18})", key)
            if not m:
                raise LookupError(key)
            fn, args = entries.rate, (int(m[1]), body)
        elif what == "eod":
            fn, args = entries.eod, (body,)
        else:
            if not analysis.PLAN_ID.fullmatch(key):
                raise LookupError(key)
            fn, args = WRITES[what], (key, body)
        out = await asyncio.to_thread(_journal_write, request.app[DATA], fn, *args)
        status = 200
        return web.json_response(out)
    except entries.Invalid as e:
        status = 400
        return _no(400, str(e))
    except LookupError:
        status = 404
        return _no(404, {"correct": "No such fill.", "rate": "No such alert."}.get(
            what, "No such plan."))
    finally:
        log.warning("app: %s %r -> %d", what, key[:40], status)


def _replay(data: Path, pid: str, body, now: datetime) -> dict:
    opts = timemachine.options(body)  # entries.Invalid: nothing journalled
    j = Journal(data)
    try:
        plan = j.plan(pid)
        if plan is None:
            raise LookupError(pid)
        timemachine.record(j, data, plan, opts, now)
    finally:
        j.close()
    return analysis.timemachine(data, now, plan_id=pid)


async def _timemachine(request: web.Request) -> web.Response:
    """POST /timemachine/{id}: one run, journalled, answered as its view."""
    key, status = request.match_info["id"], 500
    try:
        if request.content_type != "application/json":
            status = 415
            return _no(415, "JSON only.")
        try:
            body = await request.json()
        except ValueError:
            status = 400
            return _no(400, "The body is not JSON.")
        if not analysis.PLAN_ID.fullmatch(key):
            raise LookupError(key)
        model = await asyncio.to_thread(_replay, request.app[DATA], key, body, datetime.now(UTC))
        status = 200
        return web.json_response(model)
    except entries.Invalid as e:
        status = 400
        return _no(400, str(e))
    except LookupError:
        status = 404
        return _no(404, "No such plan.")
    finally:
        log.warning("app: timemachine %r -> %d", key[:40], status)


async def _replay_get(request: web.Request) -> web.Response:
    """GET /replay/{symbol} and /replay/{symbol}/{day}?until=HH:MM&interval= (the second
    journals how far the day has been watched)."""
    data, sym, day = request.app[DATA], request.match_info["symbol"], request.match_info.get(
        "day")
    try:
        if day is None:
            got = await asyncio.to_thread(practice.days, data, sym)
            return web.json_response({"symbol": sym.upper(), "days": got,
                                      "label": practice.LABEL, "disclaimer": render.NOT_ADVICE})
        model = await asyncio.to_thread(_journal_write, data, practice.replay, sym, day,
                                        request.query.get("until"),
                                        request.query.get("interval"))
        return web.json_response(model)
    except entries.Invalid as e:
        return _no(400, str(e))


async def _practice_get(request: web.Request) -> web.Response:
    path = request.app[DATA] / "state" / "journal.db"
    model = await asyncio.to_thread(
        practice.view, lambda sql, args=(): render._rows(path, sql, args), datetime.now(UTC))
    return web.json_response(model)


async def _practice_post(request: web.Request) -> web.Response:
    """POST /practice, /practice/{id}/fill and /practice/fill/{id}/correct."""
    what, key = request.match_info.get("what", "start"), request.match_info.get("id", "")
    status = 500
    try:
        if request.content_type != "application/json":
            status = 415
            return _no(415, "JSON only.")
        try:
            body = await request.json()
        except ValueError:
            status = 400
            return _no(400, "The body is not JSON.")
        if what == "start":
            fn, args = practice.start, (body,)
        else:
            if not re.fullmatch(r"[0-9]{1,18}", key):
                raise LookupError(key)
            fn, args = {"fill": practice.fill, "correct": practice.correct}[what], (int(key), body)
        out = await asyncio.to_thread(_journal_write, request.app[DATA], fn, *args)
        status = 200
        return web.json_response(out)
    except entries.Invalid as e:
        status = 400
        return _no(400, str(e))
    except LookupError:
        status = 404
        return _no(404, "No such practice fill." if what == "correct"
                   else "No such practice session.")
    finally:
        log.warning("app: practice %s %r -> %d", what, key[:40], status)


def _band(app: web.Application, now: datetime) -> dict | None:
    """The market chart Today reads on its own, as of now. None when it can't be answered."""
    try:
        return json.loads(_answer(app, "posture", None, None, now)[0])
    except Exception:
        log.exception("Today saved without its market chart")
        return None


def _save(app: web.Application, *line) -> None:
    """This minute of Today, for good (shown.py). A failure is logged, and no more."""
    try:
        app[SHOWN].save(*line)
    except Exception:
        log.exception("Today not saved")


async def _send(app: web.Application, text: str) -> None:
    for ws in list(app[CLIENTS]):
        with contextlib.suppress(Exception):  # a closing client
            await ws.send_str(text)


async def _push(app: web.Application, saver: ThreadPoolExecutor) -> None:
    last = saved = sending = None
    while True:
        await asyncio.sleep(PUSH_S)
        now, opened = datetime.now(UTC), bool(app[CLIENTS])
        minute = now.replace(second=0, microsecond=0)
        # An app that stopped reading gets no more until it does, but costs no saved minute.
        push = opened and (sending is None or sending.done())
        if not opened:
            last = None
        if not push and minute == saved:
            continue
        try:
            model = await _model(app, now)
            text = json.dumps(model)
        except Exception:  # e.g. the journal briefly locked: the next second retries
            log.exception("render failed")
            continue
        if push and text != last:
            last = text
            sending = asyncio.create_task(_send(app, text))
        if minute != saved:
            saved = minute
            # Read now, not when a slow disk gets to it: no line may hold what came later.
            band = await asyncio.to_thread(_band, app, now)
            saver.submit(_save, app, now, opened, model, band)


async def _pusher(app: web.Application):
    saver = ThreadPoolExecutor(1)  # one minute after the other, and no push waits for it
    task = asyncio.create_task(_push(app, saver))
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    await asyncio.to_thread(saver.shutdown)  # the last minute is written whole


async def _close_clients(app: web.Application) -> None:
    for ws in list(app[CLIENTS]):
        await ws.close(code=WSCloseCode.GOING_AWAY)


async def start(data_dir: Path, prices: dict | None = None, port: int | None = None,
                tape=None):
    """Writes a new token and serves; returns the runner (runner.cleanup() stops it)."""
    app = web.Application(middlewares=[_origin, _auth])
    app[DATA], app[TOKEN], app[PRICES] = Path(data_dir), write_token(data_dir), prices
    app[CLIENTS], app[TAPE], app[CACHE] = set(), tape, {}
    app[SHOWN] = shown.Shown(data_dir)
    app.router.add_get("/today", _today)
    app.router.add_get("/ws", _ws)
    app.router.add_get("/analysis/{view:.+}", _analysis)
    app.router.add_get("/record/{ref}", _record)
    app.router.add_get("/journal", _journal)
    app.router.add_post("/ack/{id}", _ack)
    app.router.add_post("/mode/safer", _safer)
    app.router.add_post("/plan/{id}/{what:copy|took-it|skip}", _entries)
    app.router.add_post("/fill/{id}/{what:correct}", _entries)
    app.router.add_post("/alert/{id}/{what:rate}", _entries)
    app.router.add_post("/eod", _entries)
    app.router.add_post("/timemachine/{id}", _timemachine)
    app.router.add_get("/replay/{symbol}", _replay_get)
    app.router.add_get("/replay/{symbol}/{day}", _replay_get)
    app.router.add_get("/practice", _practice_get)
    app.router.add_post("/practice", _practice_post)
    app.router.add_post("/practice/{id}/{what:fill}", _practice_post)
    app.router.add_post("/practice/fill/{id}/{what:correct}", _practice_post)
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
