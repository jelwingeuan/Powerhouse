"""The Health screen's model (health_view.py) and the quality report (quality.py).

PH_WRITE_GOLDENS=1 rewrites app/src/contracts/health.*.json from these scenarios.
"""

import asyncio
import json
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import aiohttp
import pytest

from powerhouse import api, health_view, quality
from powerhouse import shown as record

NOW = datetime(2026, 12, 1, 14, 42, 7, tzinfo=UTC)  # Tuesday 09:42 in New York
CONTRACTS = Path(__file__).parents[2] / "app" / "src" / "contracts"
BANNED = re.compile(r"(?i)buy|sell|trade|send|execute|place")
APP = "tauri://localhost"
FIX = "sign in to OpenD again"
BARS = ["K_1M", "QUOTE", "TICKER"]


def feeds(data: Path, off=(), **states) -> None:
    """state/feeds.json as the watchdog writes it, 2 s ago. states: name=(age_s, limit_s, state)."""
    ts = NOW - timedelta(seconds=2)
    doc = {"ts": ts.isoformat(), "session": "regular", "off": list(off), "feeds": {
        n: {"last_tick": None if s == "starting" else (ts - timedelta(seconds=a)).isoformat(),
            "age_s": a, "limit_s": lim, "blind": s == "blind", "idle": s == "idle",
            "starting": s == "starting", "fix": FIX if s == "blind" else None}
        for n, (a, lim, s) in states.items()}}
    (data / "state").mkdir(parents=True, exist_ok=True)
    (data / "state" / "feeds.json").write_text(json.dumps(doc))


def quota(data: Path, at: datetime, opend="up", sub=(9, 291), hist=(2, 98), allocation=(),
          missed=()) -> None:
    """state/moomoo_quota.json as the moomoo collector writes it."""
    doc = {"ts": at.isoformat(), "opend": opend,
           "subscription": sub and {"used": sub[0], "left": sub[1]},
           "history": hist and {"used": hist[0], "left": hist[1], "symbols": [
               {"code": c, "ts": (at - timedelta(days=k + 1)).isoformat()}
               for k, c in enumerate(("HK.00700", "US.AAPL")[:hist[0]])]},
           "allocation": [{"symbol": s, "subtypes": BARS, "why": w} for s, w in allocation],
           "missed": [{"symbol": s, "why": w} for s, w in missed]}
    (data / "state").mkdir(parents=True, exist_ok=True)
    (data / "state" / "moomoo_quota.json").write_text(json.dumps(doc))


def shown(data: Path, at: datetime) -> None:
    """state/shown.json as shown.py writes it with each minute of Today it saves."""
    (data / "state" / "shown.json").write_text(json.dumps({"ts": at.isoformat()}))


def cold(data: Path) -> Path:
    """Keyless feeds only, one still starting: no quota read and no quality report yet."""
    feeds(data, off=("edgar", "fred", "finnhub", "fmp"), coinbase=(3, 600, "ok"),
          kraken=(5, 600, "starting"), halts=(40, 180, "idle"))
    return data


def regular(data: Path) -> Path:
    """OpenD up, three symbols live; yesterday one watchlist name missed the push quota."""
    feeds(data, finnhub=(4, 300, "ok"), moomoo=(25, 600, "ok"), coinbase=(3, 600, "ok"))
    quota(data, NOW - timedelta(days=1), sub=(300, 0), allocation=[("HK.00700", "plan P-1")],
          missed=[("MSFT", "no room: needs 3 subscriptions, 0 left")])
    quality.build(data, NOW - timedelta(days=1))
    quota(data, NOW - timedelta(minutes=3), allocation=[
        ("HK.00700", "plan P-1"), ("AAPL", "trigger P-2"), ("MSFT", "watchlist 3")])
    quality.build(data, NOW - timedelta(minutes=3))
    shown(data, NOW - timedelta(seconds=12))
    return data


