"""The /analysis plan view and /record on synthetic seeded data; five goldens are the app's
contract. PH_WRITE_GOLDENS=1 rewrites app/src/contracts/analysis.plan.*.json.
"""

import contextlib
import json
import math
import os
import random
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from powerhouse import analysis, api
from powerhouse.collectors import moomoo_history
from powerhouse.compact import compact_closed_days
from powerhouse.journal import Journal
from powerhouse.skills import SCRIPTS
from powerhouse.tape import Tape
from test_analysis import APP, BANNED, CONTRACTS, Frozen, feeds, serve, strings

NOW = datetime(2026, 12, 1, 14, 42, tzinfo=UTC)  # the API serves a view at the minute
OK = {"coinbase": (3, 600, "ok"), "kraken": (5, 600, "ok")}
# A verdict under 3/3 failed the earnings gate, whose reason is the core's own.
def gates(verdict: str) -> list[dict]:
    late = not verdict.endswith("3/3")
    return [{"gate": g, "ok": not (late and g == "earnings"),
             "reason": "reports Tue 08 Dec · 5 trading days" if late and g == "earnings" else "ok"}
            for g in ("discipline", "drawdown", "earnings")]


def ts(day: date, hh: int, mm: int = 0) -> str:
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=UTC).isoformat()


def plan_yaml(data: Path, j: Journal, at: list, when: str, **p) -> None:
    at[0] = datetime.fromisoformat(when)
    (data / "plans.yaml").write_text(json.dumps([p]))  # JSON is YAML
    j.sync_plans()


def ticks(data: Path, symbol: str, days: int, last: date, seed: int) -> None:
    """Four Coinbase ticks a UTC day for `days` days to `last` (today's up to 14:00); every
    25th day comes from Kraken alone."""
    rnd = random.Random(seed)
    tape = Tape(data)
    for k in range(days):
        day = last - timedelta(days=days - 1 - k)
        source, name = ("kraken", symbol.replace("-", "/")) if k % 25 == 7 else (
            "coinbase", symbol)
        field = "last" if source == "kraken" else "price"
        for hh in (0, 6, 12, 14) if day == last else (0, 6, 12, 23):
            price = round(61000 + 1200 * math.sin(k / 9) + rnd.uniform(-300, 300), 2)
            tape.append(source, "ticker", name, ts(day, hh, 5), {field: price},
                        ts(day, hh, 6))
    tape.close()


def journal(data: Path, plan: dict, written: str, checks=(), override=None, edit=None):
    at = [NOW]
    with contextlib.closing(Journal(data, now=lambda: at[0])) as j:
        plan_yaml(data, j, at, written, **plan)
        if edit:
            plan_yaml(data, j, at, edit[0], **{**plan, **edit[1]})
        for when, verdict in checks:
            at[0] = datetime.fromisoformat(when)
            j.record_call("rule_check", plan["symbol"], verdict, json.dumps(
                {"plan": plan["id"], "version": 2, "gates": gates(verdict)}), [], [],
                feed_flags={})
        if override:
            at[0] = datetime.fromisoformat(override)
            j.record_override(plan["id"], "earnings", "Synthetic reason, long enough to keep.")


