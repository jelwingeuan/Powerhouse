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
    assert hosts["tradermonty.github.io"] == hosts["raw.githubusercontent.com"] == "tradermonty"
    assert "api.telegram.org" not in hosts
