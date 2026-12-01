"""The app's API on a loopback port: token checks, /today and the /ws push."""

import asyncio
import os
import stat

import aiohttp
import pytest

from powerhouse import api, render
from powerhouse.mode import set_mode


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
