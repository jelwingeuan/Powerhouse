"""Runs one posture skill, unmodified and offline, on stored files (skills.run's `stored`).

python -m powerhouse.skill_prices <bars folder> <until> <CSV folder> <script> [its arguments]

The skills fetch prices through their own fmp_client.FMPClient. Here that name is this
module's class, put in sys.modules before the script is loaded: the same methods and shapes,
read from the moomoo daily bars (collectors/moomoo_history.py) dated on or before `until`, so
a run as of a past day sees nothing later. A symbol without a bar on `until` is missing, never
old. The indexes are read as their ETFs (STAND_IN). What moomoo can't supply (VIX, its term
structure, Treasury yields) is None, and the skill takes its own documented missing-data path.
requests answers only with the CSVs in the CSV folder, by file name and also only up to
`until`; anything else fails as a dead network does, a socket of any library included. Of a
skill's REQUIRED_PACKAGES, the ones not installed are dropped: only its own price client,
replaced here, would use them.
"""

import csv
import importlib.util
import io
import json
import sys
import types
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

STAND_IN = {"^GSPC": "SPY", "^IXIC": "QQQ"}
YEAR = 252


class FMPClient:
    folder = Path()  # the bars folder and the last day a run may see, set by main
    until = ""

    def __init__(self, api_key=None):
        self.cache = {}

    def _bars(self, symbol: str) -> list[dict]:
        """Newest first, as FMP sends them."""
        name = STAND_IN.get(symbol, symbol)
        if name not in self.cache:
            try:
                bars = json.loads((self.folder / f"{name}.json").read_bytes())["bars"]
            except (OSError, ValueError, KeyError):
                bars = []
            bars = [{**b, "adjClose": b["close"]} for b in bars if b["date"] <= self.until]
            self.cache[name] = bars[::-1] if bars and bars[-1]["date"] == self.until else []
        return self.cache[name]

    def get_historical_prices(self, symbol: str, days: int = 600) -> dict | None:
        bars = self._bars(symbol)[:days]
        return {"symbol": symbol, "historical": bars} if bars else None

    def get_batch_historical(self, symbols: list[str], days: int = 600) -> dict[str, list[dict]]:
        return {s: self._bars(s)[:days] for s in symbols if self._bars(s)}

    def get_quote(self, symbols: str) -> list[dict] | None:
        """The last bar as a quote: the shape the skills' own daily-bar fallback has."""
        out = []
        for symbol in symbols.split(","):
            bars = self._bars(symbol)
            if not bars:
                continue
            last, before = bars[0], bars[min(1, len(bars) - 1)]["close"]
            out.append({
                "symbol": symbol, "price": last["close"], "previousClose": before,
                "change": round(last["close"] - before, 4),
                "changesPercentage": round((last["close"] / before - 1) * 100, 4),
                "open": last["open"], "dayHigh": last["high"], "dayLow": last["low"],
                "high": last["high"], "low": last["low"], "volume": last["volume"],
                "yearHigh": max(b["high"] for b in bars[:YEAR]),
                "yearLow": min(b["low"] for b in bars[:YEAR])})
        return out or None

    def get_batch_quotes(self, symbols: list[str]) -> dict[str, dict]:
        return {s: q[0] for s in symbols if (q := self.get_quote(s))}

    def get_vix_term_structure(self) -> None:
        return None

    def get_treasury_rates(self, days: int = 600) -> None:
        return None

    def calculate_sma(self, prices: list[float], period: int) -> float:
        """Newest first, over what there is when that is short, as the skills' own."""
        part = prices[:period]
        return sum(part) / len(part)

    def calculate_ema(self, prices: list[float], period: int) -> float:
        ema = self.calculate_sma(prices[-period:], period)
        for p in prices[:-period][::-1]:
            ema += (p - ema) * 2 / (period + 1)
        return ema

    def get_api_stats(self) -> dict:
        return {"cache_entries": len(self.cache), "api_calls_made": 0,
                "rate_limit_reached": False}

    def get_data_mode(self) -> str:
        return "moomoo_daily_bars"


def _csv(path: Path, until: str) -> bytes:
    """A CSV file's rows dated on or before until."""
    reader = csv.DictReader(io.StringIO(path.read_text(encoding="utf-8")))
    day = next(c for c in reader.fieldnames if c.lower() == "date")
    out = io.StringIO()
    writer = csv.DictWriter(out, reader.fieldnames)
    writer.writeheader()
    writer.writerows(r for r in reader if r[day] <= until)
    return out.getvalue().encode("utf-8")


def _no_socket(event: str, args: tuple) -> None:
    if event in ("socket.connect", "socket.getaddrinfo"):
        raise ConnectionError("offline run: no network")


def _offline(folder: Path, until: str) -> None:
    import requests
    from requests.adapters import BaseAdapter

    class Stored(BaseAdapter):
        def send(self, request, **_):
            url = urlsplit(request.url)
            path = folder / PurePosixPath(url.path).name
            if request.method != "GET" or not path.is_file():
                raise requests.ConnectionError(f"offline run: {url.hostname} not stored")
            r = requests.Response()
            r.status_code, r.encoding, r.url, r.request = 200, "utf-8", request.url, request
            r._content = _csv(path, until)
            return r

        def close(self):
            pass

    requests.Session.get_adapter = lambda self, url: Stored()
    sys.addaudithook(_no_socket)


def main(bars: str, until: str, csvs: str, script: str, *args: str):
    sys.dont_write_bytecode = True  # nothing is written beside the skill
    FMPClient.folder, FMPClient.until = Path(bars), until
    client = sys.modules["fmp_client"] = types.ModuleType("fmp_client")
    client.FMPClient = FMPClient
    _offline(Path(csvs), until)
    sys.path[0] = str(Path(script).parent)
    sys.argv = [script, *args]
    spec = importlib.util.spec_from_file_location("posture_skill", script)
    skill = sys.modules["posture_skill"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(skill)
    if hasattr(skill, "REQUIRED_PACKAGES"):
        skill.REQUIRED_PACKAGES = [p for p in skill.REQUIRED_PACKAGES
                                   if importlib.util.find_spec(p)]
    return skill.main()


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
