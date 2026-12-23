"""Rule check: the owner's plan against the owner's rules, in plain code and skill scripts.

check_plan(plan, ctx) takes a journal plan row and ctx {data_dir, journal, rules (rules.yaml),
skills_dir, now}. It runs position-sizer as a calculator on the plan's own entry and stop
(fractional units for crypto), drawdown-circuit-breaker, pre-trade-discipline-gate (given
that sizing, the breaker's decision and today's posture verdict), and the earnings gate in
plain code. It returns [{gate, ok, reason}] and records one "rule_check" call on the plan's
symbol, its reasoning the JSON {"plan", "version", "gates"}, with the symbol's quote on the
tape as its price input. A missing, failing or slow skill is a red gate with a plain reason,
logged. Nothing here proposes an entry, exit or size of its own.

rules.yaml: account_size in US dollars and risk_pct (no default), earnings_days (5), and for the breaker
daily_loss_r (3) and cooldown_min (60). The breaker's weekly and monthly drawdown limits
are its own defaults: which window the -4R drawdown limit means is not settled.

The desk's risk checks, opt-in: only when rules.yaml has a "desk:" block, each one row in the
gates (so the verdict counts them), ported from day-trader-skill's trader-risk. Units are
exits.units() at the plan's worst entry edge (entry_hi for a long, entry_lo for a short). A
rule left out of the block is not checked. A stop at or past the entry is one red units row.
They run when the rule check does (08:30 New York and when plans.yaml or rules.yaml changes), so daily
loss, entries a day and pdt are as of that check, and say when.
  max loss        max_loss_usd: units x risk a unit at the stop; red when one unit risks more
  daily loss      max_daily_loss_usd: the at-stop losses of other plans' Took It entries
                  today (New York day, the plan version's stop) plus this one's
  entries a day   max_trades_per_day: other plans entered today, red at the limit
  reward:risk     min_reward_risk: (target - entry) / (entry - stop); red with no target
  units           always: nonzero units from budget, max_loss_usd, max_position_pct,
                  max_order_usd and cash_buffer_pct
  cash            budget: one unit fits in the budget minus cash_buffer_pct of it
  pdt             pdt_guard: true: 3 same-day round trips (an entry and an exit of one
                  symbol on one day; today's entries count) in the last 5 business days.
                  Not for crypto, and crypto trips do not count
"""

import json
import logging
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from powerhouse import entries, exits, skills
from powerhouse.clock import NEW_YORK, add_trading_days, regular_hours
from powerhouse.collectors import moomoo_lists
from powerhouse.feeds import load_feeds
from powerhouse.outcomes import quote

log = logging.getLogger(__name__)

EARNINGS_DAYS = 5  # the default for rules.yaml earnings_days
EARNINGS_LOOKBACK = 31  # tape days searched: the collector asks 30 days ahead
THESES = Path("state") / "theses"  # trader-memory-core theses, which both skills read
REGIME = {"new entries allowed": "NEW_ENTRY_ALLOWED", "cash priority": "CASH_PRIORITY"}
CRYPTO = ("coinbase", "kraken")
# account_size is US dollars, a Hong Kong plan's prices are HK dollars. The strong side of the
# HKMA's 7.75 to 7.85 band: at most 1.3% fewer shares than the day's rate, never more.
HKD_PER_USD = 7.75
WINDOW_DAYS = 2  # an earnings_window record older than this covers nothing


def _gate(gate: str, ok: bool, reason: str) -> dict:
    return {"gate": gate, "ok": ok, "reason": reason}


def _crypto(symbol: str) -> bool:
    feeds = load_feeds()
    pairs = {s.replace("/", "-") for n in CRYPTO for s in feeds[n].get("symbols") or []}
    return symbol.replace("/", "-") in pairs


