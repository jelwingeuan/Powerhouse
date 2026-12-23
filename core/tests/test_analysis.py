"""The /analysis posture view on synthetic journals; six goldens are the app's contract.

PH_WRITE_GOLDENS=1 rewrites app/src/contracts/analysis.posture.*.json from these scenarios.
"""

import asyncio
import contextlib
import json
import os
import re
import time as clock
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import aiohttp
import pytest

from powerhouse import analysis, api
from powerhouse.clock import NEW_YORK, add_trading_days
from powerhouse.journal import Journal
from powerhouse.posture import NOT_ENOUGH
from powerhouse.skills import SCRIPTS

NOW = datetime(2026, 12, 1, 14, 42, 7, tzinfo=UTC)  # Tuesday 09:42 in New York
CONTRACTS = Path(__file__).parents[2] / "app" / "src" / "contracts"
BANNED = re.compile(r"(?i)buy|sell|trade|send|execute|place")
ALLOWED, CASH = "new entries allowed", "cash priority"
NO_KEYS = ("2 of 5 inputs · macro regime: no data · market top: no data"
           " · follow-through day: no data")
APP = "tauri://localhost"


def feeds(data: Path, **states) -> None:
    """state/feeds.json as the watchdog writes it, 2 s ago. states: name=(age_s, limit_s, state)."""
    ts = NOW - timedelta(seconds=2)
    doc = {"ts": ts.isoformat(), "session": "regular", "feeds": {
        n: {"last_tick": (ts - timedelta(seconds=a)).isoformat(), "age_s": a, "limit_s": lim,
            "blind": s == "blind", "idle": s == "idle"} for n, (a, lim, s) in states.items()}}
    (data / "state").mkdir(parents=True, exist_ok=True)
    (data / "state" / "feeds.json").write_text(json.dumps(doc))


def calls(data: Path, runs, last=date(2026, 12, 1)) -> Path:
    """runs: (sessions, verdict, ceiling or None), oldest first, ending on `last`; one call
    a session at 08:30 New York, as the core makes it."""
    total = sum(n for n, _, _ in runs)
    days = iter(add_trading_days(last, -k) for k in range(total - 1, -1, -1))
    at = [NOW]
    with contextlib.closing(Journal(data, now=lambda: at[0])) as j:
        for n, verdict, ceiling in runs:
            for _ in range(n):
                at[0] = datetime.combine(next(days), time(8, 30), NEW_YORK)
                why = NO_KEYS if ceiling is None else "5 of 5 inputs · by your posture rule" \
                    f" · ceiling {ceiling}% · band {ceiling}"
                j.record_call("posture", "SPY", verdict, why, [], [], feed_flags={})
    return data


def regular(data: Path) -> Path:
    """90 sessions, 3 flips, every feed fresh."""
    feeds(data, finnhub=(4, 300, "ok"), fmp=(3600, 108000, "ok"), coinbase=(3, 600, "ok"))
    return calls(data, [(20, CASH, 20), (30, ALLOWED, 60), (20, CASH, 30), (10, CASH, 20),
                        (5, ALLOWED, 40), (5, ALLOWED, 60)])


def quiet(data: Path) -> Path:
    feeds(data, finnhub=(4, 300, "ok"), fmp=(3600, 108000, "ok"), coinbase=(3, 600, "ok"))
    return calls(data, [(90, ALLOWED, 60)])


def blind(data: Path) -> Path:
    """SPY's quote feed blind now: the live tail is fogged, the history stays."""
    feeds(data, finnhub=(310, 300, "blind"), fmp=(3600, 108000, "ok"), coinbase=(3, 600, "ok"))
    return calls(data, [(10, CASH, 20), (20, ALLOWED, 40)])


def stale(data: Path) -> Path:
    """No call since Friday's half day: two sessions missing, past the 1-session limit."""
    feeds(data, finnhub=(4, 300, "ok"), fmp=(3600, 108000, "ok"), coinbase=(3, 600, "ok"))
    return calls(data, [(30, ALLOWED, 40)], last=date(2026, 11, 27))


def cold(data: Path) -> Path:
    """The owner's $0 stack today: keyless feeds only, so every call reads not enough data."""
    feeds(data, coinbase=(3, 600, "ok"), kraken=(5, 600, "ok"), halts=(40, 180, "ok"),
          edgar=(65, 180, "idle"))
    return calls(data, [(6, NOT_ENOUGH, None)])


