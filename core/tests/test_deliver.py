"""Delivery against local Telegram, Pushover and Healthchecks stubs: no live network."""

import asyncio
import contextlib
import json
import logging
import re
import sqlite3
import time
from datetime import UTC, datetime, timedelta

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from powerhouse import __main__ as core
from powerhouse import api, deliver, router
from powerhouse.deliver import healthchecks, pushover, telegram
from powerhouse.journal import Journal
from powerhouse.mode import read_modes
from powerhouse.net import Net, RefusedHost

TOKEN, CHAT, STRANGER = "123456:t0ken-under-test", "-100987654321", "666"
APP, USER, CHECK = "app-t0ken-under-test", "user-k3y-under-test", "c0ffee00-check"
# Checked with its own pattern, not deliver.BANNED: any word starting with an order verb.
ORDER_OR_MONEY = re.compile(r"(?i)\b(buy|sell|trade|send|execute|place)|p&l|pnl|\bsize\b|account")


class Phone:
    """The three services on one local server, recording what reaches them."""

    def __init__(self):
        self.sent, self.pushes, self.cancels, self.pings, self.updates = [], [], [], [], []
        self.acked = False
        self.status = 200

    def routes(self):
        return [
            web.post("/bot{token}/sendMessage", self.send_message),
            web.get("/bot{token}/getUpdates", self.get_updates),
            web.post("/1/messages.json", self.push),
            web.get("/1/receipts/{receipt}.json", self.receipt),
            web.post("/1/receipts/{receipt}/cancel.json", self.cancel),
            web.get(f"/ping/{CHECK}", self.ping),
        ]

    async def send_message(self, request):
        assert request.match_info["token"] == TOKEN
        self.sent.append(await request.json())
        return web.json_response({"ok": True}, status=self.status)

    async def get_updates(self, request):
        if not self.updates:
            await asyncio.sleep(0.05)
        got, self.updates = self.updates, []
        return web.json_response({"ok": True, "result": got}, status=self.status)

    async def push(self, request):
        self.pushes.append(dict(await request.post()))
        receipt = f"R{len(self.pushes)}"
        return web.json_response({"status": 1, "receipt": receipt}, status=self.status)

    async def receipt(self, request):
        assert request.query["token"] == APP
        return web.json_response({"status": 1, "acknowledged": int(self.acked)})

    async def cancel(self, request):
        self.cancels.append(request.match_info["receipt"])
        return web.json_response({"status": 1})

    async def ping(self, request):
        self.pings.append(time.monotonic())
        return web.Response(text="OK")


@contextlib.asynccontextmanager
async def serving(phone, monkeypatch, keys=deliver.SECRETS):
    """Starts the stubs and sets the named secrets; the others are missing (DRY-RUN)."""
    app = web.Application()
    app.add_routes(phone.routes())
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    host = f"http://127.0.0.1:{server.port}"
    monkeypatch.setattr(telegram, "API", host)
    monkeypatch.setattr(pushover, "API", f"{host}/1")
    values = dict(zip(deliver.SECRETS, (TOKEN, CHAT, APP, USER, f"{host}/ping/{CHECK}")))
    for name in deliver.SECRETS:
        if name in keys:
            monkeypatch.setenv(name, values[name])
        else:
            monkeypatch.delenv(name, raising=False)
    try:
        yield
    finally:
        await server.close()


@contextlib.asynccontextmanager
async def delivering(data_dir, modes=frozenset, net=None):
    net, stop = net or Net({"127.0.0.1"}), asyncio.Event()
    task = asyncio.create_task(deliver.run(data_dir, net, stop, modes))
    try:
        yield
    finally:
        stop.set()
        await asyncio.wait_for(task, 5)
        await net.close()


async def until(cond, timeout=5.0):
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


def add(data_dir, priority, instrument, event, status, text="on your watchlist") -> int:
    with contextlib.closing(router.open_outbox(data_dir)) as db:
        rid = router.insert_alert(db, priority, "test", instrument, event, text, "halts", 4)
        with db:
            db.execute("UPDATE outbox SET status=? WHERE id=?", (status, rid))
    return rid


