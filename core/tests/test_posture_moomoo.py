"""Posture from moomoo's stored daily bars: tiny vendored skills for CI, and the installed ones
where they are present (read, never written). No OpenD, no network."""

import ast
import contextlib
import csv
import importlib.util
import io
import json
import math
import random
import shutil
import socket
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from test_moomoo_history import sessions

from powerhouse import __main__ as core
from powerhouse import posture, skill_prices, skills
from powerhouse.collectors import monty
from powerhouse.collectors import moomoo_history as history
from powerhouse.journal import Journal
from powerhouse.tape import Tape

FIXTURES = Path(__file__).parent / "fixtures" / "skills"
INSTALLED = Path("/Library/Application Support/Powerhouse/skills")
NOW = datetime(2026, 12, 23, 14, tzinfo=UTC)  # Wednesday 09:00 in New York
LAST = date(2026, 12, 22)
FMP = ("macro-regime-detector", "market-top-detector", "ftd-detector")

# What the installed skills do, in one small script: prices through fmp_client, CSVs through
# requests, a package that isn't installed asked for at start, main() writing one report. It
# reports the newest day it could see.
TINY = '''import argparse, csv, importlib, io, json, os, sys
import requests
sys.path.insert(0, os.path.dirname(__file__))
from fmp_client import FMPClient
REQUIRED_PACKAGES = ("requests", "not_an_installed_package")

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output-dir")
    p.add_argument("--nasdaq-symbol", default="^IXIC")
    a = p.parse_args()
    for name in REQUIRED_PACKAGES:
        importlib.import_module(name)
    seen, client = {}, FMPClient(api_key=None)
    for s in %(symbols)r:
        bars = client.get_historical_prices(s, days=5)["historical"]
        seen[s] = [bars[0]["date"], bars[0]["close"], client.get_quote(s)[0]["price"]]
    for url in %(urls)r:
        r = requests.get(url, timeout=5)
        r.raise_for_status()
        rows = list(csv.DictReader(io.StringIO(r.text)))
        key = "Date" if "Date" in rows[0] else "date"
        seen[url] = [max(row[key] for row in rows), sum(row.get("Is_Peak") == "True" for row in rows)]
    with open(os.path.join(a.output_dir, %(report)r), "w") as f:
        json.dump({"seen": seen, "vix": client.get_quote("^VIX"), "key": os.environ.get("FMP_API_KEY"),
                   "regime": {"confidence": "moderate"}, "composite": {"composite_score": 50}}, f)

if __name__ == "__main__":
    main()
'''
OWN_CLIENT = 'raise SystemExit("the skill\'s own client asked for a key")\n'


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("FMP_API_KEY", raising=False)
    monkeypatch.setattr(skills, "PROXY", skills.NO_NETWORK)


@pytest.fixture
def journal(tmp_path):
    at = [NOW]
    j = Journal(tmp_path, now=lambda: at[0])
    j.at = at
    yield j
    j.close()


def tiny(data: Path) -> Path:
    """<data>/skills with the five small input skills and the fixture exposure-coach."""
    root = data / "skills"
    shutil.copytree(FIXTURES / "exposure-coach", root / "exposure-coach")
    urls = {"market-breadth-analyzer": "breadth", "uptrend-analyzer": "uptrend",
            "market-top-detector": "breadth"}
    for name in [*FMP, "market-breadth-analyzer", "uptrend-analyzer"]:
        script, report = skills.SCRIPTS[name]
        folder = root / name / "scripts"
        folder.mkdir(parents=True)
        (folder / "fmp_client.py").write_text(OWN_CLIENT)
        (folder / script).write_text(TINY % {
            "symbols": ["^GSPC", *history.NEEDS[name]] if name in FMP else [],
            "urls": [monty.FILES[urls[name]][0]] if name in urls else [],
            "report": report.replace("[0-9]*", "2026").replace("*", "2026")})
    return root


