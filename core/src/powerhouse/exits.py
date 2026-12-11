"""Exit levels and units for a plan the owner writes: calculators, in exact cents.

The owner runs these (python -m powerhouse.desk) and copies the numbers into plans.yaml;
nothing here writes a plan. The maths is ported from day-trader-skill's trader-exit and
trader-budget (THIRD_PARTY.md); a LONG matches upstream to the cent, a SHORT is its mirror.

Stops (rounded to the cent away from the entry: down for a long, up for a short):
  or-mid     the opening-range midpoint
  or-low     the opening-range low (a long's), or-high the high (a short's)
  price:X    your price
  pct:X      X percent under the entry (over it for a short)
  atr:K      K times the ATR of the session's bars up to the entry bar, under the entry
Targets (the distance rounded half up to the cent): nR (1R, 1.5R, 2R ...) is entry + n x
risk (minus for a short), price:X is your price.

Refused with the reason (ValueError): a stop on the wrong side of the entry, a target on
the wrong side, a risk under 0.05% of the price (inside the spread's noise).

units(): the floor of the smallest cap, as upstream's size_trade sizes shares: max loss
(max_loss_usd / risk a unit), position cap (budget x max_position_pct / entry), max order
(max_order_usd / entry) and cash ((budget minus cash_buffer_pct of it) / entry). A cap
without its rules.yaml desk value is skipped. Whole units for stocks, 8 decimals for crypto.
"""

import re
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
MIN_RISK_PCT = Decimal("0.05")  # a risk under 0.05% of the price is inside the spread's noise
ATR_BARS = 14
WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}


def _d(x) -> Decimal:
    if isinstance(x, Decimal):
        d = x
    else:
        try:
            d = Decimal(repr(x) if isinstance(x, float)
                        else str(x).strip().lstrip("$").replace(",", ""))
        except InvalidOperation:
            raise ValueError(f"{x!r} is not a number") from None
    if not d.is_finite():
        raise ValueError(f"{x!r} is not a number")
    return d


def _cents(x) -> Decimal:
    return _d(x).quantize(CENT, rounding=ROUND_HALF_UP)


def _num(x) -> str:
    """1, 1.5, 358.325: no trailing zeros."""
    return format(_d(x).normalize(), "f")


def money(x) -> str:
    return f"${_d(x).quantize(CENT, rounding=ROUND_HALF_UP):,f}"


def _ratio(x) -> str:
    s = f"{float(x):.2f}"
    return s[:-1] if s.endswith("0") else s


def _stop_method(text: str) -> tuple[str, Decimal | None]:
    t = str(text).strip().lower()
    if t in ("or-mid", "or-low", "or-high"):
        return t, None
    m = re.fullmatch(r"(price|pct|atr):\s*\$?([0-9][0-9,]*\.?[0-9]*)", t)
    if not m:
        raise ValueError(f"the stop is or-mid, or-low, or-high, price:X, pct:X or atr:K (got {text!r})")
    kind, val = m[1], _d(m[2])
    if val <= 0:
        raise ValueError(f"a {kind} stop needs a number above 0")
    if kind == "pct" and val >= 100:
        raise ValueError("a pct:X stop needs X under 100")
    return kind, val


def _target_method(text: str) -> tuple[str, Decimal]:
    t = str(text).strip()
    m = re.fullmatch(r"([0-9]*\.?[0-9]+)\s*[Rr]", t)
    if m:
        r = _d(m[1])
        if r <= 0:
            raise ValueError("the target needs an R multiple above 0, like 1R or 2R")
        return "r", r
    m = re.fullmatch(r"price:\s*\$?([0-9][0-9,]*\.?[0-9]*)", t.lower())
    if m:
        return "price", _d(m[1])
    raise ValueError(f"the target is 2R, 1R, 1.5R ... or price:X (got {text!r})")


def _r_label(r: Decimal) -> str:
    n = int(r) if r == r.to_integral_value() else None
    return f"{_num(r)}R ({WORDS.get(n, _num(r))} times the risk)"