def starved(data: Path) -> Path:
    """No push quota left: two plans live, four names missed, read twice (no repeats)."""
    feeds(data, finnhub=(4, 300, "ok"), moomoo=(25, 600, "ok"))
    quota(data, NOW - timedelta(minutes=1), sub=(6, 0), hist=(2, 0),
          allocation=[("HK.00700", "plan P-1"), ("AAPL", "trigger P-2")],
          missed=[("MSFT", "no room: needs 3 subscriptions, 0 left"),
                  ("HK.09988", "no room: needs 3 subscriptions, 0 left"),
                  ("NVDA", "no room: needs 3 subscriptions, 0 left"),
                  ("HK.00005", "no room: needs 3 subscriptions, 0 left")])
    quality.build(data, NOW - timedelta(minutes=6))
    quality.build(data, NOW - timedelta(minutes=1))
    shown(data, NOW - timedelta(minutes=9))  # nothing saved since
    return data


def loggedout(data: Path) -> Path:
    """OpenD answers but is signed out of quotes: nothing live, every name missed."""
    feeds(data, finnhub=(4, 300, "ok"), moomoo=(700, 600, "blind"))
    quota(data, NOW - timedelta(minutes=1), opend="logged_out", sub=(0, 300),
          missed=[("HK.00700", "OpenD is signed out"), ("AAPL", "OpenD is signed out")])
    return data


SCENARIOS = {"cold": cold, "regular": regular, "starved": starved, "loggedout": loggedout}


def golden(name: str) -> dict:
    return json.loads((CONTRACTS / f"health.{name}.json").read_bytes())


def strings(x) -> list:
    if isinstance(x, dict):
        return [s for k, v in x.items() for s in (k, *strings(v))]
    if isinstance(x, list):
        return [s for v in x for s in strings(v)]
    return [x] if isinstance(x, str) else []


@pytest.mark.parametrize("name", SCENARIOS)
def test_goldens_round_trip(tmp_path, name):
    model = health_view.health(SCENARIOS[name](tmp_path), NOW)
    text = json.dumps(model, indent=2, ensure_ascii=False) + "\n"
    path = CONTRACTS / f"health.{name}.json"
    if os.environ.get("PH_WRITE_GOLDENS") == "1":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    assert json.loads(text) == model
    assert golden(name) == model


@pytest.mark.parametrize("name", SCENARIOS)
def test_every_block_names_a_source_with_an_age(name):
    model = golden(name)
    blocks = [*model["feeds"], model["quota"], model["quality"], model["shown"]]
    for b in blocks:
        src = model["sources"][b["src"]]
        assert src["label"] and (src["age"] or src["state"] == "no data")
    assert model["readiness"] == []
    assert not [s for s in strings(model) if BANNED.search(s)]


def test_what_each_scenario_says():
    c, r, s, o = golden("cold"), golden("regular"), golden("starved"), golden("loggedout")
    assert c["quota"]["line"] == "No quota read from OpenD yet"
    assert (c["sources"]["quota"]["state"], c["quality"]["days"]) == ("no data", [])
    assert r["quota"]["line"] == (
        "OpenD up · push 9 slots used, 291 left · history 2 symbols used, 98 left"
        " · 3 symbols live")
    assert [d["day"] for d in r["quality"]["days"]] == ["2026-12-01", "2026-11-30"]
    assert r["quality"]["days"][1]["sources"][0]["quota_misses"] == [
        {"symbol": "MSFT", "why": "no room: needs 3 subscriptions, 0 left"}]
    assert (s["quota"]["subscription"]["left"], len(s["quota"]["missed"])) == (0, 4)
    assert len(s["quality"]["days"][0]["sources"][0]["quota_misses"]) == 4  # no repeats
    assert (o["quota"]["opend"], o["quota"]["allocation"]) == ("logged_out", [])
    assert o["quota"]["line"].startswith("Sign in to OpenD again · ")


