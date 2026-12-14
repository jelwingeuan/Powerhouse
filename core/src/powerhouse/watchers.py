"""Watchers: plain code on the tape (no LLM); each hit queues one outbox row for the router.

Halts and 8-K items 1.01, 2.02, 5.02 on watchlist names are P1; an S-3 or 424B on one is
P2 (the digest). Plan levels: within 0.5 ATR of the entry is P1, the stop breached is P0.
Until the journal stores plans (M5), they come from <data>/plans.yaml, the entry a price
or a zone, the side from where the stop sits:
  - {id: P-0142, symbol: NVDA, entry: [140.5, 141.2], stop: 137.8}
Feed blind is Health's. Only today's (New York) halts and filings alert, so a restart or a
feed listing old items stays quiet.
"""

import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from powerhouse import collectors
from powerhouse.router import insert_alert

log = logging.getLogger(__name__)

NEW_YORK = ZoneInfo("America/New_York")
ITEMS = {"1.01", "2.02", "5.02"}
ITEM = re.compile(r"Item (\d+\.\d+)")
NEAR_ATR = 0.5
NEAR_PCT = 0.01  # until an ATR exists: the spec gives none, so 1% of the price
ATR_DAYS = 14
PRICE = {("finnhub", "trade"): "p", ("moomoo", "snapshot"): "last_price",
         ("coinbase", "ticker"): "price", ("kraken", "ticker"): "last"}
EQUITY = ("finnhub", "moomoo")  # equity price sources, in PRICE order: Finnhub first
LABEL = {"halts": "Nasdaq halts", "edgar": "SEC EDGAR", "finnhub": "Finnhub",
         "moomoo": "moomoo", "coinbase": "Coinbase", "kraken": "Kraken"}
WATCHLIST = "on your watchlist"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"  # CIK to ticker, keyless
DAY_S, RETRY_S = 86400.0, 3600.0


def wilder_atr(bars: list[dict], n: int = ATR_DAYS) -> float | None:
    """n-day Wilder ATR of daily bars (any order); None until n + 1 bars exist."""
    bars = sorted(bars, key=lambda b: b["date"])
    tr = [
        max(b["high"] - b["low"], abs(b["high"] - a["close"]), abs(b["low"] - a["close"]))
        for a, b in zip(bars, bars[1:])
    ]
    if len(tr) < n:
        return None
    atr = sum(tr[:n]) / n
    for x in tr[n:]:
        atr = (atr * (n - 1) + x) / n
    return atr


def _plan(p: dict) -> dict:
    entry = p["entry"] if isinstance(p["entry"], list) else [p["entry"]]
    lo, hi = min(map(float, entry)), max(map(float, entry))
    return {"id": str(p.get("id") or "").strip(), "symbol": str(p["symbol"]).strip().upper(),
            "lo": lo, "hi": hi, "stop": float(p["stop"])}


def _day(ts: str):
    return datetime.fromisoformat(ts).astimezone(NEW_YORK).date()