def row(data_dir, rid) -> dict:
    with contextlib.closing(sqlite3.connect(data_dir / "state" / "state.db")) as db:
        db.row_factory = sqlite3.Row
        return dict(db.execute("SELECT * FROM outbox WHERE id=?", (rid,)).fetchone())


def update(n, chat, text):
    msg = {"chat": {"id": int(chat)}, "date": int(time.time()), "text": text}
    return {"update_id": n, "message": msg}


def body(sent) -> str:
    return sent["text"].removesuffix(f"\n\n{deliver.NOT_ADVICE}")


@pytest.fixture(autouse=True)
def fast(monkeypatch, tmp_path):
    (tmp_path / "config.yaml").write_text('quiet_hours: "00:00-00:00"')  # never quiet
    for name, seconds in (("TICK_S", 0.02), ("RECEIPT_S", 0.05), ("RETRY_S", 0.05)):
        monkeypatch.setattr(deliver, name, seconds)


def test_egress_hosts_join_the_allowlist_and_nothing_else_does():
    async def go():
        net = Net(set())
        assert {"api.telegram.org", "api.pushover.net", "hc-ping.com"} <= net.allowlist
        try:
            with pytest.raises(RefusedHost):
                await net.post("https://orders.example.com/v2/orders", "x")
        finally:
            await net.close()

    asyncio.run(go())


def test_dry_run_without_secrets_logs_each_push_and_marks_it_delivered(tmp_path, monkeypatch):
    monkeypatch.setattr(deliver, "DIGEST_S", 0.05)
    for name in deliver.SECRETS:
        monkeypatch.delenv(name, raising=False)
    p0 = add(tmp_path, "P0", "AAPL", "halt", "ready")
    p1 = add(tmp_path, "P1", "MSFT", "near entry", "ready")
    p2 = add(tmp_path, "P2", "NVDA", "8-K 2.02", "held")

    class NoNet:
        async def get(self, *a, **kw):
            raise AssertionError("a DRY-RUN channel used the network")

        post = get

        async def close(self):
            pass

    async def go():
        async with delivering(tmp_path, net=NoNet()):
            await until(lambda: {row(tmp_path, r)["status"] for r in (p0, p1, p2)} == {"delivered"})

    asyncio.run(go())
    assert row(tmp_path, p0)["channel"] == "dry-run:pushover,dry-run:telegram"
    assert row(tmp_path, p1)["channel"] == row(tmp_path, p2)["channel"] == "dry-run:telegram"
    lines = (tmp_path / "logs" / "alerts.log").read_text(encoding="utf-8").splitlines()
    assert [line.split(" ", 1)[1] for line in lines] == [
        "DRY-RUN healthchecks: no pings until HEALTHCHECKS_PING_URL is set",
        f"DRY-RUN pushover: AAPL · halt / on your watchlist / halts · 4s / J-{p0}",
        f"DRY-RUN telegram: AAPL · halt / on your watchlist / halts · 4s / J-{p0}",
        f"DRY-RUN telegram: MSFT · near entry / on your watchlist / halts · 4s / J-{p1}",
        f"DRY-RUN telegram: Digest · 1 held / NVDA · 8-K 2.02 / on your watchlist"
        f" / halts · 4s / J-{p2}",
    ]