def past(data: Path) -> Path:
    """Signed in to moomoo this morning after six calls without its prices: today's call has a
    verdict, and the 89 sessions before it are worked out from past prices."""
    cold(data)
    calls(data, [(1, ALLOWED, 60)])
    days = {}
    for k in range(89, 0, -1):
        day = add_trading_days(date(2026, 12, 1), -k)
        before = datetime.combine(add_trading_days(day, -1), time(16), NEW_YORK)
        composite, ceiling = (41.0, 37) if k > 50 else (57.0, 59)
        days[day.isoformat()] = {"as_of": before.astimezone(UTC).isoformat(), "missing": [],
                                 "symbols": 35, "tries": 1, "composite": composite, "top": 60,
                                 "ceiling": ceiling}
    (data / "state" / "posture_past.json").write_text(json.dumps(
        {"ts": NOW.isoformat(), "days": days}))
    return data


SCENARIOS = {"regular": regular, "quiet": quiet, "blind": blind, "stale": stale, "cold": cold,
             "past": past}


def golden(name: str) -> dict:
    return json.loads((CONTRACTS / f"analysis.posture.{name}.json").read_bytes())


def strings(x) -> list:
    if isinstance(x, dict):
        return [s for k, v in x.items() for s in (k, *strings(v))]
    if isinstance(x, list):
        return [s for v in x for s in strings(v)]
    return [x] if isinstance(x, str) else []


@pytest.mark.parametrize("name", SCENARIOS)
def test_goldens_round_trip(tmp_path, name):
    model = analysis.posture(SCENARIOS[name](tmp_path), NOW)
    text = json.dumps(model, indent=2, ensure_ascii=False) + "\n"
    path = CONTRACTS / f"analysis.posture.{name}.json"
    if os.environ.get("PH_WRITE_GOLDENS") == "1":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    assert json.loads(text) == model
    assert golden(name) == model


@pytest.mark.parametrize("name", SCENARIOS)
def test_every_point_has_a_source_and_an_age(name):
    model = golden(name)
    as_of = datetime.fromisoformat(model["as_of"])
    for chart in model["charts"]:
        for s in chart["series"]:
            assert len(s["t"]) == len(s["v"]) == len(s["asof"]) == len(s["flag"] or s["v"])
            for i in range(len(s["v"])):
                src = model["sources"][s["srcs"][i] if s["srcs"] else s["src"]]
                assert src["label"] and src["age"]
                assert as_of >= datetime.fromisoformat(s["asof"][i]).astimezone(UTC)
        for m in chart["markers"]:
            assert model["sources"][m["src"]]["label"] and datetime.fromisoformat(m["asof"])


def test_no_string_has_a_banned_word_or_a_raw_skill_id():
    said = [s for name in SCENARIOS for s in strings(golden(name))]
    assert [s for s in said if BANNED.search(s) or any(k in s for k in SCRIPTS)] == []
    assert analysis._guard({"a": ["exposure-coach: failed", "max trades", "Buy it"]}) == {
        "a": ["exposure coach: failed", "max entries", "(withheld)"]}


def test_only_the_live_tail_is_stale_or_blind_and_cold_reads_not_enough_data():
    for name, want in (("blind", 2), ("stale", 1)):
        model = golden(name)
        for s in model["charts"][0]["series"]:
            assert s["flag"][-1] == want and set(s["flag"][:-1]) == {0}
        assert model["sources"]["journal"]["state"] == model["flags"][want]
    assert golden("blind")["banner"] == "Blind · Finnhub · last tick 5m · timing calls off"
    assert golden("stale")["sources"]["journal"]["note"] == "no call after Fri 27 Nov"
    assert golden("stale")["charts"][0]["headline"] == (
        "Stale · last call Fri 27 Nov: new entries allowed, up to 40% · no flips in 30 sessions")
    assert golden("blind")["charts"][0]["headline"] == (
        "Blind · Finnhub: new entries allowed, up to 40% · 1 flip in 30 sessions")
    chart = golden("regular")["charts"][0]
    assert chart["headline"] == "New entries allowed, up to 60% · 3 flips in 90 sessions"
    assert [m["label"] for m in chart["markers"]] == [
        "Cash priority to new entries allowed · ▲ 20% to 60%",
        "New entries allowed to cash priority · ▼ 60% to 30%",
        "Cash priority to new entries allowed · ▲ 20% to 40%"]
    assert golden("quiet")["charts"][0]["markers"] == []
    cold_chart = golden("cold")["charts"][0]
    assert (cold_chart["state"], cold_chart["headline"]) == (
        "empty", "Posture: not enough data on 6 of 6 sessions")
    assert set(cold_chart["series"][0]["v"]) == {None}
    assert set(cold_chart["series"][0]["flag"]) == {3}


