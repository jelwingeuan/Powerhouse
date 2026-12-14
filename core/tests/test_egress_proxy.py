"""The skill egress proxy against a local stub host: no live network."""

import asyncio

from powerhouse import egress_proxy, skills

# A fixture skill that fetches each URL it is given with urllib, as the skills' clients do.
FETCH = """import json, os, sys, urllib.error, urllib.request
end = sys.argv.index("--output-dir")
got = {}
for url in sys.argv[1:end]:
    try:
        got[url] = urllib.request.urlopen(url, timeout=10).read().decode()
    except urllib.error.HTTPError as e:
        got[url] = e.code
    except OSError as e:  # a refused CONNECT: "Tunnel connection failed: 403 Forbidden"
        got[url] = str(e)
open(os.path.join(sys.argv[end + 1], "uptrend_analysis_1.json"), "w").write(json.dumps(got))
"""


def test_a_skill_reaches_a_listed_host_through_the_proxy_and_no_other(tmp_path, monkeypatch):
    script = tmp_path / "skills" / "uptrend-analyzer" / "scripts" / "uptrend_analyzer.py"
    script.parent.mkdir(parents=True)
    script.write_text(FETCH, encoding="utf-8")

    async def stub(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\nConnection: close\r\n\r\nrows!")
        await writer.drain()
        writer.close()

    async def go():
        server = await asyncio.start_server(stub, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        proxy = egress_proxy.EgressProxy({"127.0.0.1": "stub"})
        monkeypatch.setattr(skills, "PROXY", await proxy.start())
        urls = [f"http://127.0.0.1:{port}/data.csv", f"http://localhost:{port}/data.csv",
                "https://query1.finance.yahoo.com/v8/finance/chart/SPY"]
        try:
            r = await asyncio.to_thread(
                skills.run, tmp_path / "skills", "uptrend-analyzer", urls, tmp_path / "run")
        finally:
            proxy.close()
            server.close()
        return urls, r, proxy.counts

    urls, r, counts = asyncio.run(go())
    assert r["ok"], r
    listed, unlisted, yahoo = (r["data"][u] for u in urls)
    assert listed == "rows!"
    assert unlisted == 403
    assert "403 Forbidden" in yahoo  # refused at CONNECT, before any lookup or connection
    assert counts == {"stub": 1}


def test_skills_may_reach_the_feed_and_skill_hosts_but_not_the_alert_channels():
    hosts = egress_proxy.hosts()
    assert hosts["financialmodelingprep.com"] == "fmp"
    assert hosts["tradermonty.github.io"] == hosts["raw.githubusercontent.com"] == "monty"
    assert "api.telegram.org" not in hosts


def test_skills_never_reach_loopback_where_opend_and_the_core_api_listen():
    hosts = egress_proxy.hosts()
    assert not {"127.0.0.1", "localhost", "::1", "[::1]"} & set(hosts)  # moomoo's OpenD host

    async def go():
        proxy = egress_proxy.EgressProxy(hosts)
        port = (await proxy.start()).rpartition(":")[2]
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", int(port))
            writer.write(b"CONNECT 127.0.0.1:11111 HTTP/1.1\r\nHost: 127.0.0.1:11111\r\n\r\n")
            reply = await reader.read()
            writer.close()
        finally:
            proxy.close()
        return reply, proxy.counts

    reply, counts = asyncio.run(go())
    assert reply.startswith(b"HTTP/1.1 403 Forbidden") and not counts


def test_the_loopback_guard_holds_whatever_the_lists_say():
    assert all(map(egress_proxy._loopback, ["127.0.0.1", "127.8.9.10", "::1", "[::1]",
                                            "localhost", "api.localhost"]))
    assert not any(map(egress_proxy._loopback, ["10.0.0.1", "financialmodelingprep.com"]))