def store(data: Path, now=NOW, last=LAST, symbols=history.SYMBOLS, n=100) -> None:
    """The bar files, as moomoo_history writes them: a seeded walk per symbol."""
    folder = data / history.DAILY
    folder.mkdir(parents=True, exist_ok=True)
    for s in symbols:
        rng, price, bars = random.Random(s), 100.0, []
        for d in sessions(last, n):
            opened, price = price, price * (1 + rng.gauss(0.0005, 0.01))
            bars.append({"date": d, "open": opened, "high": max(opened, price) * 1.003,
                         "low": min(opened, price) * 0.997, "close": price,
                         "volume": int(1e7 * rng.uniform(0.7, 1.3))})
        (folder / f"{s}.json").write_text(json.dumps(
            {"symbol": s, "ts": now.isoformat(), "bars": bars}))


def tape(data: Path, last=LAST, n=400) -> None:
    """Monty's two CSVs on the tape, with every column the installed skills check."""
    def body(rows):
        out = io.StringIO()
        w = csv.DictWriter(out, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
        return out.getvalue().encode()

    breadth, uptrend = [], []
    for i, d in enumerate(sessions(last, n)):
        level = 0.55 + 0.2 * math.sin(i / 25)
        breadth.append({
            "Date": d, "S&P500_Price": 500 + i, "Breadth_Index_Raw": level,
            "Breadth_Index_200MA": 0.55, "Breadth_Index_8MA": level, "Breadth_200MA_Trend": 1,
            "Bearish_Signal": False, "Is_Peak": i % 157 == 39, "Is_Trough": i % 157 == 118,
            "Is_Trough_8MA_Below_04": False})
        if i >= n - 60:
            uptrend += [{"worksheet": w, "date": d, "count": 300, "total": 1000,
                         "ratio": round(level / 2, 4), "ma_10": round(level / 2, 4),
                         "slope": 0.001, "trend": "up"} for w in ("all", *(
                             "sec_technology", "sec_energy", "sec_utilities"))]
    t = Tape(data)
    for feed, rows in (("breadth", breadth), ("uptrend", uptrend)):
        monty.store(t, feed, body(rows), {}, "2026-12-22T23:30:00+00:00")
    t.close()


def last_call(journal) -> dict:
    return dict(journal.db.execute(
        "SELECT * FROM calls WHERE kind = 'posture' ORDER BY id DESC LIMIT 1").fetchone())


def inputs(journal) -> dict:
    return {r["source"]: (r["as_of"], json.loads(r["payload_json"]), json.loads(r["licence_json"]))
            for r in journal.db.execute("SELECT * FROM inputs WHERE snapshot_id = ?",
                                        (last_call(journal)["snapshot_id"],))}


def test_all_five_inputs_come_from_the_stored_bars_with_no_key(tmp_path, journal):
    root = tiny(tmp_path)
    store(tmp_path)
    tape(tmp_path)
    posture.run(tmp_path, journal, root, NOW)
    assert last_call(journal)["reasoning"].startswith("5 of 5 inputs · by your posture rule")
    got, close = inputs(journal), "2026-12-22T21:00:00+00:00"
    spy = history.read(tmp_path, "SPY")["bars"][-1]["close"]
    for name in FMP:
        as_of, payload, licence = got[name]
        assert as_of == close and payload["prices_from"] == "moomoo daily bars"
        assert payload["read_as"] == {"^GSPC": "SPY", "^IXIC": "QQQ"}  # never as the index
        assert payload["seen"]["^GSPC"] == ["2026-12-22", spy, spy]  # read as SPY
        assert payload["vix"] is None and payload["key"] is None
        assert licence == {"vendor": "moomoo", "adapter": name, "no_train": True,
                           "purge_on_cancel": True}
    as_of, payload, licence = got["moomoo daily bars"]
    assert (as_of, licence["vendor"]) == (close, "moomoo") and payload["closes"]["SPY"] == spy
    # SPY isn't on the tape: its last daily close is the call's price, and is named as that.
    as_of, payload, licence = got["moomoo daily close quote"]
    assert (as_of, licence["vendor"]) == (close, "moomoo")
    assert payload == {"symbol": "SPY", "price": spy, "note": "last daily close, 2026-12-22"}
    assert not list(root.rglob("__pycache__"))  # nothing written beside a skill
    assert not list((tmp_path / "runs").rglob("*.csv"))  # megabytes, once, not once a run


def test_the_calls_price_is_the_newest_of_the_tape_and_the_daily_close(tmp_path):
    store(tmp_path)

    def price(day: int, hour: int, minute: int) -> str:
        shutil.rmtree(tmp_path / "tape", ignore_errors=True)
        at = datetime(2026, 12, day, hour, minute, tzinfo=UTC).isoformat()
        t = Tape(tmp_path)
        t.append("moomoo", "snapshot", "SPY", at, {"last_price": 1.0}, at)
        t.close()
        return posture._spy(tmp_path, NOW + timedelta(hours=1), LAST)["source"]

    assert price(21, 15, 0) == price(22, 15, 2) == "moomoo daily close quote"  # OpenD was shut then
    assert price(22, 20, 59) == price(23, 14, 40) == "moomoo quote"  # the close, and today's own


def test_an_offline_run_has_no_network_whatever_a_skill_uses(tmp_path):
    with socket.create_server(("127.0.0.1", 0)) as server:
        skill = tmp_path / "s" / "scripts" / "s.py"
        skill.parent.mkdir(parents=True)
        skill.write_text("import socket\ndef main():\n    socket.create_connection("
                         f"('127.0.0.1', {server.getsockname()[1]}), 5)\n")
        done = subprocess.run(
            [sys.executable, "-m", "powerhouse.skill_prices", str(tmp_path), "2026-12-22",
             str(tmp_path), str(skill)], capture_output=True, text=True, check=False)
    assert done.returncode == 1 and "offline run: no network" in done.stderr


def test_a_skill_that_fails_on_the_bars_is_one_missing_input(tmp_path, journal, monkeypatch):
    root = tiny(tmp_path)
    store(tmp_path)
    tape(tmp_path)
    top = root / "market-top-detector" / "scripts" / "market_top_detector.py"
    top.write_text("def main():\n    raise ValueError('no such column')\n")
    posture.run(tmp_path, journal, root, NOW)
    call = last_call(journal)
    assert call["reasoning"].startswith("4 of 5 inputs · market top: no data · by your posture")
    _, payload, licence = inputs(journal)["market-top-detector"]
    assert payload["failed"] == "failed (exit 1): ValueError: no such column"
    assert licence["vendor"] == "moomoo"
    assert posture.again(tmp_path, journal, NOW + timedelta(minutes=5)) is False  # no new bars

    # With an FMP key set it then runs its own way, on that key.
    monkeypatch.setenv("FMP_API_KEY", "fmp-test")
    top.write_text(top.read_text() + "import os, sys\nif __name__ == '__main__':\n"
                   "    out = sys.argv[sys.argv.index('--output-dir') + 1]\n"
                   "    open(os.path.join(out, 'market_top_2026.json'), 'w').write('{}')\n")
    posture.run(tmp_path, journal, root, NOW + timedelta(minutes=1))
    assert last_call(journal)["reasoning"].startswith("5 of 5 inputs")
    assert inputs(journal)["market-top-detector"][2]["vendor"] == "fmp"


def test_a_call_runs_again_once_when_the_bars_arrive_and_is_scored_once(
        tmp_path, journal, monkeypatch):
    root = tiny(tmp_path)
    tape(tmp_path)
    minute = timedelta(minutes=1)
    posture.run(tmp_path, journal, root, NOW)  # signed out: Monty's two inputs only
    assert last_call(journal)["verdict"] == posture.NOT_ENOUGH
    assert last_call(journal)["reasoning"].startswith("2 of 5 inputs")
    assert posture.again(tmp_path, journal, NOW + minute) is False

    store(tmp_path, NOW + minute, symbols=history.SYMBOLS[:16])
    assert posture.again(tmp_path, journal, NOW + 2 * minute) is False  # more on their way
    assert posture.again(tmp_path, journal, NOW + 4 * minute) is True  # or none for 3 minutes
    store(tmp_path, NOW + 2 * minute)
    assert posture.again(tmp_path, journal, NOW + 2 * minute) is True  # all in: at once
    journal.at[0] = NOW + 3 * minute
    monkeypatch.setattr(core, "Journal", lambda d: Journal(d, now=lambda: journal.at[0]))
    core._posture_more(tmp_path, NOW + 3 * minute, lambda: False)  # as the core's loop does
    assert last_call(journal)["reasoning"].startswith("5 of 5 inputs")
    assert posture.again(tmp_path, journal, NOW + 4 * minute) is False
    scored = "SELECT count(DISTINCT call_id) FROM outcomes"
    assert journal.db.execute(scored).fetchone()[0] == 1
    posture.run(tmp_path, journal, root, NOW + 5 * minute)  # another the same day
    assert journal.db.execute(scored).fetchone()[0] == 1

    saturday = datetime(2026, 12, 26, 15, tzinfo=UTC)
    store(tmp_path, saturday, last=date(2026, 12, 24))
    journal.at[0] = saturday
    posture.run(tmp_path, journal, root, saturday)
    assert last_call(journal)["verdict"] != posture.NOT_ENOUGH
    assert journal.db.execute(scored).fetchone()[0] == 1  # no session that day: not scored


def test_past_sessions_see_nothing_from_their_own_day_or_later(tmp_path, journal, monkeypatch):
    root = tiny(tmp_path)
    tape(tmp_path)
    journal.record_call("posture", "SPY", posture.NOT_ENOUGH, "2 of 5 inputs", [], [])
    assert posture.fill_past(tmp_path, journal, root, NOW) == 0  # no bars yet
    store(tmp_path, NOW - timedelta(hours=1))
    saw, real = [], skills.run

    def spy(skills_dir, name, args, out, stored=None):
        r = real(skills_dir, name, args, out, stored)
        saw.append((name, r["data"].get("seen")))
        return r

    monkeypatch.setattr(skills, "run", spy)
    assert posture.fill_past(tmp_path, journal, root, NOW, most=2) == 2
    past = json.loads((tmp_path / posture.PAST).read_text())["days"]
    assert list(past) == ["2026-12-21", "2026-12-22"]  # today is the live call's, never here
    assert past["2026-12-22"]["as_of"] == "2026-12-21T21:00:00+00:00"
    assert past["2026-12-22"]["missing"] == []
    assert [n for n, _ in saw] == 2 * [n for n, _ in (*posture.INPUTS.values(),
                                                     ("exposure-coach", ""))]
    for seen, before in ((saw[:5], "2026-12-21"), (saw[5:], "2026-12-18")):
        found = [v[0] for _, s in seen if s for v in s.values()]
        assert len(found) > 15 and set(found) == {before}  # bars and CSV rows alike
    # The breadth file marks its peaks weeks later, so a past run gets none of them.
    marks = [v[1] for _, s in saw if s for k, v in s.items() if k == monty.FILES["breadth"][0]]
    assert marks and set(marks) == {0}

    # It goes on where it stopped, one at a time once the core is stopping, never twice.
    assert posture.fill_past(tmp_path, journal, root, NOW, halt=lambda: True) == 0
    assert posture.fill_past(tmp_path, journal, root, NOW, most=1) == 1
    assert "2026-12-18" in json.loads((tmp_path / posture.PAST).read_text())["days"]
    # Nothing of it is a call, and it stops at the first live verdict.
    assert journal.db.execute("SELECT count(*) FROM calls").fetchone()[0] == 1
    assert journal.db.execute("SELECT count(*) FROM outcomes").fetchone()[0] == 0
    journal.at[0] = datetime(2026, 9, 1, 13, tzinfo=UTC)
    journal.record_call("posture", "SPY", "cash priority", "5 of 5 inputs", [], [])
    monkeypatch.setattr(skills, "run", None)  # nothing would run
    days = json.loads((tmp_path / posture.PAST).read_text())["days"]
    pairs = [d for d in sessions(LAST, 90) if d < "2026-09-01"]
    (tmp_path / posture.PAST).write_text(json.dumps({"days": days | {
        d: {"as_of": "", "missing": [], "composite": 50} for d in pairs}}))
    assert posture.fill_past(tmp_path, journal, root, NOW) == 0


def test_a_past_session_that_missed_an_input_is_tried_three_times(tmp_path, journal):
    root = tiny(tmp_path)
    tape(tmp_path)
    store(tmp_path, NOW - timedelta(hours=1), symbols=history.SYMBOLS[:-1])
    top = root / "market-top-detector" / "scripts" / "market_top_detector.py"
    good = top.read_text()
    top.write_text("def main():\n    raise ValueError('x')\n")
    for tries in (1, 2, 3):
        assert posture.fill_past(tmp_path, journal, root, NOW, most=1) == 1
        day = json.loads((tmp_path / posture.PAST).read_text())["days"]["2026-12-22"]
        assert (day["missing"], day["tries"]) == (["top_risk"], tries)
    assert posture.fill_past(tmp_path, journal, root, NOW, most=1) == 1
    assert len(json.loads((tmp_path / posture.PAST).read_text())["days"]) == 2  # on to the next
    top.write_text(good)
    store(tmp_path, NOW - timedelta(hours=1))  # one more symbol: both are worth another run
    assert posture.fill_past(tmp_path, journal, root, NOW, most=1) == 1
    day = json.loads((tmp_path / posture.PAST).read_text())["days"]["2026-12-22"]
    assert day["missing"] == [] and posture.past_days(tmp_path)[date(2026, 12, 22)] == {
        "verdict": "cash priority", "ceiling": 43, "as_of": day["as_of"]}


def test_a_past_session_with_no_ceiling_is_tried_again_and_a_killed_run_is_cleared(
        tmp_path, journal):
    root = tiny(tmp_path)
    tape(tmp_path)
    store(tmp_path, NOW - timedelta(hours=1))
    left = tmp_path / "work" / "posture_past" / "tmpkilled"
    left.mkdir(parents=True)
    coach = root / "exposure-coach" / "scripts" / "calculate_exposure.py"
    good = coach.read_text()
    coach.write_text("raise SystemExit(1)\n")
    days = lambda: json.loads((tmp_path / posture.PAST).read_text())["days"]  # noqa: E731
    assert posture.fill_past(tmp_path, journal, root, NOW, most=1) == 1 and not left.exists()
    assert (days()["2026-12-22"]["missing"], days()["2026-12-22"]["ceiling"]) == ([], None)
    coach.write_text(good)
    assert posture.fill_past(tmp_path, journal, root, NOW, most=1) == 1
    assert len(days()) == 1 and days()["2026-12-22"]["ceiling"] is not None


def test_the_adapter_reads_only_up_to_its_day(tmp_path, monkeypatch):
    store(tmp_path, symbols=("SPY", "QQQ"), n=300)
    monkeypatch.setattr(skill_prices.FMPClient, "folder", tmp_path / history.DAILY)
    monkeypatch.setattr(skill_prices.FMPClient, "until", "2026-12-01")
    c = skill_prices.FMPClient()
    bars = c.get_historical_prices("SPY", days=260)
    assert bars["symbol"] == "SPY" and len(bars["historical"]) == 260
    assert bars["historical"][0]["date"] == "2026-12-01" > bars["historical"][1]["date"]
    assert bars["historical"][0]["adjClose"] == bars["historical"][0]["close"]
    q = c.get_quote("^IXIC")[0]
    qqq = c.get_historical_prices("QQQ", days=252)["historical"]
    assert (q["symbol"], q["price"]) == ("^IXIC", qqq[0]["close"])
    assert q["yearHigh"] == max(b["high"] for b in qqq)
    assert set(c.get_batch_quotes(["SPY", "XLK"])) == {"SPY"}
    assert set(c.get_batch_historical(["SPY", "XLK"], days=5)) == {"SPY"}
    assert c.get_quote("^VIX") is c.get_vix_term_structure() is c.get_treasury_rates() is None
    assert c.calculate_ema([3.0, 2.0, 1.0], 2) == pytest.approx(2.5)
    monkeypatch.setattr(skill_prices.FMPClient, "until", "2026-12-23")  # no bar that day yet
    assert skill_prices.FMPClient().get_quote("SPY") is None  # missing, not old


needs_installed = pytest.mark.skipif(not (INSTALLED / "exposure-coach").is_dir(),
                                     reason="the posture skills are not installed here")


@needs_installed
def test_the_installed_skills_ask_for_nothing_the_adapter_or_the_bars_lack(monkeypatch):
    for name in FMP:
        tree = ast.parse((INSTALLED / name / "scripts" / "fmp_client.py").read_text())
        own = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "FMPClient")
        methods = {f.name for f in own.body
                   if isinstance(f, ast.FunctionDef) and not f.name.startswith("_")}
        assert methods - set(dir(skill_prices.FMPClient)) == set(), name

    def constants(path: str, *names) -> list:
        tree = ast.parse((INSTALLED / path).read_text())
        return [s for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id in names
                for s in ast.literal_eval(n.value)]

    calc = "market-top-detector/scripts/calculators/"
    assert set(constants("macro-regime-detector/scripts/macro_regime_detector.py",
                         "REQUIRED_ETFS")) == set(history.NEEDS["macro-regime-detector"])
    assert {"SPY", *constants(calc + "defensive_rotation_calculator.py", "DEFENSIVE_ETFS",
                              "OFFENSIVE_ETFS")} == set(history.NEEDS["market-top-detector"])
    assert set(constants(calc + "leading_stock_calculator.py", "DEFAULT_LEADING_ETFS",
                         "CANDIDATE_POOL")) == set(history.LEADERS)