def test_p0_goes_to_pushover_and_telegram_and_a_phone_ack_marks_it_acked(tmp_path, monkeypatch):
    phone = Phone()
    p0 = add(tmp_path, "P0", "AAPL", "halt", "ready")

    async def go():
        async with serving(phone, monkeypatch), delivering(tmp_path):
            await until(lambda: row(tmp_path, p0)["status"] == "delivered")
            assert row(tmp_path, p0)["status"] == "delivered"  # not acked before the phone says so
            phone.acked = True
            await until(lambda: row(tmp_path, p0)["status"] == "acked")

    asyncio.run(go())
    text = f"AAPL · halt\non your watchlist\nhalts · 4s\nJ-{p0}"
    assert phone.pushes == [
        {"token": APP, "user": USER, "message": text, "priority": "2", "retry": "120",
         "expire": "10800"}
    ]
    assert [(s["chat_id"], body(s), s["disable_notification"]) for s in phone.sent] == [
        (CHAT, text, False)
    ]
    r = row(tmp_path, p0)
    assert (r["channel"], r["receipt"]) == ("pushover,telegram", "R1") and r["acked_ts"]


def test_an_ack_in_the_app_cancels_the_phone_repeats_once(tmp_path, monkeypatch):
    p0 = add(tmp_path, "P0", "AAPL", "halt", "ready")

    class Racing(Phone):
        async def send_message(self, request):  # Pushover took it; Telegram is next
            assert api.ack(tmp_path, p0, datetime.now(UTC)) == 200  # as POST /ack does
            return await super().send_message(request)

    phone = Racing()

    async def go():
        async with serving(phone, monkeypatch), delivering(tmp_path):
            await until(lambda: phone.cancels)
            await asyncio.sleep(0.2)  # ten more ticks: no second cancel

    asyncio.run(go())
    assert phone.cancels == ["R1"]
    r = row(tmp_path, p0)  # the delivery the ack raced kept it
    assert (r["status"], r["channel"], r["receipt"]) == ("acked", "pushover,telegram", "R1")


def test_without_pushover_keys_an_app_ack_logs_a_dry_run_cancel(tmp_path, monkeypatch):
    for name in deliver.SECRETS:
        monkeypatch.delenv(name, raising=False)
    p0 = add(tmp_path, "P0", "AAPL", "halt", "delivered")
    with contextlib.closing(router.open_outbox(tmp_path)) as db, db:
        db.execute("UPDATE outbox SET receipt='R1' WHERE id=?", (p0,))
    api.ack(tmp_path, p0, datetime.now(UTC))

    async def go():
        d = deliver.Delivery(tmp_path, None, frozenset)
        try:
            for _ in range(2):
                await d.cancels(datetime.now(UTC))
        finally:
            d.db.close()

    asyncio.run(go())
    lines = (tmp_path / "logs" / "alerts.log").read_text(encoding="utf-8").splitlines()
    assert [line.split(" ", 1)[1] for line in lines] == [f"DRY-RUN pushover: cancel J-{p0}"]


def test_phone_commands_answer_the_owner_chat_only_and_only_move_safer(tmp_path, monkeypatch):
    (tmp_path / "MODE").write_text("PAUSE_LLM", encoding="utf-8")
    old, new, unseen = (add(tmp_path, "P0", t, "halt", "delivered") for t in ("A", "B", "C"))
    with contextlib.closing(router.open_outbox(tmp_path)) as db, db:
        now = datetime.now(UTC)
        past, future = now - timedelta(minutes=1), now + timedelta(hours=1)
        for rid, ts in ((old, past), (new, past), (unseen, future)):  # unseen: not on the phone yet
            db.execute(
                "UPDATE outbox SET delivered_ts=?, receipt=? WHERE id=?",
                (ts.isoformat(timespec="seconds"), f"R-{rid}", rid),
            )
    phone = Phone()
    phone.updates = [
        update(1, STRANGER, "/mode pause"),
        update(2, CHAT, "/mode"),
        update(3, CHAT, "/ack"),
        update(4, CHAT, "/mode pause"),
        update(5, CHAT, "/mode run"),
        update(6, CHAT, "hello"),
    ]

    cached = frozenset({"PAUSE_LLM"})  # as the core passes it: the modes of its last tick

    async def go():
        async with serving(phone, monkeypatch), delivering(tmp_path, lambda: cached):
            await until(lambda: len(phone.sent) == 5)

    asyncio.run(go())
    assert {s["chat_id"] for s in phone.sent} == {CHAT}
    assert [body(s) for s in phone.sent] == [
        "Mode: PAUSE_LLM",  # the stranger's /mode pause did nothing
        f"Acknowledged J-{new}: B · halt",
        "Mode: PAUSE_ALERTS+PAUSE_LLM",
        "The phone can only pause alerts: /mode pause. Re-arm in the app.",
        "Commands: /ack /mode /mute /plan /quiet /since",
    ]
    assert read_modes(tmp_path) == {"PAUSE_ALERTS", "PAUSE_LLM"}
    statuses = [row(tmp_path, r)["status"] for r in (old, new, unseen)]
    assert statuses == ["delivered", "acked", "delivered"]
    assert phone.cancels == [f"R-{new}"]  # the phone stops repeating it