def test_sessions_before_the_first_live_verdict_are_worked_out_and_say_so(tmp_path):
    model = golden("past")
    chart = model["charts"][0]
    s, verdict = chart["series"]
    assert s["past"] == [True] * 89 + [False] and s["srcs"] == ["past"] * 89 + ["journal"]
    assert s["v"] == [37] * 39 + [59] * 50 + [60] and s["flag"] is None
    assert set(verdict["v"][:39]) == {CASH} and set(verdict["v"][39:]) == {ALLOWED}
    assert chart["state_text"].endswith(
        " · Before 1 Dec: worked out from past prices, not called live")
    # n, the headline and the flips are the live calls' alone: 6 without a verdict, then 1.
    assert (chart["n"], chart["markers"]) == (6, [])
    assert chart["headline"] == "New entries allowed, up to 60% · no flips in 6 sessions"
    assert model["sources"]["past"]["label"] == "worked out from past prices"
    assert model["sources"]["past"]["licence"]["no_train"] is True
    # The rule is the owner's as it stands now, on the stored scores.
    past(tmp_path)
    (tmp_path / "rules.yaml").write_text("posture: {min_composite: 60}\n")
    again = analysis.posture(tmp_path, NOW)["charts"][0]["series"][1]
    assert set(again["v"][:-1]) == {CASH} and again["v"][-1] == ALLOWED


def test_a_call_that_missed_moomoo_prices_says_the_next_step(tmp_path):
    cold(tmp_path)
    said = "latest call: " + NO_KEYS + " · "
    file = tmp_path / "state" / "moomoo_quota.json"

    def text():
        return analysis.posture(tmp_path, NOW)["charts"][0]["state_text"]

    assert text() == said + "sign in to moomoo OpenD: the rest fills within minutes"
    file.write_text(json.dumps({"opend": "up", "history": {"used": 9, "left": 91}}))
    assert text() == said + ("daily prices are arriving from moomoo: a new call follows"
                             " within minutes")
    file.write_text(json.dumps({"opend": "up", "history": {"used": 100, "left": 0}}))
    assert text() == said + ("moomoo's 7-day history quota is used up: the rest fills as it"
                             " frees up")


def test_a_call_on_moomoo_prices_is_not_blind_with_a_feed_it_did_not_use(tmp_path):
    feeds(tmp_path, finnhub=(310, 300, "blind"), fmp=(200000, 108000, "blind"))
    row = {"source": "moomoo daily bars", "payload": {}}
    with contextlib.closing(Journal(tmp_path, now=lambda: NOW)) as j:
        j.record_call("posture", "SPY", ALLOWED, "5 of 5 inputs · by your posture rule"
                      " · ceiling 60% · band 60", [row], [], feed_flags={})
        assert analysis.posture(tmp_path, NOW)["sources"]["journal"]["state"] == "ok"
        j.record_call("posture", "SPY", ALLOWED, "5 of 5 inputs · by your posture rule"
                      " · ceiling 60% · band 60", [row, {"source": "finnhub quote"}], [],
                      feed_flags={})
    assert analysis.posture(tmp_path, NOW)["sources"]["journal"]["note"] == (
        "posture input blind: Finnhub")


def test_the_ring_runs_on_the_trading_calendar(tmp_path):
    """Friday's 08:30 call stays ok until Tuesday 00:00, so Saturday noon is under a third."""
    src = analysis.posture(stale(tmp_path), datetime(2026, 11, 28, 12, tzinfo=NEW_YORK))
    assert [src["sources"]["journal"][k] for k in ("state", "age", "ring")] == ["ok", "1d", 0.314]
    assert golden("regular")["sources"]["journal"]["ring"] < 0.5
    assert golden("stale")["sources"]["journal"]["ring"] == golden("blind")["sources"][
        "journal"]["ring"] == 1.0


class Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz)


def serve(tmp_path, go):
    async def main():
        runner = await api.start(tmp_path, port=0)
        try:
            url = f"http://127.0.0.1:{runner.addresses[0][1]}"
            token = (tmp_path / "state" / "app.token").read_text()
            async with aiohttp.ClientSession() as s:
                return await go(s, url, {"Authorization": f"Bearer {token}"})
        finally:
            await runner.cleanup()

    return asyncio.run(main())


def test_analysis_takes_the_token_and_the_app_origin_and_answers_304_on_its_etag(
        tmp_path, monkeypatch):
    monkeypatch.setattr(api, "datetime", Frozen)
    quiet(tmp_path)

    async def go(s, url, auth):
        posture = f"{url}/analysis/posture"
        for headers in ({}, {"Authorization": "Bearer " + "0" * 64}):
            async with s.get(posture, headers=headers) as r:
                assert r.status == 401
        async with s.get(posture, headers={**auth, "Origin": "https://example.com"}) as r:
            assert r.status == 403
        async with s.get(posture, headers={**auth, "Origin": APP}) as r:
            assert r.status == 200 and r.headers["Access-Control-Allow-Origin"] == APP
            assert await r.json() == golden("quiet")
            etag = r.headers["ETag"]
        async with s.get(posture, headers={**auth, "If-None-Match": etag}) as r:
            assert (r.status, r.headers["ETag"]) == (304, etag)
        async with s.get(f"{posture}?from=2026-11-30", headers=auth) as r:
            assert (await r.json())["charts"][0]["n"] == 2
        for query in ("?from=2026-13-01", "?from=2026-12-02&to=2026-12-01", "?to=9999-12-31"):
            async with s.get(posture + query, headers=auth) as r:
                assert r.status == 400
        async with s.get(f"{url}/analysis/market", headers={**auth, "Origin": APP}) as r:
            assert r.status == 200 and (await r.json())["view"] == "market"
        for view in ("nope",):
            async with s.get(f"{url}/analysis/{view}", headers=auth) as r:
                assert (r.status, await r.json()) == (404, {"error": "Not built yet."})
        async with s.get(f"{url}/analysis/plan/P-0142", headers=auth) as r:
            assert (r.status, await r.json()) == (404, {"error": "No such plan."})

    serve(tmp_path, go)


def test_the_etag_holds_within_the_minute_while_feeds_json_is_rewritten(tmp_path, monkeypatch):
    class Ticking(datetime):
        at = datetime(2026, 12, 1, 13, 30, 20, tzinfo=UTC)  # 20 s after the 08:30 call

        @classmethod
        def now(cls, tz=None):
            return cls.at.astimezone(tz)

    monkeypatch.setattr(api, "datetime", Ticking)
    quiet(tmp_path)

    async def go(s, url, auth):
        posture = f"{url}/analysis/posture"
        async with s.get(posture, headers=auth) as r:
            assert (await r.json())["sources"]["journal"]["age"] == "0s"  # as of 13:30
            etag = r.headers["ETag"]
        feeds(tmp_path, finnhub=(19, 300, "ok"), fmp=(3600, 108000, "ok"), coinbase=(3, 600, "ok"))
        Ticking.at += timedelta(seconds=25)
        async with s.get(posture, headers={**auth, "If-None-Match": etag}) as r:
            assert (r.status, r.headers["ETag"]) == (304, etag)

    serve(tmp_path, go)


def test_a_view_is_computed_off_the_event_loop(tmp_path, monkeypatch):
    def slow(data, now, frm=None, to=None):
        clock.sleep(0.5)
        return {"view": "posture"}

    monkeypatch.setitem(analysis.VIEWS, "posture", slow)

    async def go(s, url, auth):
        async def fetch():
            async with s.get(f"{url}/analysis/posture", headers=auth) as r:
                return r.status

        loop = asyncio.get_running_loop()
        task = asyncio.create_task(fetch())
        gaps, last = [], loop.time()
        while not task.done():
            await asyncio.sleep(0.01)
            gaps.append(loop.time() - last)
            last = loop.time()
        assert await task == 200
        assert sum(gaps) >= 0.5 and max(gaps) < 0.25  # the loop kept turning meanwhile

    serve(tmp_path, go)