@needs_installed
def test_the_installed_skills_give_five_of_five_inputs_live_and_past(tmp_path, journal):
    store(tmp_path, n=700)
    tape(tmp_path)
    posture.run(tmp_path, journal, INSTALLED, NOW)
    call = last_call(journal)
    assert call["reasoning"].startswith("5 of 5 inputs · by your posture rule · ceiling ")
    got = inputs(journal)
    regime = got["macro-regime-detector"][1]
    assert regime["composite"]["data_quality"]["available_count"] == 6
    assert regime["components"]["yield_curve"]["data_source"] == "shy_tlt_proxy"
    top = got["market-top-detector"][1]
    assert top["components"]["sentiment"]["data_available"] is False  # no VIX: said, not made up
    assert all(top["components"][k].get("data_available", True) for k in (
        "distribution_days", "leading_stocks", "defensive_rotation", "breadth_divergence",
        "index_technical"))
    assert got["ftd-detector"][1]["metadata"]["instruments"]["nasdaq"]["symbol"] == "QQQ"

    with contextlib.closing(Journal(tmp_path / "other")) as fresh:  # no live verdict yet
        assert posture.fill_past(tmp_path, fresh, INSTALLED, NOW, most=1) == 1
    day = json.loads((tmp_path / posture.PAST).read_text())["days"]["2026-12-22"]
    assert day["missing"] == [] and 0 <= day["ceiling"] <= 100


def test_the_runner_drops_only_packages_that_are_not_installed():
    assert importlib.util.find_spec("requests") and "requests" not in skill_prices.__dict__
    assert "fmp_client" not in sys.modules  # the core itself never loads a skill's client