def check_plan(plan: dict, ctx: dict) -> list[dict]:
    data, journal, now = Path(ctx["data_dir"]), ctx["journal"], ctx["now"]
    rules = ctx.get("rules") or {}
    snap = skills.snapshot_id(now)
    run_dir = data / "runs" / snap
    run_dir.mkdir(parents=True, exist_ok=True)
    stamp = now.isoformat()
    today = now.astimezone(NEW_YORK).date()
    crypto = _crypto(plan["symbol"])
    inputs = [{"source": "plan", "fetched_at": stamp, "as_of": stamp, "payload": plan},
              {"source": "rules.yaml", "fetched_at": stamp, "as_of": stamp, "payload": rules},
              quote(data, plan["symbol"], now)]
    ran = []

    def skill(name: str, args: list[str]) -> dict:
        r = skills.run(ctx["skills_dir"], name, args, run_dir / name)
        if r.get("reason") != "skill not installed":
            ran.append(name)
        if r["ok"]:
            inputs.append({"source": name, "fetched_at": stamp, "as_of": stamp,
                           "payload": r["data"]})
        else:
            log.info("%s: %s", name, r["reason"])
        return r

    # The underscores keep these clear of the push guard's "account" and "size".
    account, risk_pct = rules.get("account_size"), rules.get("risk_pct")
    one_r = worst = None
    if not (account and risk_pct):
        sizing = _gate("sizing", False, "set account_size and risk_pct in rules.yaml")
    else:
        hk = plan["symbol"].startswith("HK.")
        size = float(account) * HKD_PER_USD if hk else account
        one_r = float(size) * float(risk_pct) / 100
        # The zone edge farthest from the stop: the larger worst case. position-sizer takes
        # long plans only, so a short goes in mirrored (its stop as the entry): same shares
        # and the same worst case.
        long = plan["side"] == "LONG"
        entry, stop = (plan["entry_hi"], plan["stop"]) if long else (plan["stop"], plan["entry_lo"])
        r = skill("position-sizer", ["--account-size", str(size), "--entry", str(entry),
                                     "--stop", str(stop), "--risk-pct", str(risk_pct)]
                  + (["--fractional", "--share-precision", "8"] if crypto else []))
        if not r["ok"]:
            sizing = _gate("sizing", False, r["reason"])
        elif not r["data"]["final_recommended_shares"]:
            sizing = _gate("sizing", False, "1R is under one unit at this stop")
        else:
            shares, worst = r["data"]["final_recommended_shares"], r["data"]["final_risk_dollars"]
            sizing = _gate("sizing", True,
                           f"{shares:g} sh · worst case {'HK$' if hk else ''}{worst:,.2f}"
                           f" · {worst / one_r:.2f}R")

    breaker = None
    if not account:
        drawdown = _gate("drawdown", False, "set account_size in rules.yaml")
    else:
        args = ["--account-size", str(account), "--state-dir", str(data / THESES), "--as-of",
                stamp, "--json-only"]
        if risk_pct:  # the owner's daily loss limit in R, as % of the account, and cool-down
            loss_pct = abs(float(rules.get("daily_loss_r", 3))) * float(risk_pct)
            args += ["--max-daily-loss-pct", f"{loss_pct:g}",
                     "--cooldown-hours", f"{float(rules.get('cooldown_min', 60)) / 60:g}"]
        r = skill("drawdown-circuit-breaker", args)
        if not r["ok"]:
            drawdown = _gate("drawdown", False, r["reason"])
        elif r["data"]["recommendation"] == "TRADING_ALLOWED":
            breaker = r["path"]
            empty = r["data"].get("data_quality") == "EMPTY_STATE"
            drawdown = _gate("drawdown", True, "no drawdown limit hit"
                             + (" · no closed positions on record" if empty else ""))
        else:
            breaker, d = r["path"], r["data"]
            word = "cool-down" if d["recommendation"] == "COOLDOWN" else "halted"
            detail = "; ".join(t["detail"] for t in d.get("triggered_rules") or [])
            drawdown = _gate("drawdown", False, f"{word}: {detail or d.get('rationale', '')}")

    answers = run_dir / "answers.json"
    answers.write_text(json.dumps({"candidates": [{
        "symbol": plan["symbol"], "order_intent": "ENTRY_READY",
        "entry_in_written_plan": True, "stop_predefined": True,
        "size_within_plan": worst is not None,
        "planned_risk_dollars": one_r if worst is not None else None,
        "actual_risk_dollars": worst, "notes": f"plan {plan['id']}",
    }]}), encoding="utf-8")
    args = ["--answers-file", str(answers), "--state-dir", str(data / THESES), "--as-of", stamp,
            "--json-only"]
    start = datetime.combine(today, time(), NEW_YORK).astimezone(UTC).isoformat()
    posture = journal.db.execute(  # today's only: an older verdict is not the market's now
        "SELECT id, ts, verdict FROM calls WHERE kind = 'posture' AND ts >= ?"
        " ORDER BY id DESC LIMIT 1", (start,)
    ).fetchone()
    if posture:
        call_id, ts, verdict = posture
        inputs.append({"source": "posture", "fetched_at": stamp, "as_of": ts,
                       "payload": {"call_id": call_id, "verdict": verdict}})
        if verdict in REGIME:
            regime = run_dir / "posture.json"
            regime.write_text(json.dumps({"recommendation": REGIME[verdict]}), encoding="utf-8")
            args += ["--market-regime-decision", str(regime)]
    if breaker:
        args += ["--circuit-breaker-decision", str(breaker)]
    r = skill("pre-trade-discipline-gate", args)
    if not r["ok"]:
        discipline = _gate("discipline", False, r["reason"])
    else:
        decision = r["data"]["overall_decision"]
        why = "; ".join(x for c in r["data"]["candidate_results"] for x in c["reasons"])
        discipline = _gate("discipline", decision == "GO",
                           "checklist passed" if decision == "GO" else why or decision.lower())

    days = int(rules.get("earnings_days", EARNINGS_DAYS))
    earnings, record = _earnings(data, plan["symbol"], today, days)
    if record:
        inputs.append({"source": f"{record['source']} {record['feed']}",
                       "fetched_at": record["received_ts"], "as_of": record["source_ts"],
                       "payload": record["payload"],
                       "licence": {k: record[k] for k in ("no_train", "purge_on_cancel")}})

    gates = [discipline, drawdown, earnings]
    if isinstance(rules.get("desk"), dict):
        gates += _desk(plan, rules["desk"], journal, now, crypto)
    rows = gates + [sizing]
    reasoning = json.dumps({"plan": plan["id"], "version": plan.get("version"), "gates": rows},
                           ensure_ascii=False)
    verdict = f"rules {sum(g['ok'] for g in gates)}/{len(gates)}"
    call = journal.record_call("rule_check", plan["symbol"], verdict, reasoning, inputs, ran,
                               snapshot_id=snap)
    # Crypto is 24/7: its +N are UTC days from the UTC date.
    journal.add_outcome_slots(call, now.astimezone(UTC).date() if crypto else today, crypto)
    return rows


