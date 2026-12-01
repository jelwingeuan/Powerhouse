import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from powerhouse.collectors import edgar, halts
from powerhouse.router import open_outbox
from powerhouse.tape import Tape
from powerhouse.watchers import Watchers, wilder_atr

FIXTURES = Path(__file__).parent / "fixtures"
SEEN = "2026-11-27T16:00:00+00:00"  # the fixtures' day, 11:00 in New York
BANNED = ("buy", "sell", "trade", "send", "execute", "place")
T0 = datetime(2026, 11, 30, 15, 0, tzinfo=UTC)


def rows(db):
    found = db.execute("SELECT priority, instrument, event, text FROM outbox ORDER BY id")
    found = found.fetchall()
    for *_, text in found:
        assert not [w for w in BANNED if w in text.lower()], text
    return found


@pytest.fixture
def watching(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_DATA_DIR", str(tmp_path))
    opened = []

    def start(watchlist, plans=None):
        (tmp_path / "watchlist.yaml").write_text(json.dumps(watchlist))  # JSON is YAML
        opened.append(open_outbox(tmp_path))
        tape = Tape(tmp_path)
        watch = Watchers(tmp_path, opened[-1], plans)
        tape.listeners.append(watch)
        return opened[-1], tape, watch

    yield start
    for db in opened:
        db.close()


def trade(tape, symbol, price, i):
    ts = (T0 + timedelta(seconds=i)).isoformat()
    tape.append("finnhub", "trade", symbol, ts, {"p": price, "s": symbol}, received_ts=ts)


def test_a_planted_halt_on_a_watchlist_name_makes_one_p1(watching):
    db, tape, watch = watching(["EXMP", "DEMO"])
    items = list(halts.parse((FIXTURES / "halts.rss").read_bytes()))
    for _ in range(2):  # the second pass is a restart reading the same feed again
        for symbol, ts, payload in items:
            tape.append("halts", "tradehalts", symbol, ts, payload, received_ts=SEEN)
    watch.on = False  # FULL_STOP: the watchers stop
    tape.append("halts", "tradehalts", "EXMP", SEEN, {"ReasonCode": "T1"}, received_ts=SEEN)
    tape.close()
    # SMPL isn't on the watchlist and DEMO's halt is from an earlier day.
    assert rows(db) == [(
        "P1", "EXMP", "halted LUDP",
        "EXMP · halted LUDP\non your watchlist · resumes 10:52:35 ET\nNasdaq halts · 12m\nJ-1",
    )]


def test_8k_items_and_s3_on_watchlist_names(tmp_path, watching):
    sec = tmp_path / "cache" / "sec"
    sec.mkdir(parents=True)
    tickers = {"0": {"cik_str": 900001, "ticker": "EXMP"}, "1": {"cik_str": 900003,
                                                                 "ticker": "SMPL"}}
    (sec / "company_tickers.json").write_text(json.dumps(tickers))
    db, tape, _ = watching(["EXMP", "SMPL"])
    for cik, ts, payload in edgar.parse((FIXTURES / "edgar.atom").read_bytes()):
        tape.append("edgar", "getcurrent", cik, ts, payload, received_ts=SEEN)
    tape.close()
    # EXMP's Form 4 as issuer is neither an 8-K item nor an offering: no row.
    assert [r[:3] for r in rows(db)] == [("P1", "EXMP", "8-K item 2.02"), ("P2", "SMPL", "S-3")]


def test_a_stop_breached_makes_one_p0(watching):
    plan = {"id": "P-1", "symbol": "AAPL", "entry": [190, 191], "stop": 189.5}
    db, tape, _ = watching([], [plan])
    for i, price in enumerate((195.0, 189.6, 189.4, 189.0, 189.2)):
        trade(tape, "AAPL", price, i)
    trade(tape, "AAPL", 189.1, 86400)  # still through the stop the next day: no second P0
    tape.close()
    [near, stop] = rows(db)
    assert near[:3] == ("P1", "AAPL", "near your entry")
    assert "\nyour plan P-1 · 0.2% · ATR warming up\n" in near[3]
    assert stop[:3] == ("P0", "AAPL", "stop breached at 189.5")


def test_near_entry_is_measured_in_the_fmp_atr(tmp_path, watching):
    bars = [{"date": f"2026-11-{d:02d}", "high": 101, "low": 99, "close": 100}
            for d in range(1, 16)]
    assert wilder_atr(bars[:14]) is None and wilder_atr(bars) == 2.0
    wide, calm = (
        {"date": "2026-11-16", "high": 108, "low": 92, "close": 100},
        {"date": "2026-11-17", "high": 101, "low": 99, "close": 100},
    )
    assert wilder_atr([calm, wide, *bars]) == pytest.approx((3.0 * 13 + 2) / 14)  # Wilder
    fmp = tmp_path / "cache" / "fmp"
    fmp.mkdir(parents=True)
    (fmp / "NVDA.json").write_text(json.dumps({"bars": bars}))
    db, tape, _ = watching([], [{"id": "P-2", "symbol": "NVDA", "entry": 100, "stop": 95}])
    trade(tape, "NVDA", 101.2, 0)  # 0.6 ATR away: not near yet
    trade(tape, "NVDA", 100.6, 1)
    tape.close()
    [near] = rows(db)
    assert "\nyour plan P-2 · 0.3 ATR\n" in near[3]