def test_mute_holds_a_ticker_quiet_holds_all_but_p0_and_since_counts(tmp_path, monkeypatch):
    for name in deliver.SECRETS:
        monkeypatch.delenv(name, raising=False)
    muted = add(tmp_path, "P1", "MSFT", "near entry", "ready")
    other = add(tmp_path, "P1", "AAPL", "near entry", "ready")
    p0 = add(tmp_path, "P0", "MSFT", "halt", "ready")

    async def go():
        d = deliver.Delivery(tmp_path, None, frozenset)
        try:
            assert (await d.command("/mute msft 2h", 0)).startswith("MSFT muted until ")
            assert await d.command("/mute MSFT", 0) == "Use /mute T 2h"
            assert (await d.command("/quiet 30m", 0)).startswith("Quiet until ")
            await d.deliver(datetime.now(UTC))
            assert [row(tmp_path, r)["status"] for r in (muted, other, p0)] == [
                "suppressed", "ready", "delivered"
            ]
            assert await d.command("/since", 0) == "1 delivered since the start."
            assert (await d.command("/since", 0)).startswith("0 delivered since ")
        finally:
            d.db.close()

    asyncio.run(go())


def test_plan_shows_the_owner_plan_and_its_rule_check_read_only(tmp_path, monkeypatch):
    for name in deliver.SECRETS:
        monkeypatch.delenv(name, raising=False)
    plans = tmp_path / "plans.yaml"
    p1 = ("- {id: P-1, symbol: EXMP, entry: [148, 150.25], stop: 140, target: 170,"
          " expiry_day: 2099-12-15}\n")
    p2 = "- {id: P-2, symbol: EXMP, entry: 151, stop: 145, expiry_day: 2026-11-30}\n"
    p3 = "- {id: P-3, symbol: EXMP, entry: 152, stop: 146}\n"
    gates = [  # as with no account_size in rules.yaml, the default
        {"gate": "discipline", "ok": False,
         "reason": "size is not confirmed within plan; market_regime artifact not provided"},
        {"gate": "drawdown", "ok": False, "reason": "set account_size in rules.yaml"},
        {"gate": "earnings", "ok": False, "reason": "earnings date unknown"},
        {"gate": "sizing", "ok": False, "reason": "set account_size and risk_pct in rules.yaml"},
    ]
    with contextlib.closing(Journal(tmp_path)) as j:
        plans.write_text(p1 + p2 + p3)
        j.sync_plans()
        plans.write_text(p1 + p2)  # P-3 removed: invalidated, left out
        j.sync_plans()
        reasoning = json.dumps({"plan": "P-1", "version": 1, "gates": gates})
        j.record_call("rule_check", "EXMP", "rules 0/3", reasoning, [], [])

    async def go():
        d = deliver.Delivery(tmp_path, None, frozenset)
        try:
            return [await d.command(t, 0) for t in ("/plan exmp", "/plan ZZZZ", "/plan")]
        finally:
            d.db.close()

    text, none, usage = asyncio.run(go())
    lines = text.splitlines()
    assert lines[:4] == [
        "P-1 · watching · expires 2099-12-15",
        "# TEXT ONLY, not sent anywhere",
        "LONG EXMP LIMIT 148-150.25",
        "STOP 140  TARGET 170",
    ]
    assert lines[4].startswith("Rule check · rules 0/3 · ")
    assert lines[5:] == [
        "✕ discipline: details in the app",  # the guard would withhold "size"
        "✕ drawdown: set account_size in rules.yaml",
        "! earnings: earnings date unknown",
        "",
        "P-2 · expired · expires 2026-11-30",
        "# TEXT ONLY, not sent anywhere",
        "LONG EXMP LIMIT 151",
        "STOP 145",
        "Rule check: not run yet",
    ]  # the sizing row stays in the app
    assert deliver.guard(text) == text  # no line withheld
    assert not ORDER_OR_MONEY.search(text.replace("account_size", ""))  # a key name, no figure
    assert (none, usage) == ("No plan for ZZZZ.", "Use /plan T")
    with contextlib.closing(sqlite3.connect(tmp_path / "state" / "journal.db")) as db:
        assert db.execute("SELECT count(*) FROM plans").fetchone()[0] == 4  # nothing drafted
        assert db.execute("SELECT count(*) FROM calls").fetchone()[0] == 1