def levels(entry, side: str, stop_method: str, target_method: str, or_high=None, or_low=None,
           atr=None, atr_bars=None) -> dict:
    """{entry, side, stop, stop_label, stop_detail, target, target_label, risk, reward_risk}
    in exact cents (Decimal). Raises ValueError with the plain reason."""
    side = str(side).strip().upper()
    if side not in ("LONG", "SHORT"):
        raise ValueError("the side is LONG or SHORT")
    long = side == "LONG"
    sign = 1 if long else -1
    under = "under" if long else "over"
    kind, val = _stop_method(stop_method)
    t_kind, t_val = _target_method(target_method)
    e = _cents(entry)
    if e <= 0:
        raise ValueError("the entry price must be above $0")
    detail = ""
    if kind.startswith("or-"):
        if or_high is None or or_low is None:
            raise ValueError(f"an {kind} stop needs the opening range (its high and low)")
        oh, ol = _cents(or_high), _cents(or_low)
        if oh <= ol:
            raise ValueError(f"the opening-range high {money(oh)} must be above its low {money(ol)}")
        if kind == "or-mid":
            raw, label = (oh + ol) / 2, "opening-range midpoint"
            detail = f"({money(oh)} + {money(ol)}) / 2 = ${_num(raw)}"
        else:
            raw, label = (ol, "opening-range low") if kind == "or-low" else (oh, "opening-range high")
    elif kind == "price":
        raw, label = val, "your price"
    elif kind == "pct":
        raw = e * (1 - sign * val / 100)
        label = f"{_num(val)}% {under} the entry"
        detail = f"{money(e)} x (1 {'-' if long else '+'} {_num(val)}%) = ${_num(raw)}"
    else:
        if atr is None:
            raise ValueError("an atr stop needs the session's bars")
        a = _d(round(atr, 6))
        raw = e - sign * val * a
        label = f"{_num(val)} x ATR({atr_bars}) {under} the entry"
        detail = (f"ATR ${_num(a.quantize(Decimal('0.0001')))} over the {atr_bars} bars to the entry"
                  + (" (fewer than 14 so far)" if atr_bars < ATR_BARS else ""))
    stop = raw.quantize(CENT, rounding=ROUND_FLOOR if long else ROUND_CEILING)
    if stop != raw:
        way = "rounded down" if long else "rounded up"
        detail = f"{detail}, {way}" if detail else f"${_num(raw)} {way}"
    if (stop >= e) if long else (stop <= e):
        raise ValueError(f"the stop {money(stop)} ({label}) is at or {'above' if long else 'below'} "
                         f"the entry {money(e)}: a {side.lower()}'s stop goes {under} the entry")
    if stop <= 0:
        raise ValueError(f"the stop works out to {money(stop)}: pick a stop above $0")
    risk = (e - stop) * sign
    floor_risk = e * MIN_RISK_PCT / 100
    if risk < floor_risk:
        raise ValueError(f"the stop is {money(risk)} from the entry, less than 0.05% of the price "
                         f"({money(floor_risk)} on {money(e)}): too tight to survive the spread, "
                         "normal wiggle would stop you out. Widen it.")
    if t_kind == "r":
        target, t_label = e + sign * _cents(t_val * risk), _r_label(t_val)
    else:
        target, t_label = _cents(t_val), None
    if (target <= e) if long else (target >= e):
        raise ValueError(f"the target {money(target)} is at or {'below' if long else 'above'} the "
                         f"entry {money(e)}: a {side.lower()}'s target goes "
                         f"{'above' if long else 'below'} it")
    rr = ((target - e) * sign / risk).quantize(CENT, rounding=ROUND_HALF_UP)
    return {"entry": e, "side": side, "stop": stop, "stop_label": label, "stop_detail": detail,
            "target": target, "target_label": t_label or f"your price ({_ratio(rr)}R)",
            "risk": risk, "reward_risk": rr}


def atr(bars: list[dict], n: int = ATR_BARS) -> tuple[float, int]:
    """(average true range of the last n bars, how many it used: all when fewer than n).
    The first bar uses its own high - low (no overnight gap). Pass the session's closed bars
    up to and including the entry bar, read through intraday.bars_until (no lookahead)."""
    trs, prev = [], None
    for b in bars:
        tr = b["h"] - b["l"]
        if prev is not None:
            tr = max(tr, abs(b["h"] - prev), abs(b["l"] - prev))
        trs.append(tr)
        prev = b["c"]
    use = trs[-n:]
    if not use:
        raise ValueError("no closed bar in the session yet: no ATR")
    return sum(use) / len(use), len(use)


def units(entry, stop, rules: dict, crypto: bool = False) -> dict:
    """{units, loss_at_stop, limit (the cap that binds), caps [{name, usd, units}], risk,
    reason (None, or why it is zero units)} for rules.yaml's desk block."""
    e, s = _d(entry), _d(stop)
    if not crypto:
        e, s = _cents(e), _cents(s)
    risk = abs(e - s)
    step = Decimal("1e-8") if crypto else Decimal(1)
    zero = {"units": Decimal(0), "loss_at_stop": Decimal("0.00"), "limit": None, "caps": [],
            "risk": risk}
    if not risk or e <= 0:
        return zero | {"reason": "the stop is at the entry: there is no risk to size against"}
    budget = rules.get("budget")
    caps = []
    for name, usd, per in (
            ("max loss", rules.get("max_loss_usd"), risk),
            ("position cap", budget and rules.get("max_position_pct")
             and _d(budget) * _d(rules["max_position_pct"]) / 100, e),
            ("max order", rules.get("max_order_usd"), e),
            ("cash", budget and _d(budget) - _cents(_d(budget)
                                                     * _d(rules.get("cash_buffer_pct") or 0) / 100), e)):
        if usd:
            usd = max(_cents(usd), Decimal(0))
            caps.append({"name": name, "usd": usd,
                         "units": (usd / per).quantize(step, rounding=ROUND_FLOOR)})
    if not caps:
        return zero | {"reason": "nothing to size against: set budget or max_loss_usd under desk: "
                                 "in rules.yaml"}
    bound = min(caps, key=lambda c: c["units"])  # the first of equals, in upstream's order
    n = bound["units"]
    reason = None
    if not n:
        if bound["name"] == "max loss":
            reason = (f"one unit risks {money(risk)} (entry {money(e)}, stop {money(s)}), more than "
                      f"your {money(bound['usd'])} max loss")
        else:
            reason = (f"one unit costs {money(e)}, more than your {bound['name']} limit of "
                      f"{money(bound['usd'])}")
    return {"units": n, "loss_at_stop": _cents(n * risk), "limit": bound["name"], "caps": caps,
            "risk": risk, "reason": reason}
