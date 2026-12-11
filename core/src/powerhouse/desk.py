"""The desk's exit helper, a calculator the owner runs: stop, target, R and units, in plain
words, and a plans.yaml snippet to paste (the id is the owner's to set). It writes nothing.

    uv run python -m powerhouse.desk exit --symbol TSLA --entry 364.18 \\
        --or-high 362.18 --or-low 354.47 --stop or-mid --target 1R
    uv run python -m powerhouse.desk exit --symbol TSLA --entry 364.18 --stop atr:1.5 \\
        --at "2026-10-19 10:15"

An atr:K stop reads the session's bars from the owner's tape (PH_DATA_DIR) through
intraday.bars_until, up to --at (New York time): the entry bar and the ones before it, never
a later one. Units come from the "desk:" block of <data>/rules.yaml (exits.units).
"""

import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml

from powerhouse import exits, intraday
from powerhouse.clock import NEW_YORK
from powerhouse.entries import crypto as is_crypto

NOTE = "A stop is a plan, not a guarantee: a gap or a fast market can fill past it."
DISCLAIMER = "Analysis and education, not financial advice."


def session_bars(data: Path, symbol: str, at: datetime, interval: str = "5m",
                 crypto: bool = False) -> list[dict]:
    """The bars of at's session (New York day, UTC day for crypto) closed by at."""
    bars = intraday.bars_until(data, symbol, interval, at, crypto=crypto)
    day = (at.astimezone(NEW_YORK) if not crypto else at.astimezone(UTC)).date()
    return next((s["bars"] for s in intraday.split_sessions(bars, crypto)
                 if s["day"] == day.isoformat()), [])


def _desk_rules(data: Path | None) -> dict:
    if data is None:
        return {}
    try:
        doc = yaml.safe_load((data / "rules.yaml").read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        return {}
    desk = doc.get("desk") if isinstance(doc, dict) else None
    return desk if isinstance(desk, dict) else {}


def exit_report(a: argparse.Namespace, data: Path | None) -> str:
    """The plain-words report; ValueError with the reason when refused."""
    symbol = a.symbol.strip().upper()
    crypto = is_crypto(symbol)
    atr = n = None
    if a.stop.strip().lower().startswith("atr:"):
        if data is None:
            raise ValueError("an atr stop reads your tape: set PH_DATA_DIR")
        if not a.at:
            raise ValueError("an atr stop needs --at, the entry time in New York")
        at = datetime.fromisoformat(a.at)
        at = at.replace(tzinfo=NEW_YORK) if at.tzinfo is None else at
        atr, n = exits.atr(session_bars(data, symbol, at, a.interval, crypto))
    lv = exits.levels(a.entry, a.side, a.stop, a.target, a.or_high, a.or_low, atr, n)
    u = exits.units(lv["entry"], lv["stop"], _desk_rules(data), crypto)
    m, num = exits.money, exits._num
    detail = f" ({lv['stop_detail']})" if lv["stop_detail"] else ""
    size = (f"{num(u['units'])} (bound by {u['limit']}) · {m(u['loss_at_stop'])} at the stop"
            if u["units"] else u["reason"])
    return "\n".join([
        f"{symbol} {lv['side']} · entry {m(lv['entry'])}",
        f"Stop    {m(lv['stop'])}  {lv['stop_label']}{detail}",
        f"Target  {m(lv['target'])}  {lv['target_label']}",
        f"Risk    {m(lv['risk'])} a unit · reward:risk {lv['reward_risk']}",
        f"Units   {size}",
        "",
        "For your plans.yaml (set the id yourself):",
        "- id:",
        f"  symbol: {symbol}",
        f"  side: {lv['side']}",
        f"  entry: {lv['entry']}",
        f"  stop: {lv['stop']}",
        f"  target: {lv['target']}",
        "",
        NOTE,
        DISCLAIMER,
    ])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m powerhouse.desk")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("exit", help="stop, target, R and units for an entry you are planning")
    e.add_argument("--symbol", required=True)
    e.add_argument("--entry", required=True)
    e.add_argument("--side", default="LONG", type=str.upper, choices=("LONG", "SHORT"))
    e.add_argument("--stop", default="or-mid", help="or-mid, or-low, or-high, price:X, pct:X, atr:K")
    e.add_argument("--target", default="2R", help="1R, 1.5R, 2R ... or price:X")
    e.add_argument("--or-high")
    e.add_argument("--or-low")
    e.add_argument("--at", help='the entry time in New York, "2026-10-19 10:15" (atr stops)')
    e.add_argument("--interval", default="5m", choices=tuple(intraday.STEP))
    a = p.parse_args(argv)
    data = Path(os.environ["PH_DATA_DIR"]) if os.environ.get("PH_DATA_DIR") else None
    try:
        print(exit_report(a, data))
    except ValueError as err:
        print(f"Refused: {err}\n{DISCLAIMER}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
