"""The app's API on a loopback port: token checks, /today and the /ws push."""

import asyncio
import contextlib
import os
import sqlite3
import stat
from types import SimpleNamespace

import aiohttp
import pytest

from powerhouse import api, render
from powerhouse.mode import read_mode, set_mode
from powerhouse.router import insert_alert, open_outbox

APP = "tauri://localhost"


def test_api_needs_the_token_and_pushes_the_model_on_ws(tmp_path):
    async def go():
        runner = await api.start(tmp_path, port=0)
        try:
            url = f"http://127.0.0.1:{runner.addresses[0][1]}"
            token = (tmp_path / "state" / "app.token").read_text()
            async with aiohttp.ClientSession() as s:
                for headers in ({}, {"Authorization": "Bearer " + "0" * 64},
                                {"Authorization": token}):
                    async with s.get(f"{url}/today", headers=headers) as r:
                        assert r.status == 401
                async with s.get(f"{url}/today", headers={"Authorization": f"Bearer {token}"}) as r:
                    assert r.status == 200
                    assert (await r.json())["disclaimer"] == render.NOT_ADVICE
                # A header is no way in on /ws, and neither is a wrong subprotocol.
                for kw in ({"headers": {"Authorization": f"Bearer {token}"}},
                           {"protocols": ("0" * 64,)}):
                    with pytest.raises(aiohttp.WSServerHandshakeError) as e:
                        await s.ws_connect(f"{url}/ws", **kw)
                    assert e.value.status == 401
                async with s.ws_connect(f"{url}/ws", protocols=(token,)) as ws:
                    assert ws.protocol == token
                    assert (await ws.receive_json(timeout=5))["mode"]["label"] == "RUN"
                    set_mode(tmp_path, "FULL_STOP", "test")
                    async with asyncio.timeout(5):
                        while (await ws.receive_json())["mode"]["label"] != "FULL_STOP":
                            pass
        finally:
            await runner.cleanup()
        return token

    token = asyncio.run(go())
    assert len(token) == 64 and int(token, 16) >= 0
    if os.name == "posix":
        assert stat.S_IMODE((tmp_path / "state" / "app.token").stat().st_mode) == 0o640


def test_the_token_is_a_new_file_never_written_through_a_link(tmp_path):
    (tmp_path / "state").mkdir()
    victim = tmp_path / "victim"
    victim.write_text("keep")
    try:
        (tmp_path / "state" / "app.token").symlink_to(victim)
    except OSError:  # Windows without the symlink privilege
        pytest.skip("no symlinks here")
    token = api.write_token(tmp_path)
    path = tmp_path / "state" / "app.token"
    assert not path.is_symlink() and path.read_text() == token
    assert victim.read_text() == "keep"


def writes(tmp_path, go, tape=None):
    """Runs go(post, s, url, token) against a started API; post(path, body, **headers)."""
    async def main():
        runner = await api.start(tmp_path, port=0, tape=tape)
        try:
            url = f"http://127.0.0.1:{runner.addresses[0][1]}"
            token = (tmp_path / "state" / "app.token").read_text()
            async with aiohttp.ClientSession() as s:
                async def post(path, body=None, **headers):
                    headers = {"Authorization": f"Bearer {token}", **headers}
                    async with s.post(url + path, json=body, headers=headers) as r:
                        got = r.content_type == "application/json" and await r.json()
                        return r.status, got, r.headers
                await go(post, s, url, token)
        finally:
            await runner.cleanup()

    asyncio.run(main())


def test_ack_takes_the_token_and_the_app_origin_and_clears_only_an_open_alert(tmp_path):
    db = open_outbox(tmp_path)
    p0 = insert_alert(db, "P0", "plan", "AAPL", "stop breached at 189.4", "your plan P-9",
                      "Finnhub", 4)
    p2 = insert_alert(db, "P2", "filing", "MSFT", "S-3", "on your watchlist", "SEC EDGAR", 4)
    db.close()

    async def go(post, s, url, token):
        async with s.post(f"{url}/ack/{p0}", json={}) as r:
            assert r.status == 401
        status, _, _ = await post(f"/ack/{p0}", {}, Origin="https://example.com")
        assert status == 403
        # The webview's CORS preflight carries no token: answered for the app's origin only.
        async with s.options(f"{url}/ack/{p0}", headers={
                "Origin": APP, "Access-Control-Request-Method": "POST"}) as r:
            assert r.status == 204 and r.headers["Access-Control-Allow-Origin"] == APP
        async with s.options(f"{url}/mode/safer", headers={
                "Origin": "http://localhost:1420", "Access-Control-Request-Method": "POST"}) as r:
            assert r.status == 403 and "Access-Control-Allow-Origin" not in r.headers
        async with s.post(f"{url}/ack/{p0}", data="{}",
                          headers={"Authorization": f"Bearer {token}"}) as r:
            assert r.status == 415  # JSON only
        assert (await post("/ack/999", {}))[0] == 404
        for rid in (p2, "gate:P-12"):
            assert (await post(f"/ack/{rid}", {}))[0] == 409
        today = {"Authorization": f"Bearer {token}"}
        async with s.get(f"{url}/today", headers=today) as r:
            assert [n["ack"] for n in (await r.json())["needs_you"]] == [True]
        for rid in (f"alert:{p0}", p0):  # the Needs you id or the outbox id; twice is fine
            status, body, headers = await post(f"/ack/{rid}", {}, Origin=APP)
            assert (status, body) == (200, {"acked": f"J-{p0}"})
            assert headers["Access-Control-Allow-Origin"] == APP
        async with s.get(f"{url}/today", headers=today) as r:
            model = await r.json()
        assert model["needs_you"] == [] and model["flyout"]["p0"] is None

    writes(tmp_path, go)
    with contextlib.closing(sqlite3.connect(tmp_path / "state" / "state.db")) as db:
        status, acked_ts = db.execute("SELECT status, acked_ts FROM outbox WHERE id=?",
                                      (p0,)).fetchone()
    assert status == "acked" and acked_ts


def test_mode_safer_only_adds_a_pause_or_stops(tmp_path):
    set_mode(tmp_path, "PAUSE_LLM", "test")

    async def go(post, s, url, token):
        assert (await post("/mode/safer", {"to": "PAUSE_ALERTS"}, Origin=APP))[:2] == (
            200, {"mode": "PAUSE_ALERTS+PAUSE_LLM"})  # pauses stack
        for body in ({"to": "RUN"}, {"to": "pause_llm"}, ["FULL_STOP"], {}):
            status, reply, _ = await post("/mode/safer", body)
            assert status == 400 and "re-arm sheet" in reply["error"]
        assert read_mode(tmp_path) == "PAUSE_ALERTS+PAUSE_LLM"
        assert (await post("/mode/safer", {"to": "FULL_STOP"}))[:2] == (
            200, {"mode": "FULL_STOP"})
        assert (await post("/mode/safer", {"to": "PAUSE_ALERTS"}))[:2] == (
            200, {"mode": "FULL_STOP"})  # never out of FULL_STOP

    taped = []
    writes(tmp_path, go, SimpleNamespace(append=lambda *a: taped.append(a)))
    assert [a[4] for a in taped] == [  # each change journalled with its reason, once
        {"event": "mode", "mode": "PAUSE_ALERTS+PAUSE_LLM", "reason": "app: PAUSE_ALERTS"},
        {"event": "mode", "mode": "FULL_STOP", "reason": "app: FULL_STOP"}]
