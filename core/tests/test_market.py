"""The Monty CSV adapter and the /analysis market view on synthetic data; five goldens are the
app's contract. PH_WRITE_GOLDENS=1 rewrites app/src/contracts/analysis.market.*.json.
No test reaches the network: the adapter runs against a stub net.
"""

import asyncio
import contextlib
import json
import math
import os
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import pytest

from powerhouse import analysis
from powerhouse.clock import NEW_YORK, add_trading_days
from powerhouse.collectors import monty, moomoo_history, moomoo_lists
from powerhouse.feeds import load_feeds
from powerhouse.health import Health
from powerhouse.journal import Journal
from powerhouse.tape import Tape
from test_analysis import BANNED, CONTRACTS, feeds, strings
from test_plan import plan_yaml

NOW = datetime(2026, 12, 1, 14, 42, tzinfo=UTC)  # Tuesday 09:42 in New York
LAST = date(2026, 11, 30)  # Monday: the last whole session
FRESH = {"monty": (55000, 280000, "ok"), "finnhub": (4, 300, "ok"),
         "fmp": (3600, 108000, "ok"), "coinbase": (3, 600, "ok"), "kraken": (5, 600, "ok")}
BREADTH_HEAD = ("Date,S&P500_Price,Breadth_Index_Raw,Breadth_Index_200MA,Breadth_Index_8MA,"
                "Breadth_200MA_Trend,Bearish_Signal,Is_Peak,Is_Trough,Is_Trough_8MA_Below_04")
UPTREND_HEAD = "worksheet,date,count,total,ratio,ma_10,slope,trend"


class At:
    """A tape whose appends are received at a fixed time."""

    def __init__(self, tape: Tape, received: str):
        self.tape, self.received = tape, received

    def append(self, *args):
        return self.tape.append(*args[:5], self.received)


def sessions(n: int, last: date) -> list[date]:
    return [add_trading_days(last, -k) for k in range(n - 1, -1, -1)]


def breadth_csv(days: list[date], calm: bool) -> bytes:
    rows = [BREADTH_HEAD]
    for k, d in enumerate(days):
        b = 0.55 if calm else 0.55 + 0.12 * math.sin(k / 11)
        rows.append(f"{d},{5800 + k},{b + 0.01:.4f},{0.58:.4f},{b:.4f},1,False,False,False,"
                    "False")
    return "\n".join(rows).encode()


def uptrend_csv(days: list[date], calm: bool) -> bytes:
    rows = [UPTREND_HEAD]
    for k, d in enumerate(days):
        for j, ws in enumerate(["all", *monty_sectors()]):
            if ws == "sec_utilities" and d == days[-1]:
                continue  # one sector's last session is missing: a dashed "no data" cell
            r = 0.30 + 0.01 * j if calm else 0.30 + 0.08 * math.sin(k / 9 + j) + 0.002 * j
            rows.append(f"{ws},{d},{int(r * 500)},500,{r:.4f},{r:.4f},0.001,up")
    return "\n".join(rows).encode()


def monty_sectors() -> list[str]:
    return list(analysis.SECTORS)


def csvs(data: Path, last: date, n: int, received: str, calm=False) -> None:
    """Two fetches as the adapter tapes them: the day before, then `last` (which revises
    the day before's breadth row, so the tape holds both versions)."""
    days = sessions(n, last)
    tape = Tape(data, {"monty": load_feeds()["monty"]["licence"]})
    known: dict = {}
    first = (datetime.fromisoformat(received) - timedelta(days=1)).isoformat()
    monty.store(At(tape, first), "breadth", breadth_csv(days[:-1], calm), known)
    monty.store(At(tape, first), "uptrend", uptrend_csv(days[:-1], calm), known)
    body = breadth_csv(days, calm).replace(b"False,False,False,False\n" + str(days[-1]).encode(),
                                           b"False,True,False,False\n" + str(days[-1]).encode())
    monty.store(At(tape, received), "breadth", body, known)
    monty.store(At(tape, received), "uptrend", uptrend_csv(days, calm), known)
    tape.close()