def test_a_feed_says_whether_it_is_starting_off_or_stopped_and_why():
    state = {f["feed"]: (f["state"], f["note"]) for f in golden("cold")["feeds"]}
    assert state["Kraken"] == ("starting", None) and state["Coinbase"] == ("ok", None)
    assert state["Finnhub"] == state["FRED"] == ("off", "optional, not set up")
    [moomoo] = [f for f in golden("loggedout")["feeds"] if f["feed"] == "moomoo"]
    assert (moomoo["state"], moomoo["note"]) == ("blind", FIX)


def test_each_opend_state_has_its_own_line(tmp_path):
    for state, line in [("up", "OpenD up"), ("down", "OpenD is closed"),
                        ("logged_out", "Sign in to OpenD again")]:
        quota(tmp_path, NOW, opend=state, sub=None, hist=None)
        assert health_view.health(tmp_path, NOW)["quota"]["line"] == f"{line} · 0 symbols live"


def test_a_quota_read_over_15_minutes_old_is_stale(tmp_path):
    regular(tmp_path)
    model = health_view.health(tmp_path, NOW + timedelta(minutes=13))
    assert (model["quota"]["state"], model["sources"]["quota"]["ring"]) == ("stale", 1.0)
    assert model["quota"]["line"].startswith("Stale · OpenD up")
    assert model["quota"]["line"].endswith("read 16m ago")
    assert health_view.health(tmp_path, NOW + timedelta(minutes=11))["quota"]["state"] == "ok"


def test_health_says_when_today_was_last_saved(tmp_path):
    def said(at):
        model = health_view.health(tmp_path, at)
        src = model["sources"][model["shown"]["src"]]
        assert model["shown"]["state"] == src["state"]
        return src["state"], src["age"], src["ring"]

    cold(tmp_path)
    assert said(NOW) == ("no data", None, 1.0)
    shown(tmp_path, NOW)
    assert said(NOW + timedelta(seconds=30)) == ("ok", "30s", 0.1)
    assert said(NOW + timedelta(minutes=5))[0] == "ok"
    assert said(NOW + timedelta(minutes=5, seconds=1)) == ("stale", "5m", 1.0)
    # A view sees the minute, so it can be a few seconds before the save it reads.
    assert said(NOW.replace(second=0)) == ("ok", "0s", 0.0)


def test_health_reads_what_the_record_wrote(tmp_path):
    record.Shown(tmp_path).save(NOW, False, {"as_of": NOW.isoformat()}, None)
    assert health_view.health(tmp_path, NOW)["sources"]["shown"]["as_of"] == NOW.isoformat()


def test_quality_keeps_30_days_and_writes_nothing_before_there_is_something(tmp_path):
    assert quality.build(tmp_path, NOW)["days"] == {}
    assert not (tmp_path / "state" / "quality.json").exists()
    for k in range(39, -1, -1):
        quota(tmp_path, NOW - timedelta(days=k), missed=[("AAPL", "0 left")])
        quality.build(tmp_path, NOW - timedelta(days=k))
    days = json.loads((tmp_path / "state" / "quality.json").read_bytes())["days"]
    assert len(days) == 30 and min(days) == "2026-11-02"


class Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz)


def test_health_takes_the_token_and_the_app_origin(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "datetime", Frozen)
    starved(tmp_path)

    async def main():
        runner = await api.start(tmp_path, port=0)
        try:
            url = f"http://127.0.0.1:{runner.addresses[0][1]}/analysis/health"
            auth = {"Authorization": f"Bearer {(tmp_path / 'state' / 'app.token').read_text()}"}
            async with aiohttp.ClientSession() as s:
                async with s.get(url) as r:
                    assert r.status == 401
                async with s.get(url, headers={**auth, "Origin": "https://example.com"}) as r:
                    assert r.status == 403
                async with s.get(url, headers={**auth, "Origin": APP}) as r:
                    assert r.status == 200 and r.headers["Access-Control-Allow-Origin"] == APP
                    minute = NOW.replace(second=0, microsecond=0)  # views answer per minute
                    assert await r.json() == health_view.health(tmp_path, minute)
        finally:
            await runner.cleanup()

    asyncio.run(main())