def test_plan_keeps_the_desk_money_rows_in_the_app(tmp_path, monkeypatch):
    for name in deliver.SECRETS:
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "plans.yaml").write_text("- {id: P-1, symbol: EXMP, entry: 150, stop: 140}\n")
    gates = [
        {"gate": "max loss", "ok": True,
         "reason": "8 units x $5.86 = $46.88 at the stop · your max loss $50.00"},
        {"gate": "daily loss", "ok": True, "reason": "at 08:30 New York: $0.00 at the stop today"
                                                     " plus $46.88 for this one = $46.88"},
        {"gate": "entries a day", "ok": True, "reason": "at 08:30 New York: 0 of 3 entries today"},
        {"gate": "units", "ok": True, "reason": "8 units, bound by max loss"},
        {"gate": "cash", "ok": True, "reason": "8 units x $364.18 = $2,913.44 of $9,000.00"},
    ]
    with contextlib.closing(Journal(tmp_path)) as j:
        j.sync_plans()
        j.record_call("rule_check", "EXMP", "rules 5/5",
                      json.dumps({"plan": "P-1", "version": 1, "gates": gates}), [], [])

    async def go():
        d = deliver.Delivery(tmp_path, None, frozenset)
        try:
            return await d.command("/plan EXMP", 0)
        finally:
            d.db.close()

    text = asyncio.run(go())
    assert "✓ max loss: details in the app" in text
    assert "✓ entries a day: at 08:30 New York: 0 of 3 entries today" in text
    assert "$" not in text and "units," not in text and "units x" not in text


def test_the_digest_waits_out_the_configured_quiet_hours(tmp_path, monkeypatch):
    for name in deliver.SECRETS:
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "config.yaml").write_text('quiet_hours: "22:00-07:00"')
    p2 = add(tmp_path, "P2", "NVDA", "8-K 2.02", "held")

    async def go():
        d = deliver.Delivery(tmp_path, None, frozenset)
        try:
            await d.digest(datetime(2026, 11, 30, 23, 0).astimezone())  # 23:00 OS local time
            assert row(tmp_path, p2)["status"] == "held"
            await d.digest(datetime(2026, 12, 1, 8, 0).astimezone())
            assert row(tmp_path, p2)["status"] == "delivered"
        finally:
            d.db.close()

    asyncio.run(go())