def fmp(data: Path, last: date, calm=False) -> None:
    """SPY and QQQ end-of-day bars in FMP's cache: 45 sessions, as the fmp collector writes."""
    for i, sym in enumerate(("SPY", "QQQ")):
        out, close = [], 600.0 - 100 * i
        for k, d in enumerate(sessions(45, last)):
            down = not calm and k % 7 in (2, 5)
            close *= 0.995 if down else 1.003
            vol = 80e6 + (1e6 * k if down else 0) if not calm else 80e6 - 1e5 * k
            out.append({"symbol": sym, "date": d.isoformat(), "close": round(close, 2),
                        "volume": int(vol)})
        path = data / "cache" / "fmp" / f"{sym}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"vendor": "fmp", "symbol": sym,
                                    "fetched_ts": "2026-12-01T09:05:00+00:00",
                                    "licence": load_feeds()["fmp"]["licence"],
                                    "sha256": "0" * 64, "bars": out[::-1]}))


def btc_price(k: int) -> float:
    return (60000 * (1 + 0.002 * k) + 2500 * math.sin(k / 6)) * (1 + 0.035 * (-1) ** k)


def btc(data: Path, days: int, last: date = date(2026, 12, 1)) -> None:
    """One Coinbase tick a UTC day at 23:00 (today's at 14:00, not a whole day yet)."""
    tape = Tape(data)
    for k in range(days):
        d = last - timedelta(days=days - 1 - k)
        hh = 14 if d == last else 23
        price = round(btc_price(k), 2)
        at = datetime(d.year, d.month, d.day, hh, tzinfo=UTC)
        tape.append("coinbase", "ticker", "BTC-USD", at.isoformat(), {"price": price},
                    (at + timedelta(seconds=1)).isoformat())
    tape.close()


def prints(data: Path, names: dict[str, int], last: date) -> None:
    """One Finnhub print a session at 15:59 New York, for `n` sessions per name."""
    tape = Tape(data)
    for j, (sym, n) in enumerate(names.items()):
        for k, d in enumerate(sessions(n, last)):
            at = datetime.combine(d, time(15, 59), NEW_YORK).astimezone(UTC)
            base = math.sin(k / 3 + j) + (math.sin(k / 2.3 + j) if j % 2 else 0)
            p = round(100 * (j + 1) * (1 + 0.01 * base), 2)
            tape.append("finnhub", "trade", sym, at.isoformat(),
                        {"s": sym, "p": p, "t": 0, "v": 100},
                        (at + timedelta(seconds=1)).isoformat())
    tape.close()


def earnings(data: Path, rows: list[tuple[str, str, str]], symbols: list[str]) -> None:
    tape = Tape(data)
    at = "2026-12-01T05:00:12+00:00"
    for sym, day, hour in rows:
        tape.append("finnhub", "earnings", sym, None, {"symbol": sym, "date": day, "hour": hour,
                                                        "year": 2026, "quarter": 4}, at)
    tape.append("finnhub", "earnings_window", None, None,
                {"from": "2026-12-01", "to": "2026-12-31", "symbols": symbols}, at)
    tape.close()


def names(data: Path, watch: list[str], plan: str | None) -> None:
    (data / "watchlist.yaml").write_text(json.dumps(watch))
    if plan:
        at = [datetime(2026, 11, 20, 21, tzinfo=UTC)]
        with contextlib.closing(Journal(data, now=lambda: at[0])) as j:
            plan_yaml(data, j, at, at[0].isoformat(), id="P-0301", symbol=plan,
                      entry=[180, 184], stop=171, expiry_day="2026-12-18")


WATCH = ["NVDA", "AMD", "AAPL", "CRWD", "BTC-USD"]


def regular(data: Path, calm=False) -> Path:
    feeds(data, **FRESH)
    csvs(data, LAST, 70, "2026-11-30T23:05:00+00:00", calm)
    fmp(data, LAST, calm)
    btc(data, 80)
    prints(data, {"NVDA": 65, "AMD": 65, "AAPL": 65, "CRWD": 12}, LAST)
    names(data, WATCH, "NVDA")
    rows = [] if calm else [("CRWD", "2026-12-02", "amc"), ("AMD", "2026-12-03", "amc"),
                            ("NVDA", "2026-12-10", "amc"), ("AAPL", "2026-12-28", "bmo")]
    earnings(data, rows, WATCH)
    return data