def events(data: Path, symbol: str) -> None:
    """A filing (by a synthetic CIK map), a halt and two versions of an earnings date."""
    (data / "cache" / "sec").mkdir(parents=True, exist_ok=True)
    (data / "cache" / "sec" / "company_tickers.json").write_text(json.dumps(
        {"0": {"cik_str": 900001, "ticker": symbol, "title": "Example Holdings"}}))
    tape = Tape(data)
    tape.append("edgar", "getcurrent", "0000900001", "2026-11-24T21:05:00+00:00", {
        "id": "urn:example:0000900001-26-000042", "form": "8-K", "title": "8-K - EXAMPLE",
        "summary": "Item 2.02: Results<br>Item 9.01: Exhibits"}, "2026-11-24T21:06:40+00:00")
    tape.append("halts", "tradehalts", symbol, "2026-11-19T14:47:12+00:00", {
        "IssueSymbol": symbol, "HaltDate": "11/19/2026", "HaltTime": "09:47:12.000",
        "ReasonCode": "LUDP", "ResumptionTradeTime": ""}, "2026-11-19T14:47:14+00:00")
    tape.append("halts", "tradehalts", symbol, "2026-11-19T14:47:12+00:00", {
        "IssueSymbol": symbol, "HaltDate": "11/19/2026", "HaltTime": "09:47:12.000",
        "ReasonCode": "LUDP", "ResumptionTradeTime": "09:52:12"}, "2026-11-19T14:53:00+00:00")
    for received, day in (("2026-11-23T10:00:00+00:00", "2026-12-07"),
                          ("2026-11-30T10:00:00+00:00", "2026-12-08")):
        tape.append("finnhub", "earnings", symbol, None, {
            "symbol": symbol, "date": day, "hour": "amc", "year": 2026, "quarter": 4}, received)
    tape.close()


BTC = {"id": "P-0201", "symbol": "BTC-USD", "entry": [60500, 61200], "stop": 58800,
       "target": 65500, "invalidation": "58000", "expiry_day": "2026-12-10",
       "thesis": "Synthetic thesis: a base under the zone."}
ETH = {"id": "P-0202", "symbol": "ETH-USD", "entry": [60000, 60400], "stop": 59000,
       "invalidation": "a close under the base", "expiry_day": "2026-12-09"}


def regular(data: Path) -> str:
    """A crypto plan, 120 daily bars (some from Kraken, older days in Parquet), every marker."""
    feeds(data, **OK)
    ticks(data, "BTC-USD", 120, date(2026, 12, 1), seed=1)
    compact_closed_days(data, date(2026, 11, 1))
    journal(data, BTC, "2026-11-20T21:10:00+00:00",
            checks=[("2026-11-30T21:12:00+00:00", "rules 3/3"),
                    ("2026-12-01T13:31:02+00:00", "rules 2/3")],
            override="2026-12-01T13:35:00+00:00",
            edit=("2026-11-30T21:10:00+00:00", {"target": 66000}))
    events(data, "BTC-USD")
    return "P-0201"


def quiet(data: Path) -> str:
    feeds(data, **OK)
    ticks(data, "ETH-USD", 30, date(2026, 12, 1), seed=2)
    journal(data, ETH, "2026-11-25T21:00:00+00:00")
    return "P-0202"


def blind(data: Path) -> str:
    """Both crypto price feeds blind: the last bar is fogged, the rest stay."""
    feeds(data, coinbase=(700, 600, "blind"), kraken=(650, 600, "blind"))
    ticks(data, "ETH-USD", 30, date(2026, 12, 1), seed=2)
    journal(data, ETH, "2026-11-25T21:00:00+00:00")
    return "P-0202"


def stale(data: Path) -> str:
    """No tick since Friday: past a day's limit, so the last bar is hatched."""
    feeds(data, **OK)
    ticks(data, "ETH-USD", 30, date(2026, 11, 27), seed=2)
    journal(data, ETH, "2026-11-25T21:00:00+00:00")
    return "P-0202"


def cold(data: Path) -> str:
    """A US plan on the $0 stack: no Finnhub, so no price source; markers still come."""
    feeds(data, coinbase=(3, 600, "ok"), kraken=(5, 600, "ok"), halts=(40, 180, "ok"),
          edgar=(65, 180, "idle"))
    journal(data, {"id": "P-0203", "symbol": "EXMP", "entry": [4.1, 4.3], "stop": 3.8,
                   "expiry_day": "2026-12-11"}, "2026-11-26T22:00:00+00:00")
    events(data, "EXMP")
    return "P-0203"