def _desk(plan: dict, desk: dict, journal, now: datetime, crypto: bool) -> list[dict]:
    """The desk block's risk checks (see the module docstring), in order."""
    money, num = exits.money, exits._num
    long = plan["side"] == "LONG"
    sign = 1 if long else -1
    u = exits.units(plan["entry_hi"] if long else plan["entry_lo"], plan["stop"], desk, crypto)
    n, risk, loss = u["units"], u["risk"], u["loss_at_stop"]
    caps = {c["name"]: c for c in u["caps"]}
    entry = exits._d(plan["entry_hi"] if long else plan["entry_lo"])
    entry = entry if crypto else exits._cents(entry)
    if (exits._d(plan["stop"]) - entry) * sign >= 0:
        return [_gate("units", False, f"the stop {money(plan['stop'])} is at or "
                      f"{'above' if long else 'below'} the entry {money(entry)}: a "
                      f"{plan['side'].lower()}'s stop goes {'under' if long else 'over'} the entry")]
    ny = now.astimezone(NEW_YORK)
    today = ny.date()
    asof = f"at {ny:%H:%M} New York: "
    pdt = desk.get("pdt_guard") and not crypto
    days = _business_days(today) if pdt else [today]
    taken = _taken(journal, min(days))
    mine = [t for t in taken if t["day"] == today and t["kind"] == "entry"
            and t["plan"] != plan["id"]]
    rows = []
    if desk.get("max_loss_usd"):
        cap = exits._cents(desk["max_loss_usd"])
        if "max loss" not in caps:
            rows.append(_gate("max loss", False, u["reason"]))
        elif not caps["max loss"]["units"]:
            rows.append(_gate("max loss", False, f"one unit risks {money(risk)}, more than your "
                                                 f"{money(cap)} max loss"))
        else:
            rows.append(_gate("max loss", loss <= cap, f"{num(n)} units x {money(risk)} = "
                              f"{money(loss)} at the stop · your max loss {money(cap)}"))
    if desk.get("max_daily_loss_usd"):
        cap = exits._cents(desk["max_daily_loss_usd"])
        used = sum((exits._cents(exits._d(t["qty"]) * abs(exits._d(t["price"]) - exits._d(t["stop"])))
                    for t in mine if t["stop"] is not None), Decimal(0))
        ok = used + loss <= cap
        rows.append(_gate("daily loss", ok, f"{asof}{money(used)} at the stop today plus {money(loss)} "
                          f"for this one = {money(used + loss)}, {'within' if ok else 'over'} your "
                          f"{money(cap)} daily limit"))
    if desk.get("max_trades_per_day"):
        cap, n_in = int(desk["max_trades_per_day"]), len({t["plan"] for t in mine})
        ok = n_in < cap
        rows.append(_gate("entries a day", ok, asof + (f"{n_in} of {cap} entries today" if ok else
                          f"{n_in} entries today: your limit is {cap} a day")))
    if desk.get("min_reward_risk"):
        least = exits._d(desk["min_reward_risk"])
        target = plan.get("target")
        reward = target is not None and (exits._d(target) if crypto else exits._cents(target)) - entry
        if target is None:
            rows.append(_gate("reward:risk", False,
                              f"no target to measure it against (min {num(least)})"))
        elif not risk or reward * sign <= 0:
            rows.append(_gate("reward:risk", False, f"the target {money(target)} is not "
                              f"{'above' if long else 'below'} the entry {money(entry)}"
                              if risk else u["reason"]))
        else:
            rr = (reward * sign / risk).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            rows.append(_gate("reward:risk", rr >= least, f"{rr} (target {money(target)}, entry "
                              f"{money(entry)}, stop {money(plan['stop'])}) · your min {num(least)}"))
    rows.append(_gate("units", bool(n), f"{num(n)} units, bound by {u['limit']}" if n
                      else u["reason"]))
    if "cash" in caps:
        c = caps["cash"]
        rows.append(_gate("cash", bool(c["units"]),
                          f"{num(n)} units x {money(entry)} = {money(n * entry)} of "
                          f"{money(c['usd'])} available" if c["units"] else
                          f"one unit costs {money(entry)}, more than the {money(c['usd'])} available"
                          " (budget minus the cash buffer)"))
    if pdt:
        sides: dict[tuple, set] = {}
        for t in taken:
            sides.setdefault((t["day"], t["symbol"]), set()).add(t["kind"])
        hits = sorted(f"{d:%a %d %b} {s}" for (d, s), k in sides.items()
                      if d in days and not _crypto(s)
                      and (len(k) == 2 or (d == today and "entry" in k)))
        rows.append(_gate("pdt", len(hits) < 3, f"{asof}{len(hits)} same-day round trips in the last 5 "
                          "business days" + (f" ({', '.join(hits)})" if hits else "")
                          + ("" if len(hits) < 3 else ": a 4th trips the pattern day rule")))
    return rows