def quiet(data: Path) -> Path:
    return regular(data, calm=True)


def blind(data: Path) -> Path:
    """The CSV fetch has failed for 2 trading days: the watchdog has the feed blind."""
    regular(data)
    feeds(data, **{**FRESH, "monty": (2.2e5, 2.1e5, "blind")})
    return data


def stale(data: Path) -> Path:
    """The last good fetch was Wednesday's, before Thanksgiving: data to Wed 25 Nov."""
    regular(data)
    for p in (data / "tape" / "monty").glob("*.jsonl"):
        p.unlink()
    csvs(data, date(2026, 11, 25), 70, "2026-11-25T23:05:00+00:00")
    return data


def cold(data: Path) -> Path:
    """The owner's $0 stack today: a few days of crypto ticks, no CSV fetch yet, no Finnhub,
    no FMP, no plans and an empty watchlist."""
    feeds(data, coinbase=(3, 600, "ok"), kraken=(5, 600, "ok"), halts=(40, 180, "ok"),
          edgar=(65, 180, "idle"), monty=(900, 280000, "ok"))
    btc(data, 6)
    return data


SCENARIOS = {"regular": regular, "quiet": quiet, "blind": blind, "stale": stale, "cold": cold}


def golden(name: str) -> dict:
    return json.loads((CONTRACTS / f"analysis.market.{name}.json").read_bytes())


def chart(model: dict, cid: str) -> dict:
    return next(c for c in model["charts"] if c["id"] == cid)


@pytest.mark.parametrize("name", SCENARIOS)
def test_goldens_round_trip(tmp_path, name):
    model = analysis.market(SCENARIOS[name](tmp_path), NOW)
    text = json.dumps(model, indent=2, ensure_ascii=False) + "\n"
    path = CONTRACTS / f"analysis.market.{name}.json"
    if os.environ.get("PH_WRITE_GOLDENS") == "1":
        path.write_bytes(text.encode("utf-8"))
    assert json.loads(text) == model
    assert golden(name) == model


@pytest.mark.parametrize("name", SCENARIOS)
def test_every_point_cell_and_event_has_a_source_and_an_asof(name):
    model = golden(name)
    as_of = datetime.fromisoformat(model["as_of"])
    assert model["disclaimer"] == "Analysis and education, not financial advice."
    for c in model["charts"]:
        assert c["headline"] and c["state"] and isinstance(c["n"], int)
        for s in c["series"]:
            src = model["sources"][s["src"]]
            assert src["label"] and set(src["licence"]) == {
                "personal_ok", "no_train", "purge_on_cancel"}
            assert len(s["v"]) == len(s["asof"]) == len(s["flag"] or s["v"])
            for i, v in enumerate(s["v"]):
                assert as_of >= datetime.fromisoformat(s["asof"][i])
                assert src["age"] or v is None
        for m in c["markers"]:
            assert model["sources"][m["src"]]["label"] and datetime.fromisoformat(m["asof"])
            assert m["ref"].startswith("tape:finnhub:") and set(m["touches"]) == {
                "holdings", "plans", "watchlist"}


def test_no_string_has_a_banned_word():
    said = [s for name in SCENARIOS for s in strings(golden(name))]
    assert [s for s in said if BANNED.search(s)] == []
    assert "(withheld)" not in said


def test_regular_states_its_findings():
    m = golden("regular")
    board, sectors, corr, events = m["charts"]
    assert board["headline"].startswith("Breadth index ")
    assert "distribution day" in board["headline"] and "BTC " in board["headline"]
    assert board["state"] == "ok" and board["state_text"] is None
    assert m["sources"]["breadth_csv"]["licence"] == {
        "personal_ok": True, "no_train": True, "purge_on_cancel": False}
    assert m["sources"]["crypto_regime"]["label"] == "computed by Powerhouse from your tape"
    assert sectors["kind"] == "heatmap" and len(sectors["y"]["values"]) == 11
    cell = sectors["series"][0]
    assert sectors["state"] == "partial" and cell["v"][-1] is None and cell["flag"][-1] == 3
    # CRWD has 12 sessions, one of them Friday's half day (its 15:59 print is after the
    # close): 10 returns, so its pairs carry n and no value.
    s = corr["series"][0]
    crwd = [i for i, (a, b) in enumerate(zip(s["a"], s["b"])) if "CRWD" in (a, b)]
    assert crwd and all(s["v"][i] is None and s["n"][i] == 10 for i in crwd)
    assert all(s["v"][i] is not None and s["n"][i] >= 30 for i in range(len(s["v"]))
               if i not in crwd)
    assert [e["label"] for e in events["markers"]] == [
        "CRWD earnings, after the close", "AMD earnings, after the close",
        "NVDA earnings, after the close"]
    assert events["markers"][2]["touches"] == {"holdings": [], "plans": ["P-0301"],
                                               "watchlist": ["NVDA"]}
    assert events["headline"] == "3 earnings dates in the next 2 weeks, 1 touching your plans"
    assert events["state"] == "ok" and events["state_text"] == analysis.ONLY_EARNINGS


