"""Delivery: 'ready' outbox rows to the phone, Pushover receipts and the Healthchecks ping.

A P0 acknowledged anywhere but in Pushover itself (the app, or Telegram /ack) gets one
Pushover cancel, so the phone stops repeating it.

P0 goes to Pushover (emergency) and Telegram, P1 to Telegram, held P2 into one hourly
Telegram digest. A channel whose secrets are missing runs DRY-RUN: it writes
"DRY-RUN <channel>: <text>" to logs/alerts.log and still marks the row delivered.
Telegram also answers the phone commands, from TELEGRAM_CHAT_ID only. /plan T is read-only:
the owner's plan for T and its latest rule check, never a draft of one.
"""

import asyncio
import contextlib
import json
import logging
import os
import re
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from powerhouse import collectors, router
from powerhouse.clock import NEW_YORK
from powerhouse.deliver import healthchecks, pushover, telegram
from powerhouse.journal import Journal
from powerhouse.mode import read_modes, spell, trip

TELEGRAM = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
PUSHOVER = ("PUSHOVER_APP_TOKEN", "PUSHOVER_USER_KEY")
HEALTHCHECKS = ("HEALTHCHECKS_PING_URL",)
SECRETS = TELEGRAM + PUSHOVER + HEALTHCHECKS

TICK_S = 5.0
RECEIPT_S = 30.0
DIGEST_S = 3600.0
RETRY_S = 60.0  # a channel that failed rests this long, so a bad key doesn't hammer it
DIGEST_MAX = 15  # rows per digest; the rest wait for the next one
TEXT_MAX = 4000  # Telegram takes 4096 characters
NOT_ADVICE = "Analysis and education, not financial advice."
HELP = "Commands: /ack /mode /mute /plan /quiet /since"
# Never in a push: an order verb, in any case, or a size, P&L or account figure.
BANNED = re.compile(
    r"(?i)\b(buy(s|ing)?|sell(s|ing)?|send(s|ing)?|(trad|plac|execut)(e|es|ed|ing)"
    r"|p&l|pnl|size|account)\b"
)

log = logging.getLogger(__name__)


