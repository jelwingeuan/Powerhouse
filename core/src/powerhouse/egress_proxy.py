"""Loopback egress proxy: skill scripts reach the network only through the core's allowlist.

skills.run points HTTPS_PROXY and HTTP_PROXY at it, so requests, urllib and httpx in a skill
come through here (a raw socket would not; none of the skills opens one). A CONNECT (https)
or a GET (http) to a host in feeds.yaml or in egress.yaml's skills list is passed through,
paced as its vendor by the core's limiter and counted per vendor (per connection: a
kept-alive tunnel carries several requests). Anything else gets 403, so a skill's Yahoo
fallback and every order host fail closed. Only host and status are logged, never a path,
which can carry a key.
"""

import asyncio
import ipaddress
import logging
from collections import Counter
from urllib.parse import urlsplit

import yaml

from powerhouse.feeds import load_feeds
from powerhouse.net import EGRESS

log = logging.getLogger(__name__)

TIMEOUT_S = 30
HEAD_MAX = 65536


def _loopback(host: str) -> bool:
    host = host.strip("[]")
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def hosts() -> dict[str, str]:
    """{host: vendor} a skill may reach: the feeds' hosts and egress.yaml's skills hosts.

    Not the core's service hosts: a skill has no business with the alert channels. Not an
    exception feed's hosts, and never a loopback host: OpenD and the core's API listen there.
    """
    listed = yaml.safe_load(EGRESS.read_text(encoding="utf-8")).get("skills") or []
    allow = {s["host"]: s["vendor"] for s in listed}
    allow |= {h: name for name, c in load_feeds().items() if not c.get("exception")
              for h in c["hosts"]}
    return {h.lower(): v for h, v in allow.items() if not _loopback(h.lower())}


def _reply(writer: asyncio.StreamWriter, status: str) -> None:
    writer.write(f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except OSError:  # either side reset
        pass
    finally:
        writer.close()


class EgressProxy:
    def __init__(self, allow: dict[str, str], pace=None):
        """allow: {host: vendor}. pace: the core client's async per-vendor limiter."""
        self.allow, self.pace = allow, pace
        self.counts: Counter[str] = Counter()
        self.server: asyncio.Server | None = None

    async def start(self) -> str:
        """Listens on an ephemeral loopback port; returns the proxy URL."""
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", 0, limit=HEAD_MAX)
        return f"http://127.0.0.1:{self.server.sockets[0].getsockname()[1]}"

    def close(self) -> None:
        if self.server is not None:
            self.server.close()
            self.server.close_clients()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        host, status = "?", 400
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), TIMEOUT_S)
            line, _, rest = head.partition(b"\r\n")
            method, target, version = line.decode("latin-1").split(" ")
            if method == "CONNECT":
                host, _, port = target.rpartition(":")
                first = b""
            elif method == "GET" and target.startswith("http://"):
                url = urlsplit(target)
                host, port = url.hostname or "", url.port or 80
                path = (url.path or "/") + (f"?{url.query}" if url.query else "")
                keep = [h for h in rest.split(b"\r\n")
                        if h and not h.lower().startswith((b"proxy-", b"connection:"))]
                first = b"\r\n".join([f"GET {path} {version}".encode(), *keep,
                                      b"Connection: close", b"", b""])
            else:
                raise ValueError(method)
            host = host.lower()
            vendor = self.allow.get(host)
            if vendor is None:
                status = 403
                _reply(writer, "403 Forbidden")
                return
            if self.pace:
                await self.pace(vendor)
            self.counts[vendor] += 1
            try:
                up_r, up_w = await asyncio.wait_for(
                    asyncio.open_connection(host, int(port)), TIMEOUT_S)
            except (OSError, TimeoutError):
                status = 502
                _reply(writer, "502 Bad Gateway")
                return
            status = 200
            if first:
                up_w.write(first)
            else:
                writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await asyncio.gather(_pipe(reader, up_w), _pipe(up_r, writer))
        except (ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError,
                TimeoutError, OSError):
            if status == 400:
                _reply(writer, "400 Bad Request")
        finally:
            log.info("skill egress %s %d", host, status)
            writer.close()