def test_only_the_live_tail_is_flagged_blind_or_stale():
    for name, want in (("blind", 2), ("stale", 1)):
        m = golden(name)
        for s in chart(m, "market.breadth")["series"][:2]:
            assert s["flag"][-1] == want and set(s["flag"][:-1]) <= {0}
        assert m["sources"]["breadth_csv"]["state"] == m["flags"][want]
    assert chart(golden("stale"), "market.breadth")["headline"].startswith(
        "Stale · breadth data to Wed 25 Nov")
    assert chart(golden("stale"), "market.sectors")["headline"].startswith(
        "Stale · uptrend data to Wed 25 Nov")
    assert golden("blind")["banner"].startswith("Blind · Monty CSVs")


def test_cold_is_honest():
    m = golden("cold")
    board, sectors, corr, events = m["charts"]
    assert board["state"] == "empty" and board["headline"] == (
        "Not enough market data yet · breadth CSVs not fetched · Bitcoin's regime starts after"
        " 50 days of recording, 5 so far")
    assert m["sources"]["breadth_csv"]["note"] == analysis.NO_CSV
    assert sectors["state"] == "empty" and sectors["headline"].startswith("Sectors: no uptrend")
    assert corr["state"] == "empty" and corr["headline"].startswith("Correlation: fewer than 2")
    assert events["state"] == "empty" and events["headline"] == (
        "Next 2 weeks: earnings dates come once moomoo OpenD is signed in")
    assert m["sources"]["fmp_eod"]["note"] == (
        "no SPY or QQQ end-of-day bars: they come once moomoo OpenD is signed in")


def test_distribution_days_come_from_moomoos_bars_without_an_fmp_key(tmp_path):
    def lanes(data: Path) -> tuple:
        m = analysis.market(data, NOW)
        return [s["v"] for s in chart(m, "market.breadth")["series"]
                if s["id"].startswith("dist_days")], m["sources"]["fmp_eod"]

    fmp(tmp_path / "f", LAST)
    want, src = lanes(tmp_path / "f")
    assert src["label"] == "FMP" and src["expires"]
    for sym in ("SPY", "QQQ"):  # the same bars, as moomoo_history stores them
        bars = json.loads((tmp_path / "f" / "cache" / "fmp" / f"{sym}.json").read_text())["bars"]
        path = tmp_path / "m" / "cache" / "moomoo" / "daily" / f"{sym}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"symbol": sym, "ts": "2026-11-30T22:01:00+00:00",
                                    "bars": bars[::-1]}))
    got, src = lanes(tmp_path / "m")
    assert got == want and all(got)
    assert (src["label"], src["state"], src["expires"], src["note"]) == ("moomoo", "ok", None, None)
    assert src["licence"]["purge_on_cancel"] is True


def test_crypto_regime_rule(tmp_path):
    btc(tmp_path, 49 + 1)  # 49 whole days before today: too little
    s = {x["id"]: x for x in chart(analysis.market(tmp_path, NOW), "market.breadth")["series"]}
    assert s["crypto_regime"]["v"] == [] and s["crypto_regime"]["note"] == (
        "starts after 50 days of recording, 49 so far")
    btc(tmp_path / "b", 60)
    s = {x["id"]: x for x in chart(analysis.market(tmp_path / "b", NOW),
                                   "market.breadth")["series"]}
    assert len(s["crypto_regime"]["v"]) == 59 - 49  # one a whole day from the 50th
    closes = [round(btc_price(k), 2) for k in range(59)]
    mean = sum(closes[-50:]) / 50
    assert s["btc_vs_mean"]["v"][-1] == pytest.approx((closes[-1] / mean - 1) * 100, abs=0.01)
    word = s["crypto_regime"]["v"][-1]
    assert word.startswith("above" if closes[-1] > mean else "below")
    assert word.endswith("volatile" if s["btc_vol"]["v"][-1] >= 60 else "calm")