def _ts(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def _clock(dt: datetime) -> str:
    return dt.astimezone().strftime("%H:%M %Z").strip()


def _duration(text: str) -> timedelta | None:
    m = re.fullmatch(r"(\d{1,3})([mh])", text.lower())
    return m and timedelta(**{"minutes" if m[2] == "m" else "hours": int(m[1])})


def _num(x: float) -> str:
    return f"{x:.8f}".rstrip("0").rstrip(".")


def _alert(row) -> str:
    """The row's text (insert_alert ends it with its J-row); a row without one gets its id."""
    text = row["text"]
    return text if re.search(r"(?m)^J-\d+$", text) else f"{text}\nJ-{row['id']}"


def guard(text: str) -> str:
    """Withholds any line with a banned word, whatever wrote it upstream."""
    lines = text.splitlines()
    safe = ["(line withheld)" if BANNED.search(line) else line for line in lines]
    if safe != lines:
        log.warning("withheld %d line(s) with a banned word", sum(map(str.__ne__, safe, lines)))
    return "\n".join(safe)


class Delivery:
    def __init__(self, data_dir: Path, net, modes_fn, tape=None):
        self.data_dir, self.net, self.modes_fn, self.tape = Path(data_dir), net, modes_fn, tape
        self.tg = tuple(os.environ.get(n) for n in TELEGRAM)
        self.po = tuple(os.environ.get(n) for n in PUSHOVER)
        self.hc = os.environ.get(HEALTHCHECKS[0])
        self.resting: dict[str, float] = {}
        (self.data_dir / "state").mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.data_dir / "state" / "state.db")
        self.db.row_factory = sqlite3.Row
        # Phone state: mute:<T> and quiet hold an end time, since the last /since.
        self.db.execute("CREATE TABLE IF NOT EXISTS phone(key TEXT PRIMARY KEY, ts TEXT)")

    def announce(self) -> None:
        """Which channels run, by secret name only."""
        channels = (("telegram", TELEGRAM), ("pushover", PUSHOVER), ("healthchecks", HEALTHCHECKS))
        for channel, names in channels:
            missing = [n for n in names if not os.environ.get(n)]
            if missing:
                log.warning("%s DRY-RUN: %s missing", channel, ", ".join(missing))
            else:
                log.info("%s on", channel)
        if not self.hc:
            self._dry("healthchecks", "no pings until HEALTHCHECKS_PING_URL is set")

    def _dry(self, channel: str, text: str) -> str:
        stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        (self.data_dir / "logs").mkdir(parents=True, exist_ok=True)
        with open(self.data_dir / "logs" / "alerts.log", "a", encoding="utf-8") as f:
            f.write(f"{stamp} DRY-RUN {channel}: {' / '.join(filter(None, text.splitlines()))}\n")
        return f"dry-run:{channel}"

    def _rested(self, channel: str) -> bool:
        return time.monotonic() >= self.resting.get(channel, 0.0)

    def _failed(self, channel: str) -> None:
        self.resting[channel] = time.monotonic() + RETRY_S

    async def _telegram(self, text: str, silent: bool = False) -> str | None:
        """The channel as the row records it, or None if it failed."""
        text = guard(text)
        if not all(self.tg):
            return self._dry("telegram", text)
        if not self._rested("telegram"):
            return None
        if await telegram.send(self.net, *self.tg, f"{text[:TEXT_MAX]}\n\n{NOT_ADVICE}", silent):
            return "telegram"
        self._failed("telegram")
        return None

    async def _pushover(self, row) -> str | None:
        text = guard(_alert(row))
        if not all(self.po):
            return self._dry("pushover", text)
        if not self._rested("pushover"):
            return None
        receipt = await pushover.emergency(self.net, *self.po, text)
        if not receipt:
            self._failed("pushover")
            return None
        with self.db:
            self.db.execute("UPDATE outbox SET receipt=? WHERE id=?", (receipt, row["id"]))
        return "pushover"

    def _get(self, key: str) -> datetime | None:
        row = self.db.execute("SELECT ts FROM phone WHERE key=?", (key,)).fetchone()
        return datetime.fromisoformat(row[0]) if row else None

    def _put(self, key: str, ts: datetime) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO phone(key, ts) VALUES (?, ?)", (key, _ts(ts)))

    def _until(self, key: str, now: datetime) -> bool:
        end = self._get(key)
        return end is not None and end > now

    async def deliver(self, now: datetime) -> None:
        modes = self.modes_fn()
        if "FULL_STOP" in modes:
            return
        quiet = self._until("quiet", now)
        ready = self.db.execute("SELECT * FROM outbox WHERE status='ready' ORDER BY id")
        for row in ready.fetchall():
            p0 = row["priority"] == "P0"
            if not p0 and row["instrument"] and self._until(f"mute:{row['instrument']}", now):
                with self.db:
                    self.db.execute(
                        "UPDATE outbox SET status='suppressed' WHERE id=?", (row["id"],)
                    )
                continue
            if not p0 and ("PAUSE_ALERTS" in modes or quiet):
                continue  # held until the pause or /quiet ends; P0 always goes
            # A channel that already took this row isn't asked again.
            done = [c for c in (row["channel"] or "").split(",") if c]
            for channel in ("pushover", "telegram") if p0 else ("telegram",):
                if any(d.endswith(channel) for d in done):
                    continue
                if channel == "pushover":
                    sent = await self._pushover(row)
                else:
                    sent = await self._telegram(_alert(row))
                done += [sent] if sent else []
            finished = len(done) == (2 if p0 else 1)
            with self.db:
                # An ack from the app while this row was sending stays an ack.
                self.db.execute(
                    "UPDATE outbox SET channel=?, delivered_ts=?,"
                    " status=CASE status WHEN 'acked' THEN status ELSE ? END WHERE id=?",
                    (
                        ",".join(done) or None,
                        _ts(now) if finished else None,
                        "delivered" if finished else "ready",
                        row["id"],
                    ),
                )

    async def receipts(self, now: datetime) -> None:
        """Marks a P0 acked once its Pushover receipt says so, until the push expires."""
        if not all(self.po):
            return
        since = _ts(now - timedelta(seconds=pushover.EXPIRE_S + RECEIPT_S))
        rows = self.db.execute(
            "SELECT id, receipt FROM outbox WHERE status='delivered' AND receipt IS NOT NULL"
            " AND delivered_ts >= ?",
            (since,),
        ).fetchall()
        for row in rows:
            if await pushover.acked(self.net, self.po[0], row["receipt"]):
                with self.db:
                    self.db.execute(
                        "UPDATE outbox SET status='acked', acked_ts=?"
                        " WHERE id=? AND status='delivered'",
                        (_ts(now), row["id"]),
                    )
                self._put(f"cancel:{row['id']}", now)  # acked on the phone: nothing to stop

    async def cancels(self, now: datetime) -> None:
        """One Pushover cancel for each P0 acked in the app, so the phone stops repeating it."""
        rows = self.db.execute(
            "SELECT id, receipt FROM outbox WHERE status='acked' AND receipt IS NOT NULL"
            " AND acked_ts >= ? AND 'cancel:' || id NOT IN (SELECT key FROM phone)",
            (_ts(now - timedelta(seconds=pushover.EXPIRE_S)),),
        ).fetchall()
        for row in rows:
            await self._cancel(row["id"], row["receipt"], now)

    async def _cancel(self, rid: int, receipt: str, now: datetime) -> None:
        self._put(f"cancel:{rid}", now)  # first: once, even if the call fails
        if all(self.po):
            await pushover.cancel(self.net, self.po[0], receipt)
        else:
            self._dry("pushover", f"cancel J-{rid}")

    async def digest(self, now: datetime) -> None:
        """Held P2 rows in one silent Telegram message, never in quiet hours."""
        if self.modes_fn() & {"FULL_STOP", "PAUSE_ALERTS"} or self._until("quiet", now):
            return
        if router.in_quiet(now, router.quiet_hours(self.data_dir)):
            return
        rows = self.db.execute(
            "SELECT * FROM outbox WHERE status='held' AND priority='P2' ORDER BY id LIMIT ?",
            (DIGEST_MAX,),
        ).fetchall()
        if not rows:
            return
        body = "\n\n".join(_alert(r) for r in rows)
        channel = await self._telegram(f"Digest · {len(rows)} held\n\n{body}", silent=True)
        if channel:
            with self.db:
                self.db.executemany(
                    "UPDATE outbox SET status='delivered', channel=?, delivered_ts=? WHERE id=?",
                    [(channel, _ts(now), r["id"]) for r in rows],
                )

    async def listen(self, stop: asyncio.Event) -> None:
        """Long-polls Telegram and answers commands from the owner's chat only."""
        offset = None
        while not stop.is_set():
            got = await telegram.updates(self.net, self.tg[0], offset)
            if got is None:
                await collectors.wait(stop, RETRY_S)
                continue
            for update in got:
                offset = update["update_id"] + 1
                msg = update.get("message") or {}
                if str((msg.get("chat") or {}).get("id")) != self.tg[1]:
                    log.warning("telegram: ignored a message from another chat")
                    continue
                try:
                    reply = await self.command(msg.get("text") or "", msg.get("date", 0))
                except Exception:  # e.g. the outbox briefly locked: the next command works
                    log.exception("telegram command failed")
                    continue
                await self._telegram(reply)

    async def command(self, text: str, sent: int) -> str:
        """One phone command. `sent` is the message's Unix time."""
        words = text.split()
        cmd = words[0].split("@")[0].lower() if words else ""
        args, now = words[1:], datetime.now(UTC)
        if cmd == "/ack":
            return await self._ack(datetime.fromtimestamp(sent, UTC))
        if cmd == "/mode":
            # The phone only moves safer: it can add PAUSE_ALERTS, never lift a pause.
            if args and args[0].lower() != "pause":
                return "The phone can only pause alerts: /mode pause. Re-arm in the app."
            if args:
                trip(self.data_dir, "PAUSE_ALERTS", "phone: /mode pause", self.tape)
            return f"Mode: {spell(read_modes(self.data_dir))}"  # the file: modes_fn may lag
        if cmd == "/mute":
            span = len(args) == 2 and _duration(args[1])
            if not span or not collectors.TICKER.match(args[0].upper()):
                return "Use /mute T 2h"
            self._put(f"mute:{args[0].upper()}", now + span)
            return f"{args[0].upper()} muted until {_clock(now + span)}. P0 still gets through."
        if cmd == "/plan":
            if len(args) != 1 or not collectors.TICKER.match(args[0].upper()):
                return "Use /plan T"
            return self._plan(args[0].upper())
        if cmd == "/quiet":
            span = len(args) == 1 and _duration(args[0])
            if not span:
                return "Use /quiet 2h"
            self._put("quiet", now + span)
            return f"Quiet until {_clock(now + span)}. Only P0 gets through."
        if cmd == "/since":
            last = self._get("since")
            (n,) = self.db.execute(
                "SELECT count(*) FROM outbox WHERE delivered_ts > ?", (_ts(last) if last else "",)
            ).fetchone()
            self._put("since", now)
            return f"{n} delivered since {_clock(last) if last else 'the start'}."
        return HELP

    def _plan(self, symbol: str) -> str:
        """The latest version of each plan on the symbol, as plan text, and its rule check.

        A plan removed from plans.yaml (invalidated) is left out; one past its expiry_day
        reads "expired". The sizing row stays in the app: push text carries no account
        figures, so the desk's money rows, and a gate reason the push guard would withhold,
        point to the app.
        """
        today = datetime.now(NEW_YORK).date().isoformat()
        with contextlib.closing(Journal(self.data_dir)) as j:
            plans = j.db.execute(
                "SELECT * FROM plans p WHERE symbol = ? AND stage != 'invalidated'"
                " AND version = (SELECT max(version) FROM plans WHERE id = p.id) ORDER BY id",
                (symbol,),
            ).fetchall()
            checks = j.db.execute(
                "SELECT ts, verdict, reasoning FROM calls WHERE kind = 'rule_check'"
                " AND subject = ? ORDER BY id DESC",
                (symbol,),
            ).fetchall()
        if not plans:
            return f"No plan for {symbol}."
        out = []
        for p in plans:
            lo, hi = _num(p["entry_lo"]), _num(p["entry_hi"])
            target = f"  TARGET {_num(p['target'])}" if p["target"] is not None else ""
            expired = p["stage"] == "watching" and p["expiry_day"] < today
            stage = "expired" if expired else p["stage"]
            out += [
                f"{p['id']} · {stage} · expires {p['expiry_day']}",
                "# TEXT ONLY, not sent anywhere",
                f"{p['side']} {symbol} LIMIT {lo if lo == hi else f'{lo}-{hi}'}",
                f"STOP {_num(p['stop'])}{target}",
            ]
            if p["invalidation"]:
                out.append(f"Invalid if: {p['invalidation']}")
            check = next((c for c in checks if json.loads(c["reasoning"])["plan"] == p["id"]), None)
            if check is None:
                out += ["Rule check: not run yet", ""]
                continue
            body = json.loads(check["reasoning"])
            when = datetime.fromisoformat(check["ts"]).astimezone().strftime("%a %d %b %H:%M")
            older = " · an earlier version" if body["version"] != p["version"] else ""
            out.append(f"Rule check · {check['verdict']} · {when}{older}")
            for g in body["gates"]:
                if g["gate"] == "sizing":
                    continue
                unknown = g["reason"] == "earnings date unknown"
                glyph = "!" if unknown else "✓" if g["ok"] else "✕"
                money = g["gate"] in ("max loss", "daily loss", "units", "cash")
                reason = ("details in the app" if money or BANNED.search(g["reason"])
                          else g["reason"])
                out.append(f"{glyph} {g['gate']}: {reason}")
            out.append("")
        return "\n".join(out).strip()

    async def _ack(self, sent: datetime) -> str:
        """Acks the newest P0 that reached the phone before the /ack did."""
        row = self.db.execute(
            "SELECT id, text, receipt FROM outbox WHERE priority='P0' AND status='delivered'"
            " AND delivered_ts <= ? ORDER BY id DESC LIMIT 1",
            (_ts(sent),),
        ).fetchone()
        if row is None:
            return "No P0 waiting for an ack."
        now = datetime.now(UTC)
        with self.db:
            self.db.execute(
                "UPDATE outbox SET status='acked', acked_ts=? WHERE id=?", (_ts(now), row["id"])
            )
        if row["receipt"]:
            await self._cancel(row["id"], row["receipt"], now)
        return f"Acknowledged J-{row['id']}: {row['text'].splitlines()[0]}"