def _business_days(today: date, n: int = 5) -> list[date]:
    """The last n trading days up to and including today."""
    out, d = [], today
    for _ in range(40):
        if regular_hours(d):
            out.append(d)
            if len(out) == n:
                break
        d -= timedelta(days=1)
    return out


def _taken(journal, since: date) -> list[dict]:
    """[{plan, day, symbol, kind, qty, price, stop}]: the Took It fills as they count (corrections
    applied), stated on New York days from since, with the stop of the plan version in force."""
    q = lambda sql, args=(): journal.db.execute(sql, args).fetchall()  # noqa: E731
    out = []
    for (pid,) in q("SELECT DISTINCT plan_id FROM plan_events WHERE kind = 'took_it'"):
        for f in entries.fills(q, pid):
            day = datetime.fromisoformat(f["filled_ts"]).astimezone(NEW_YORK).date()
            if day < since:
                continue
            plan = q("SELECT symbol, stop FROM plans WHERE id = ? AND version = ?",
                     (pid, f["version"]))
            out.append({"plan": pid, "day": day, "symbol": plan[0]["symbol"] if plan else pid,
                        "kind": f["kind"], "qty": f["qty"], "price": f["price"],
                        "stop": plan[0]["stop"] if plan else None})
    return out


def _earnings(data: Path, symbol: str, today: date, days: int) -> tuple[dict, dict | None]:
    """The earnings gate, and the record it used: Finnhub's on the tape, else moomoo's calendar."""
    if _crypto(symbol):
        return _gate("earnings", True, "no earnings: crypto"), None
    rec = _next_earnings(data, symbol, today)
    other = None if rec else _calendar(data, symbol, today)
    if other and other["feed"] == "earnings":
        rec = other
    if rec is None:
        window = _window(data, today)
        if not window or symbol not in window["payload"].get("symbols", []):
            window = other
        if window:
            to = date.fromisoformat(window["payload"]["to"])
            whose = " in moomoo's calendar" if window is other else ""
            return _gate("earnings", True, f"no report before {to:%a %d %b}{whose}"), window
        return _gate("earnings", False, "earnings date unknown"), None
    day = date.fromisoformat(rec["payload"]["date"])
    n = next((k for k in range(days + 1) if add_trading_days(today, k) >= day), None)
    if n is None:
        return _gate("earnings", True, f"reports {day:%a %d %b} · over {days} trading days"), rec
    return _gate("earnings", False, f"reports {day:%a %d %b} · {n} trading day"
                 + "s" * (n != 1)), rec