def fired(data: Path) -> str:
    """A US plan whose level trigger fired at 09:35 (rules.yaml opens the window then): the
    desk block and its ticket. The 09:35 bar is still forming at NOW and stays out."""
    feeds(data, finnhub=(1, 60, "ok"), **OK)
    (data / "rules.yaml").write_text(
        "desk: {budget: 10000, max_loss_usd: 50, no_entries_before: '09:35'}\n")
    tape = Tape(data)
    for minute, price in ((0, 362.5), (2, 363.9), (4, 364.18), (6, 365.2), (11, 365.0)):
        at = datetime(2026, 12, 1, 14, 30 + minute, 30, tzinfo=UTC).isoformat()
        tape.append("finnhub", "trade", "EXMP", at, {"p": price, "s": "EXMP", "v": 100}, at)
    tape.close()
    journal(data, {"id": "P-0204", "symbol": "EXMP", "entry": 364.18, "stop": 358.32,
                   "target": 370.04, "expiry_day": "2026-12-11", "flat_by": "15:55",
                   "trigger": {"setup": "level", "level": 364, "interval": "5m"}},
            "2026-12-01T13:00:00+00:00")
    return "P-0204"


SCENARIOS = {"regular": regular, "quiet": quiet, "blind": blind, "stale": stale, "cold": cold,
             "fired": fired}


def golden(name: str) -> dict:
    return json.loads((CONTRACTS / f"analysis.plan.{name}.json").read_bytes())


@pytest.mark.parametrize("name", SCENARIOS)
def test_goldens_round_trip(tmp_path, name):
    model = analysis.plan(tmp_path, NOW, plan_id=SCENARIOS[name](tmp_path))
    text = json.dumps(model, indent=2, ensure_ascii=False) + "\n"
    path = CONTRACTS / f"analysis.plan.{name}.json"
    if os.environ.get("PH_WRITE_GOLDENS") == "1":
        path.write_bytes(text.encode("utf-8"))
    assert json.loads(text) == model
    assert golden(name) == model


@pytest.mark.parametrize("name", SCENARIOS)
def test_every_point_and_marker_has_a_source_an_asof_and_a_ref(name):
    model = golden(name)
    as_of = datetime.fromisoformat(model["as_of"])
    chart = model["charts"][0]
    for s in chart["series"]:
        n = len(s["t"])
        assert all(len(s[k]) == n for k in ("o", "h", "l", "c", "asof", "refs"))
        assert len(s["srcs"] or s["t"]) == len(s["flag"] or s["t"]) == n
        for i in range(n):
            src = model["sources"][s["srcs"][i] if s["srcs"] else s["src"]]
            assert src["label"] and src["age"] and analysis.REF.fullmatch(s["refs"][i])
            assert as_of >= datetime.fromisoformat(s["asof"][i])
    for m in chart["markers"] + model["levels"]:
        assert model["sources"][m["src"]]["label"] and analysis.REF.fullmatch(m["ref"])
        assert as_of >= datetime.fromisoformat(m["asof"])


def test_no_string_has_a_banned_word_or_a_raw_skill_id():
    said = [s for name in SCENARIOS for s in strings(golden(name))]
    assert [s for s in said if BANNED.search(s) or any(k in s for k in SCRIPTS)] == []
    assert all(golden(n)["disclaimer"] == "Analysis and education, not financial advice."
               for n in SCENARIOS)


def test_a_fired_trigger_has_a_desk_block_and_a_plain_ticket():
    assert golden("fired")["desk"] == {
        "trigger": {"setup": "level", "status": "fired", "at": "2026-12-01T14:35:00+00:00",
                    "at_ny": "2026-12-01T09:35:00-05:00", "price": 364.18,
                    "ref": golden("fired")["desk"]["trigger"]["ref"],
                    "why": "the 9:30 bar closed above your level 364"},
        "flat_by": "15:55", "ticket": "LONG 8 EXMP · stop 358.32 · target 370.04 · flat by 15:55"}
    assert analysis.REF.fullmatch(golden("fired")["desk"]["trigger"]["ref"])
    assert all(golden(n)["desk"] is None for n in SCENARIOS if n != "fired")