def test_crypto_regime_needs_consecutive_days(tmp_path):
    """Rows are days with ticks: a window across a hole in the tape is skipped, not stretched."""
    for root, hole in ((tmp_path / "a", range(20, 23)), (tmp_path / "b", range(10, 13))):
        days = 60 if root.name == "a" else 80
        btc(root, days)
        tape_dir = root / "tape" / "coinbase"
        for f in tape_dir.glob("*.jsonl"):  # drop the hole's ticks
            keep = [x for x in f.read_text().splitlines()
                    if not any((date(2026, 12, 1) - timedelta(days=days - 1 - k)).isoformat()
                               in json.loads(x)["source_ts"][:10] for k in hole)]
            f.write_text("".join(x + "\n" for x in keep))
    s = {x["id"]: x for x in chart(analysis.market(tmp_path / "a", NOW),
                                   "market.breadth")["series"]}
    assert s["crypto_regime"]["v"] == [] and s["crypto_regime"]["note"] == (
        "waits for 50 days in a row, your tape has a gap")
    s = {x["id"]: x for x in chart(analysis.market(tmp_path / "b", NOW),
                                   "market.breadth")["series"]}
    first = date(2026, 12, 1) - timedelta(days=80 - 1 - 62)  # the 50th day after the hole
    assert s["crypto_regime"]["t"][0] == first.isoformat()
    assert len(s["crypto_regime"]["v"]) == 78 - 62 + 1


def test_correlation_goes_stale_on_the_live_tail(tmp_path):
    last = date(2026, 11, 24)
    prints(tmp_path, {"AAA": 35, "BBB": 35}, last)
    names(tmp_path, ["AAA", "BBB"], None)
    m = analysis.market(tmp_path, NOW)
    src = m["sources"]["tape_closes"]
    assert src["state"] == "stale" and src["note"] == "no close after Tue 24 Nov"
    assert src["since"] and src["ring"] == 1.0
    assert chart(m, "market.correlation")["headline"].startswith("Stale · closes to Tue 24 Nov · ")
    past = analysis.market(tmp_path, NOW, to=last)  # a past view has no live tail
    assert past["sources"]["tape_closes"]["state"] == "ok"
    assert not chart(past, "market.correlation")["headline"].startswith("Stale")


def test_correlation_needs_30_shared_sessions(tmp_path):
    prints(tmp_path, {"AAA": 32, "BBB": 32, "CCC": 31}, LAST)  # one is Friday's half day
    names(tmp_path, ["AAA", "BBB", "CCC"], None)
    s = chart(analysis.market(tmp_path, NOW), "market.correlation")["series"][0]
    got = {(a, b): (v, n) for a, b, v, n in zip(s["a"], s["b"], s["v"], s["n"])}
    assert got["AAA", "BBB"][1] == 30 and got["AAA", "BBB"][0] is not None
    assert got["AAA", "CCC"] == (None, 29) and got["BBB", "CCC"] == (None, 29)