def test_held_p2_rows_go_out_as_one_silent_digest(tmp_path, monkeypatch):
    monkeypatch.setattr(deliver, "DIGEST_S", 0.05)
    p2 = [add(tmp_path, "P2", t, "8-K 2.02", "held") for t in ("AAPL", "MSFT", "NVDA")]
    p1 = add(tmp_path, "P1", "AMD", "near entry", "held")  # held for quiet hours: not digest
    phone = Phone()

    async def go():
        async with serving(phone, monkeypatch), delivering(tmp_path):
            await until(lambda: all(row(tmp_path, r)["status"] == "delivered" for r in p2))

    asyncio.run(go())
    [digest] = phone.sent
    assert digest["disable_notification"] is True
    assert body(digest).startswith("Digest · 3 held\n\nAAPL · 8-K 2.02\n")
    assert all(f"\nJ-{r}" in digest["text"] for r in p2)
    assert row(tmp_path, p1)["status"] == "held"


def test_healthchecks_pings_on_schedule_in_every_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(healthchecks, "PING_S", 0.1)
    p0 = add(tmp_path, "P0", "AAPL", "halt", "ready")
    phone = Phone()

    async def go():
        keys = ("HEALTHCHECKS_PING_URL",)
        async with serving(phone, monkeypatch, keys), delivering(tmp_path, lambda: {"FULL_STOP"}):
            await until(lambda: len(phone.pings) >= 4)

    asyncio.run(go())
    gaps = [b - a for a, b in zip(phone.pings, phone.pings[1:])]
    assert all(0.09 <= g < 1.0 for g in gaps), gaps
    assert row(tmp_path, p0)["status"] == "ready"  # FULL_STOP: nothing is delivered


def test_no_push_text_carries_an_order_verb_or_a_size_or_p_and_l(tmp_path, monkeypatch):
    monkeypatch.setattr(deliver, "DIGEST_S", 0.05)
    p0 = add(tmp_path, "P0", "BTC", "Coinbase Advanced Trade gap", "ready", "P&L -1,200")
    p1 = add(tmp_path, "P1", "MSFT", "near entry", "ready", "position size 300\nplan copied")
    p2 = add(tmp_path, "P2", "NVDA", "8-K 2.02", "held", "account value 50,000")
    phone = Phone()
    phone.updates = [update(1, CHAT, "/mode"), update(2, CHAT, "/ack"), update(3, CHAT, "hi")]

    async def go():
        async with serving(phone, monkeypatch), delivering(tmp_path):
            await until(lambda: len(phone.sent) == 6 and row(tmp_path, p2)["status"] == "delivered")

    asyncio.run(go())
    texts = [s["text"] for s in phone.sent] + [p["message"] for p in phone.pushes]
    assert len(texts) == 7 and not [t for t in texts if ORDER_OR_MONEY.search(t)]
    assert phone.pushes[0]["message"] == f"(line withheld)\n(line withheld)\nhalts · 4s\nJ-{p0}"
    assert any(f"(line withheld)\nplan copied\nhalts · 4s\nJ-{p1}" in t for t in texts)


def test_secrets_never_reach_the_logs(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_SECRET_NAMES", ",".join(deliver.SECRETS))  # as phd sets it
    phone = Phone()
    phone.status = 500  # every call fails, so every warning path logs
    phone.updates = [update(1, CHAT, "/ack")]
    add(tmp_path, "P0", "AAPL", "halt", "ready")
    log = logging.getLogger("powerhouse")

    async def go():
        async with serving(phone, monkeypatch):
            handler, level = core.log_handler(tmp_path), log.level
            log.addHandler(handler)
            log.setLevel(logging.INFO)
            try:
                async with delivering(tmp_path):
                    await until(lambda: phone.pushes and phone.sent and phone.pings)
                # A bot token logged in a URL is masked even when no name lists it.
                log.warning("GET https://api.telegram.org/bot987:unl1sted-t0ken/getUpdates")
            finally:
                log.removeHandler(handler)
                log.setLevel(level)
                handler.close()

    asyncio.run(go())
    text = (tmp_path / "logs" / "core.log").read_text(encoding="utf-8")
    assert "telegram on" in text and "pushover HTTP 500" in text
    assert "/bot[REDACTED]/getUpdates" in text
    for secret in (TOKEN, CHAT, APP, USER, CHECK, "unl1sted-t0ken"):
        assert secret not in text, secret