def test_the_regular_plan_has_every_marker_kind_levels_and_mixed_sources():
    model = golden("regular")
    chart = model["charts"][0]
    s = chart["series"][0]
    assert (chart["n"], len(s["t"]), s["t"][0], s["t"][-1]) == (120, 120, "2026-08-04",
                                                                "2026-12-01")
    assert set(s["srcs"]) == {"coinbase", "kraken"} and s["flag"] is None
    assert [(m["kind"], m["label"]) for m in chart["markers"]] == [
        ("halt", "halt · volatility pause"), ("journal", "plan written"),
        ("filing", "8-K item 2.02, 9.01"), ("journal", "plan edited, version 2"),
        ("journal", "rule check, rules 3/3"), ("journal", "rule check, rules 2/3"),
        ("override", "override, earnings gate"), ("earnings", "earnings, after the close")]
    assert [m["failed"] for m in chart["markers"] if "failed" in m] == [
        ["earnings gate · reports Tue 08 Dec · 5 trading days"]]
    assert chart["markers"][-1]["t"] == "2026-12-08"  # the newer calendar entry, ahead
    assert chart["x"] == {"kind": "day", "from": "2025-12-01", "to": "2026-12-10"}
    kinds = {lv["kind"]: lv for lv in model["levels"]}
    assert kinds["invalidation"]["value"] == 58000.0 and kinds["stop"]["breached"] is False
    assert kinds["target"]["value"] == 66000.0 and kinds["stop"]["ref"] == "plan:P-0201@2"
    assert model["rail"]["pos"] is None and model["rail"]["atr"] > 0
    assert (model["plan"]["written"], model["plan"]["edited"], model["plan"]["expires"]) == (
        "2026-11-20T21:10:00+00:00", 1, "2026-12-10")
    assert "price" not in json.dumps(model["plan"])  # the live price is /today's


def test_only_the_live_tail_is_blind_or_stale_and_cold_has_no_price_source():
    for name, want in (("blind", 2), ("stale", 1)):
        model = golden(name)
        s = model["charts"][0]["series"][0]
        assert s["flag"][-1] == want and set(s["flag"][:-1]) == {0}
        assert model["sources"][s["src"]]["state"] == model["flags"][want]
    assert golden("blind")["charts"][0]["headline"].startswith("Blind · Coinbase, Kraken · ")
    assert golden("stale")["charts"][0]["headline"].startswith("Stale · last bar Fri 27 Nov · ")
    chart = golden("cold")["charts"][0]
    assert (chart["state"], chart["headline"], chart["n"]) == ("empty", "EXMP: no price source", 0)
    assert golden("cold")["sources"]["finnhub"]["note"] == "no price source"
    assert {m["kind"] for m in chart["markers"]} == {"journal", "filing", "halt", "earnings"}
    eth = golden("quiet")["levels"]
    assert [lv["value"] for lv in eth if lv["kind"] == "invalidation"] == [None]


def test_a_crypto_plan_with_no_ticks_yet_reads_no_history_yet(tmp_path):
    feeds(tmp_path, **OK)
    journal(tmp_path, ETH, "2026-11-25T21:00:00+00:00")
    chart = analysis.plan(tmp_path, NOW, plan_id="P-0202")["charts"][0]
    assert (chart["state"], chart["headline"]) == ("empty", "ETH-USD: no history yet")
    with pytest.raises(LookupError):
        analysis.plan(tmp_path, NOW, plan_id="P-9999")