def test_moomoo_alone_fills_correlation_and_the_next_two_weeks(tmp_path):
    """The owner's first day: signed in to moomoo, nothing on the tape, no key."""
    feeds(tmp_path, moomoo=(3, 600, "ok"))
    names(tmp_path, ["AAA", "BBB", "HK.00700"], None)
    first = chart(analysis.market(tmp_path, NOW), "market.events")
    assert first["headline"] == "Next 2 weeks: the earnings calendar isn't in yet"
    cal = {"ts": "2026-12-01T09:00:00+00:00", "from": "2026-12-01", "to": "2026-12-31",
           "whole": True, "undated": []}
    folder = tmp_path / moomoo_history.DAILY
    folder.mkdir(parents=True)
    (tmp_path / moomoo_lists.EARNINGS).write_text(json.dumps({
        "US": cal | {"dates": {"AAA": "2026-12-09", "BBB": "2026-12-28", "ZZZ": "2026-12-02"}},
        "HK": cal | {"dates": {"HK.00700": "2026-12-03"}}}))
    for j, s in enumerate(("AAA", "BBB", "HK.00700")):
        (folder / f"{s}.json").write_text(json.dumps({"symbol": s, "ts": NOW.isoformat(), "bars": [
            {"date": d.isoformat(), "open": 9, "high": 12, "low": 8, "volume": 1,
             "close": round(10 + math.sin(k / 3 + j), 2)} for k, d in enumerate(sessions(70, LAST))
        ]}))
    m = analysis.market(tmp_path, NOW)
    events, corr = chart(m, "market.events"), chart(m, "market.correlation")
    assert [(e["t"], e["label"], e["ref"]) for e in events["markers"]] == [
        ("2026-12-03", "HK.00700 earnings", None), ("2026-12-09", "AAA earnings", None)]
    assert events["markers"][1]["touches"]["watchlist"] == ["AAA"] and events["state"] == "ok"
    assert m["sources"]["moomoo_cal"]["state"] == "ok" and "finnhub_cal" not in m["sources"]
    assert corr["state"] == "ok" and min(corr["series"][0]["n"]) >= 55  # Hong Kong's own holidays
    assert m["sources"]["tape_closes"]["feed"].startswith(analysis.ADJUSTED)
    board = chart(m, "market.breadth")  # no day of Bitcoin yet: said once, no empty lanes
    assert "crypto_regime" not in m["sources"]
    assert board["state_text"].count("50 days of recording") == 1


def test_earnings_come_from_each_calendar_that_has_the_name(tmp_path):
    feeds(tmp_path, moomoo=(3, 600, "ok"))
    names(tmp_path, ["AAA", "HK.00700", "BTC-USD"], None)
    path = tmp_path / moomoo_lists.EARNINGS
    path.parent.mkdir(parents=True)
    cal = {"ts": "2026-12-01T09:00:00+00:00", "from": "2026-12-01", "to": "2026-12-31",
           "whole": True, "undated": []}
    us, hk = cal | {"dates": {"AAA": "2026-12-09"}}, cal | {"dates": {"HK.00700": "2026-12-03"}}
    said = lambda: chart(analysis.market(tmp_path, NOW), "market.events")  # noqa: E731
    for broken in ({}, {"HK": None}, {"HK": cal | {"dates": {"HK.00700": "soon"}}}):
        path.write_text(json.dumps({"US": us} | broken))  # one market's answer never hides another's
        assert [e["label"] for e in said()["markers"]] == ["AAA earnings"]
        assert said()["state"] == "partial" and said()["headline"].endswith(
            " · HK dates aren't in yet")
    path.write_text(json.dumps({"US": us, "HK": hk}))
    earnings(tmp_path, [("AAA", "2026-12-08", "amc")], ["AAA"])  # Finnhub has no Hong Kong names
    m = analysis.market(tmp_path, NOW)
    assert [(e["label"], e["src"]) for e in chart(m, "market.events")["markers"]] == [
        ("HK.00700 earnings", "moomoo_cal"), ("AAA earnings, after the close", "finnhub_cal")]
    assert chart(m, "market.events")["state"] == "ok"
    assert {"moomoo_cal", "finnhub_cal"} <= m["sources"].keys()


def test_with_only_crypto_names_a_calendar_that_is_in_says_so(tmp_path):
    feeds(tmp_path, moomoo=(3, 600, "ok"))
    names(tmp_path, ["BTC-USD"], None)
    path = tmp_path / moomoo_lists.EARNINGS
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"US": {"ts": NOW.isoformat(), "whole": True, "dates": {}}}))
    c = chart(analysis.market(tmp_path, NOW), "market.events")
    assert c["headline"] == "No earnings dates for your names in the next 2 weeks"