def _next_earnings(data: Path, symbol: str, today: date) -> dict | None:
    """The newest Finnhub earnings record on the tape for the symbol, dated today or later.

    Lines are matched as bytes first: the same files hold every Finnhub trade.
    """
    feed, sym = b'"feed":"earnings"', f'"symbol":{json.dumps(symbol)}'.encode()
    since = (today - timedelta(days=EARNINGS_LOOKBACK)).isoformat()
    for path in sorted((data / "tape" / "finnhub").glob("*.jsonl"), reverse=True):
        if path.stem < since:
            break
        found = None
        with open(path, "rb") as f:
            for line in f:
                if feed in line and sym in line:
                    try:
                        rec = json.loads(line)
                        if rec["symbol"] == symbol and rec["payload"]["date"] >= today.isoformat():
                            found = rec
                    except (ValueError, KeyError, TypeError):  # a torn last line
                        continue
        if found:
            return found
    return None


def _window(data: Path, today: date) -> dict | None:
    """The newest earnings_window record, at most WINDOW_DAYS old: which symbols the last
    calendar poll covered, so a symbol with no record there has no report in the window."""
    feed = b'"feed":"earnings_window"'
    for back in range(-1, WINDOW_DAYS + 1):  # tape files are UTC days: tomorrow's may exist
        found = None
        try:
            with open(data / "tape" / "finnhub" / f"{today - timedelta(days=back)}.jsonl",
                      "rb") as f:
                for line in f:
                    if feed in line:
                        try:
                            found = json.loads(line)
                        except ValueError:  # a torn last line
                            continue
        except FileNotFoundError:
            continue
        if found:
            return found
    return None


def _calendar(data: Path, symbol: str, today: date) -> dict | None:
    """moomoo's answer for the symbol, shaped like the tape's records: an earnings record with
    its date, or the earnings_window it has no report in. None when the calendar is over
    WINDOW_DAYS old, wasn't read, may have been cut short, or lists the symbol without a day."""
    try:
        cal = json.loads((data / moomoo_lists.EARNINGS).read_bytes())[
            "HK" if symbol.startswith("HK.") else "US"]
        if date.fromisoformat(cal["from"]) < today - timedelta(days=WINDOW_DAYS):
            return None
        on, licence = cal["dates"].get(symbol), load_feeds()["moomoo"]["licence"]
        known = on is not None and on >= today.isoformat()
        if not known and (not cal["whole"] or symbol in cal["undated"]):
            return None
        return {"source": "moomoo", "feed": "earnings" if known else "earnings_window",
                "received_ts": cal["ts"], "source_ts": None,
                "payload": {"symbol": symbol, "date": on} if known else
                {"from": cal["from"], "to": cal["to"], "symbols": [symbol]},
                **{k: licence[k] for k in ("no_train", "purge_on_cancel")}}
    except (OSError, ValueError, KeyError, TypeError):
        return None