def test_plan_and_record_take_the_token_and_the_app_origin(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "datetime", Frozen)
    regular(tmp_path)
    model = golden("regular")
    coin = next(r for r, s in zip(model["charts"][0]["series"][0]["refs"],
                                  model["charts"][0]["series"][0]["srcs"]) if s == "coinbase")
    refs = {m["kind"]: m["ref"] for m in model["charts"][0]["markers"]}

    async def go(s, url, auth):
        view = f"{url}/analysis/plan/P-0201"
        async with s.get(view, headers={**auth, "Origin": APP}) as r:
            assert r.status == 200 and await r.json() == model
        for bad in ("P-9999", "..%2Fx", "P 1"):
            async with s.get(f"{url}/analysis/plan/{bad}", headers=auth) as r:
                assert (r.status, await r.json()) == (404, {"error": "No such plan."})
        rec = f"{url}/record/{refs['filing']}"
        for headers in ({}, {"Authorization": "Bearer " + "0" * 64}):
            async with s.get(rec, headers=headers) as r:
                assert r.status == 401
        async with s.get(rec, headers={**auth, "Origin": "https://example.com"}) as r:
            assert r.status == 403
        async with s.get(rec, headers={**auth, "Origin": APP}) as r:
            body = await r.json()
            assert r.status == 200 and r.headers["Access-Control-Allow-Origin"] == APP
            assert (body["source"], body["feed"], body["as_of"], body["note"]) == (
                "SEC EDGAR", "current filings", "2026-11-24T21:05:00+00:00", None)
            assert body["payload"]["form"] == "8-K" and len(body["sha256"]) == 64
            assert body["received_ts"] == "2026-11-24T21:06:40+00:00"
        async with s.get(f"{url}/record/{refs['halt']}", headers=auth) as r:
            assert (await r.json())["feed"] == "halts list"  # the raw name trips the guard
        async with s.get(f"{url}/record/{coin}", headers=auth) as r:
            body = await r.json()
            assert body["payload"] is None and body["note"].startswith("not shown: the Coinbase")
            assert body["sha256"].startswith(coin.rsplit(":", 1)[1])
        async with s.get(f"{url}/record/{refs['override']}", headers=auth) as r:
            body = await r.json()
            assert body["payload"]["gate"] == "earnings" and body["source"] == "your journal"
        for ref in ("J-1", "plan:P-0201@1"):
            async with s.get(f"{url}/record/{ref}", headers=auth) as r:
                assert r.status == 200 and (await r.json())["ref"] == ref
        for ref, status in (("J-99999", 404), ("plan:P-0201@9", 404), ("override:7", 404),
                            ("tape:coinbase:2026-11-30:" + "0" * 16, 404),
                            ("tape:coinbase:2026-13-30:" + "0" * 16, 404),
                            ("tape:fmp:2026-11-30:" + "0" * 16, 400), ("J-1x", 400),
                            ("tape:coinbase:2026-11-30:abc", 400)):
            async with s.get(f"{url}/record/{ref}", headers=auth) as r:
                assert r.status == status, ref

    serve(tmp_path, go)


@pytest.mark.parametrize("side, stop, day, want", [
    ("LONG", 95.0, 27, True),    # a later day's low at the stop
    ("LONG", 95.0, 25, False),   # the day it was written doesn't count
    ("SHORT", 105.0, 27, True),  # a later day's high at the stop
])
def test_the_stop_is_crossed_only_on_a_whole_day_after_the_plan(tmp_path, side, stop, day, want):
    feeds(tmp_path, **OK)
    tape = Tape(tmp_path)
    for d in range(24, 31):
        tape.append("coinbase", "ticker", "ETH-USD", f"2026-11-{d}T12:00:00+00:00",
                    {"price": 100.0}, f"2026-11-{d}T12:00:01+00:00")
    tape.append("coinbase", "ticker", "ETH-USD", f"2026-11-{day}T13:00:00+00:00",
                {"price": stop}, f"2026-11-{day}T13:00:01+00:00")
    tape.close()
    journal(tmp_path, {"id": "P-0204", "symbol": "ETH-USD", "side": side, "entry": [100, 101],
                       "stop": stop, "expiry_day": "2026-12-09"}, "2026-11-25T21:00:00+00:00")
    model = analysis.plan(tmp_path, NOW, plan_id="P-0204")
    stop_level = next(lv for lv in model["levels"] if lv["kind"] == "stop")
    assert stop_level["breached"] is want
    assert ("your stop was crossed" in model["charts"][0]["headline"]) is want