def test_one_date_a_name_when_finnhub_no_longer_asks_for_it(tmp_path):
    feeds(tmp_path, moomoo=(3, 600, "ok"))
    names(tmp_path, ["BBB"], "AAA")  # AAA left the watchlist, its plan is still open
    earnings(tmp_path, [("AAA", "2026-12-08", "amc"), ("BBB", "2026-12-09", "")], ["BBB"])
    path = tmp_path / moomoo_lists.EARNINGS
    path.parent.mkdir(parents=True)

    def said(now: datetime, dates: dict, came: datetime | None = None) -> tuple:
        path.write_text(json.dumps({"US": {"ts": (came or now - timedelta(hours=1)).isoformat(),
                                           "whole": True, "dates": dates}}))
        m = analysis.market(tmp_path, now)
        c = chart(m, "market.events")
        return ([(e["label"], e["t"], e["src"]) for e in c["markers"]],
                sorted(k for k in m["sources"] if k.endswith("_cal")), c["headline"][:5])

    moved, bbb = ("AAA earnings", "2026-12-07", "moomoo_cal"), "BBB earnings"
    kept = [("AAA earnings, after the close", "2026-12-08", "finnhub_cal"),
            (bbb, "2026-12-09", "finnhub_cal")]
    assert said(NOW, {"AAA": "2026-12-07", "BBB": "2026-12-10"}) == (kept, ["finnhub_cal"], "2 ear")
    later = NOW + timedelta(days=4)
    for dates in ({}, {"AAA": "2026-11-10", "BBB": "2026-11-11"}):  # moomoo's is older than that
        assert said(later, dates, came=NOW - timedelta(days=20)) == (kept, ["finnhub_cal"], "Stale")
    # Finnhub went quiet and moomoo answered since: its answer stands for both.
    assert said(later, {"AAA": "2026-12-07", "BBB": "2026-12-10"}) == (
        [moved, (bbb, "2026-12-10", "moomoo_cal")], ["moomoo_cal"], "2 ear")
    assert said(later, {"AAA": "2026-12-07"}) == (  # and what only Finnhub had is shown as old
        [moved, (bbb, "2026-12-09", "finnhub_cal")], ["finnhub_cal", "moomoo_cal"], "Stale")


# ---------------------------------------------------------------- the adapter


def test_parse_keeps_rows_as_text_and_refuses_a_changed_shape():
    rows = monty.parse("uptrend", b"\xef\xbb\xbf worksheet ,date,count,total,ratio,ma_10,slope,"
                       b"trend\nall,2026-11-30,150,500,0.3,0.29,0.001,up\nall,bad,1,1,1,1,1,up\n")
    assert rows == [("all", "2026-11-30T21:00:00+00:00", {
        "worksheet": "all", "date": "2026-11-30", "count": "150", "total": "500",
        "ratio": "0.3", "ma_10": "0.29", "slope": "0.001", "trend": "up"})]
    with pytest.raises(ValueError, match="Breadth_Index_8MA"):
        monty.parse("breadth", b"Date,S&P500_Price\n2026-11-30,1\n")


def test_store_appends_only_new_or_changed_rows_and_never_rewrites(tmp_path):
    days = sessions(3, LAST)
    tape = Tape(tmp_path, {"monty": load_feeds()["monty"]["licence"]})
    known: dict = {}
    assert monty.store(At(tape, "2026-11-27T23:05:00+00:00"), "breadth",
                       breadth_csv(days[:2], False), known) == 2
    before = b"".join(p.read_bytes() for p in sorted((tmp_path / "tape/monty").glob("*.jsonl")))
    revised = breadth_csv(days, False).replace(b"5801,", b"5801.5,")
    assert monty.store(At(tape, "2026-11-30T23:05:00+00:00"), "breadth", revised, known) == 2
    tape.close()
    files = sorted((tmp_path / "tape/monty").glob("*.jsonl"))
    assert files[0].read_bytes() == before  # the first day's records are untouched
    rows, fetched = monty.latest(tmp_path)
    assert fetched == {"breadth": "2026-11-30T23:05:00+00:00"}
    recs = [json.loads(x) for f in files for x in f.read_text().splitlines()]
    assert all(r["no_train"] and not r["purge_on_cancel"] for r in recs)
    assert [r["feed"] for r in recs] == ["breadth", "breadth", "fetch", "breadth", "breadth",
                                         "fetch"]
    assert rows["breadth", None, str(days[1])]["payload"]["S&P500_Price"] == "5801.5"
    old, _ = monty.latest(tmp_path, datetime(2026, 11, 28, tzinfo=UTC))  # point in time
    assert old["breadth", None, str(days[1])]["payload"]["S&P500_Price"] == "5801"