async def run(data_dir: Path, net, stop: asyncio.Event, modes_fn, tape=None) -> None:
    """Every TICK_S until stop: deliver ready rows; receipts every RECEIPT_S; the digest
    every DIGEST_S. modes_fn() returns the active modes; tape journals a phone /mode pause."""
    d = Delivery(data_dir, net, modes_fn, tape)
    d.announce()
    tasks = [asyncio.create_task(healthchecks.run(net, d.hc, stop))] if d.hc else []
    if all(d.tg):
        tasks.append(asyncio.create_task(d.listen(stop)))
    loop = asyncio.get_running_loop()
    next_receipt, next_digest = 0.0, loop.time() + DIGEST_S
    try:
        while True:
            try:
                now = datetime.now(UTC)
                await d.deliver(now)
                await d.cancels(now)  # in every mode: a cancel only quiets the phone
                if loop.time() >= next_receipt:
                    next_receipt = loop.time() + RECEIPT_S
                    await d.receipts(now)
                if loop.time() >= next_digest:
                    next_digest = loop.time() + DIGEST_S
                    await d.digest(now)
            except Exception:  # e.g. the outbox briefly locked; the next tick retries
                log.exception("delivery tick failed")
            if await collectors.wait(stop, TICK_S):
                break
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        d.db.close()