def test_moomoos_daily_history_fills_the_chart_and_the_tape_only_the_days_it_lacks(tmp_path):
    journal(tmp_path, {"id": "P-1", "symbol": "EXMP", "entry": [9, 10], "stop": 8},
            "2026-11-20T15:00:00+00:00")
    feeds(tmp_path, moomoo=(3, 600, "ok"))
    tape = Tape(tmp_path)
    for day in (date(2026, 11, 30), date(2026, 12, 1)):  # Monday's session, joined late; today's
        tape.append("moomoo", "snapshot", "EXMP", ts(day, 14, 40), {"last_price": 12.0},
                    ts(day, 14, 40))
    tape.close()
    cold = analysis.plan(tmp_path, NOW, plan_id="P-1")
    assert cold["charts"][0]["n"] == 2
    folder = tmp_path / moomoo_history.DAILY
    folder.mkdir(parents=True)
    before = analysis.stamp(tmp_path)
    time.sleep(0.05)  # Windows' file times move in steps of 16 ms
    (folder / "EXMP.json").write_text(json.dumps({"symbol": "EXMP", "ts": NOW.isoformat(), "bars": [
        {"date": d, "open": 10, "high": 11, "low": 7.5, "close": 10.5, "volume": 1,
         "printed": [11, 7.5]}
        for d in ("2026-11-25", "2026-11-27", "2026-11-30")]}))
    assert analysis.stamp(tmp_path) != before  # the app's cached answer is built again
    a = analysis.plan(tmp_path, NOW, plan_id="P-1")
    (chart,), (s,) = a["charts"], a["charts"][0]["series"]
    assert s["t"] == ["2026-11-25", "2026-11-27", "2026-11-30", "2026-12-01"]
    assert s["c"] == [10.5, 10.5, 10.5, 12.0] and s["refs"][:3] == [None] * 3 and s["refs"][3]
    assert s["asof"][1] == "2026-11-27T18:00:00+00:00"  # a half day's close, 13:00 in New York
    assert chart["headline"] == "EXMP: 4 days since Wed 25 Nov · your stop was crossed"
    later = analysis.plan(tmp_path, datetime(2027, 1, 4, 15, tzinfo=UTC), plan_id="P-1")
    assert "since Wed 25 Nov 2026" in later["charts"][0]["headline"]  # last year's says so
    assert a["sources"]["moomoo"]["feed"] == analysis.ADJUSTED
    assert a["sources"]["moomoo"]["state"] == "ok"


def test_a_dividend_never_reads_as_your_stop_crossed(tmp_path):
    """The chart is adjusted, your stop isn't: a low of 90.40 stays above 90 after a $1 dividend."""
    journal(tmp_path, {"id": "P-1", "symbol": "EXMP", "entry": [94, 95], "stop": 90},
            "2026-11-20T15:00:00+00:00")
    feeds(tmp_path, moomoo=(3, 600, "ok"))
    folder = tmp_path / moomoo_history.DAILY
    folder.mkdir(parents=True)
    for printed, crossed in (([94.0, 90.4], False), ([94.0, 89.9], True), (None, False)):
        bar = {"date": "2026-11-25", "open": 92, "high": 93, "low": 89.4, "close": 92, "volume": 1}
        (folder / "EXMP.json").write_text(json.dumps({
            "symbol": "EXMP", "ts": NOW.isoformat(),
            "bars": [bar | {"printed": printed}]}))
        a = analysis.plan(tmp_path, NOW, plan_id="P-1")
        assert ("your stop was crossed" in a["charts"][0]["headline"]) is crossed
        assert a["charts"][0]["series"][0]["l"] == [89.4]