def test_due_is_the_last_trading_day_after_the_close():
    ny = lambda *a: datetime(*a, tzinfo=UTC)  # noqa: E731
    assert monty.due(ny(2026, 12, 1, 22, 59)) == ny(2026, 11, 30, 23)  # Tue 17:59 ET
    assert monty.due(ny(2026, 12, 1, 23, 0)) == ny(2026, 12, 1, 23)
    assert monty.due(ny(2026, 11, 29, 12)) == ny(2026, 11, 27, 23)  # Sunday: Friday's
    assert monty.due(ny(2026, 11, 27, 6)) == ny(2026, 11, 25, 23)  # after Thanksgiving


class StubNet:
    """The core's net client, stubbed: no network. Serves each file's CSV and counts calls."""

    def __init__(self, bodies):
        self.bodies, self.calls = bodies, []

    async def get(self, url, vendor, **kw):
        assert vendor == "monty"
        self.calls.append(url)
        for feed, (u, *_) in monty.FILES.items():
            if u == url:
                return 200, {}, self.bodies[feed]
        raise AssertionError(url)


class Beats:
    def __init__(self):
        self.at = []

    def beat(self, feed, ts=None):
        self.at.append(ts)


def test_fetches_once_a_day_even_across_a_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    days = sessions(3, LAST)
    net = StubNet({"breadth": breadth_csv(days, False), "uptrend": uptrend_csv(days, False)})
    clock = [datetime(2026, 12, 1, 0, 30, tzinfo=UTC)]  # Mon 19:30 ET
    monkeypatch.setattr(monty, "now", lambda: clock[0])

    async def once():
        tape, beats, stop = Tape(tmp_path, {"monty": load_feeds()["monty"]["licence"]}), \
            Beats(), asyncio.Event()
        task = asyncio.create_task(monty.run(net, tape, beats, load_feeds()["monty"], stop))
        await asyncio.sleep(0.2)
        stop.set()
        await task
        tape.close()
        return beats

    beats = asyncio.run(once())
    assert len(net.calls) == 2 and beats.at
    beats = asyncio.run(once())  # a restart the same evening: nothing fetched
    assert len(net.calls) == 2 and beats.at  # the last fetch still counts as a beat
    clock[0] = datetime(2026, 12, 1, 23, 1, tzinfo=UTC)  # Tue 18:01 ET: the next fetch
    asyncio.run(once())
    assert len(net.calls) == 4
    recs = [json.loads(x) for f in (tmp_path / "tape/monty").glob("*.jsonl")
            for x in f.read_text().splitlines()]
    assert sum(r["feed"] == "fetch" for r in recs) == 4
    # 3 breadth rows, 3 x 12 uptrend rows less the one left out: unchanged rows not again
    assert sum(r["feed"] != "fetch" for r in recs) == 3 + 3 * 12 - 1


def test_the_feed_has_its_hosts_licence_and_a_two_trading_day_limit(tmp_path):
    cfg = load_feeds()["monty"]
    assert cfg["hosts"] == ["tradermonty.github.io", "raw.githubusercontent.com"]
    assert cfg["env"] is None and cfg["cadence"] == {"trading_days": 2}
    assert cfg["licence"]["no_train"] and not cfg["licence"]["relay_ok"]
    assert {u.split("/")[2] for u, *_ in monty.FILES.values()} == set(cfg["hosts"])
    clock = [datetime(2026, 11, 30, 23, 5, tzinfo=UTC)]  # Monday's fetch, 18:05 ET
    health = Health(tmp_path, {"monty": cfg["cadence"]}, now=lambda: clock[0])
    health.beat("monty")
    clock[0] = datetime(2026, 12, 3, 4, 59, tzinfo=UTC)  # Wed 23:59 ET: Tue and Wed missed
    assert health.check() == []
    clock[0] = datetime(2026, 12, 3, 5, 0, 1, tzinfo=UTC)
    assert health.check() == ["monty"]