class Watchers:
    """A Tape listener. The core calls refresh() every minute and sets `on` per tick."""

    def __init__(self, data_dir: Path, db, plans: list[dict] | None = None):
        self.data = Path(data_dir)
        self.db = db
        self.given = plans
        self.on = True  # False in FULL_STOP: the watchers stop
        self.refresh()

    def refresh(self) -> None:
        """Re-read the watchlist, plans, ATRs and the SEC CIK map."""
        self.watchlist = set(collectors.watchlist())
        self.plans = []
        for p in self.given if self.given is not None else self._read_plans():
            try:
                self.plans.append(_plan(p))
            except (KeyError, TypeError, ValueError, AttributeError):
                log.warning("plans.yaml: skipped %r", p)
        self.atr = {}
        for symbol in {p["symbol"] for p in self.plans}:
            try:
                atr = wilder_atr(self._json(self.data / "cache" / "fmp" / f"{symbol}.json")["bars"])
            except (TypeError, KeyError, ValueError):  # no usable bars yet: ATR warming up
                atr = None
            if atr:
                self.atr[symbol] = atr
        try:
            sec = self._json(self.data / "cache" / "sec" / "company_tickers.json")
            self.ciks = {
                f"{int(r['cik_str']):010d}": r["ticker"]
                for r in sec.values()
                if r["ticker"] in self.watchlist
            }
        except (AttributeError, TypeError, KeyError, ValueError):  # not fetched yet, or bad
            self.ciks = {}

    def _read_plans(self) -> list:
        try:
            doc = yaml.safe_load((self.data / "plans.yaml").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, yaml.YAMLError) as e:  # a half-saved edit: no plans until it's fixed
            log.warning("plans.yaml unreadable: %s", e)
            return []
        return doc if isinstance(doc, list) else []

    @staticmethod
    def _json(path: Path):
        try:
            return json.loads(path.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            log.warning("%s unreadable: %s", path.name, e)
            return None

    def __call__(self, rec: dict) -> None:
        source, symbol, p = rec["source"], rec["symbol"], rec["payload"]
        if not self.on or (source not in ("halts", "edgar") and (source, rec["feed"]) not in PRICE):
            return
        now = datetime.fromisoformat(rec["received_ts"])
        seen = rec["source_ts"] or rec["received_ts"]
        age_s = (now - datetime.fromisoformat(seen)).total_seconds()
        today = _day(seen) == _day(rec["received_ts"])
        if source == "halts" and symbol in self.watchlist and today:
            resumes = p.get("ResumptionTradeTime")
            why = WATCHLIST + (f" · resumes {resumes} ET" if resumes else "")
            event = f"halted {p.get('ReasonCode') or 'no code'}"
            self._alert("P1", "halt", symbol, event, why, source, age_s, now)
        elif source == "edgar" and symbol in self.ciks and today:
            form = p.get("form") or ""
            items = sorted(set(ITEM.findall(p.get("summary") or "")) & ITEMS)
            if form == "8-K" and items:
                event = f"8-K item{'s' if len(items) > 1 else ''} {', '.join(items)}"
                self._alert("P1", "filing", self.ciks[symbol], event, WATCHLIST, source, age_s, now)
            elif form.startswith(("S-3", "424B")):
                self._alert("P2", "filing", self.ciks[symbol], form, WATCHLIST, source, age_s, now)
        elif (source, rec["feed"]) in PRICE:
            price = float(p[PRICE[source, rec["feed"]]])
            for plan in self.plans:
                if plan["symbol"] == symbol:
                    self._levels(plan, price, source, age_s, now)

    def _levels(self, plan: dict, price: float, source: str, age_s: float, now) -> None:
        why = f"your plan {plan['id']}".strip()
        stop = plan["stop"]
        if price <= stop if stop < plan["lo"] else price >= stop:  # long if the stop is below
            event = f"stop breached at {stop:g}"
            # Once per plan level, not once a day, until M5 marks the plan invalidated.
            fired = self.db.execute(
                "SELECT 1 FROM outbox WHERE kind='plan' AND priority='P0' AND instrument=?"
                " AND event=?", (plan["symbol"], event)
            ).fetchone()
            if not fired:
                self._alert("P0", "plan", plan["symbol"], event, why, source, age_s, now)
            return
        gap = max(plan["lo"] - price, price - plan["hi"], 0.0)
        atr = self.atr.get(plan["symbol"])
        if atr and gap <= NEAR_ATR * atr:
            why += f" · {gap / atr:.1f} ATR"
        elif not atr and gap <= NEAR_PCT * price:
            why += f" · {gap / price:.1%} · ATR warming up"
        else:
            return
        self._alert("P1", "plan", plan["symbol"], "near your entry", why, source, age_s, now)

    def _alert(self, priority, kind, symbol, event, why, source, age_s, now) -> None:
        insert_alert(self.db, priority, kind, symbol, event, why, LABEL.get(source, source),
                     age_s, now)


async def sec_tickers(net, data_dir: Path, user_agent: str, stop) -> None:
    """Daily: SEC company_tickers.json into cache/sec/, the CIK map the EDGAR watcher reads."""
    path = Path(data_dir) / "cache" / "sec" / "company_tickers.json"
    while True:
        ok = False
        try:
            headers = {"User-Agent": user_agent}
            status, _, body = await net.get(TICKERS_URL, "edgar", headers=headers)
            if status == 200:
                json.loads(body)  # only a whole file replaces the last one
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(path.name + ".tmp")
                tmp.write_bytes(body)
                os.replace(tmp, path)
                ok = True
            else:
                log.warning("sec tickers HTTP %s", status)
        except Exception as e:  # a bad fetch waits for the retry
            log.warning("sec tickers: %r", e)
        if await collectors.wait(stop, DAY_S if ok else RETRY_S):
            return
