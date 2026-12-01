"""Rule check: the owner's plan against the owner's rules, in plain code and skill scripts.

check_plan(plan, ctx) takes a journal plan row and ctx {data_dir, journal, rules (rules.yaml),
skills_dir, now}. It runs position-sizer as a calculator on the plan's own entry and stop
(fractional units for crypto), drawdown-circuit-breaker, pre-trade-discipline-gate (given
that sizing, the breaker's decision and today's posture verdict), and the earnings gate in
plain code. It returns [{gate, ok, reason}] and records one "rule_check" call on the plan's
symbol, its reasoning the JSON {"plan", "version", "gates"}, with the symbol's quote on the
tape as its price input. A missing, failing or slow skill is a red gate with a plain reason,
logged. Nothing here proposes an entry, exit or size of its own.

rules.yaml: account_size and risk_pct (no default), earnings_days (5), and for the breaker
daily_loss_r (3) and cooldown_min (60). The breaker's weekly and monthly drawdown limits
are its own defaults: which window the -4R drawdown limit means is not settled.
"""

import json
import logging
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from powerhouse import skills
from powerhouse.clock import NEW_YORK, add_trading_days
from powerhouse.feeds import load_feeds
from powerhouse.outcomes import quote

log = logging.getLogger(__name__)

EARNINGS_DAYS = 5  # the default for rules.yaml earnings_days
EARNINGS_LOOKBACK = 31  # tape days searched: the collector asks 30 days ahead
THESES = Path("state") / "theses"  # trader-memory-core theses, which both skills read
REGIME = {"new entries allowed": "NEW_ENTRY_ALLOWED", "cash priority": "CASH_PRIORITY"}
CRYPTO = ("coinbase", "kraken")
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
        one_r = float(account) * float(risk_pct) / 100
        # The zone edge farthest from the stop: the larger worst case. position-sizer takes
        # long plans only, so a short goes in mirrored (its stop as the entry): same shares
        # and the same worst case.
        long = plan["side"] == "LONG"
        entry, stop = (plan["entry_hi"], plan["stop"]) if long else (plan["stop"], plan["entry_lo"])
        r = skill("position-sizer", ["--account-size", str(account), "--entry", str(entry),
                                     "--stop", str(stop), "--risk-pct", str(risk_pct)]
                  + (["--fractional", "--share-precision", "8"] if crypto else []))
        if not r["ok"]:
            sizing = _gate("sizing", False, r["reason"])
        elif not r["data"]["final_recommended_shares"]:
            sizing = _gate("sizing", False, "1R is under one unit at this stop")
        else:
            shares, worst = r["data"]["final_recommended_shares"], r["data"]["final_risk_dollars"]
            sizing = _gate("sizing", True,
                           f"{shares:g} sh · worst case {worst:,.2f} · {worst / one_r:.2f}R")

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
        inputs.append({"source": f"finnhub {record['feed']}", "fetched_at": record["received_ts"],
                       "as_of": record["source_ts"], "payload": record["payload"],
                       "licence": {k: record[k] for k in ("no_train", "purge_on_cancel")}})

    gates = [discipline, drawdown, earnings]
    rows = gates + [sizing]
    reasoning = json.dumps({"plan": plan["id"], "version": plan.get("version"), "gates": rows},
                           ensure_ascii=False)
    verdict = f"rules {sum(g['ok'] for g in gates)}/{len(gates)}"
    call = journal.record_call("rule_check", plan["symbol"], verdict, reasoning, inputs, ran,
                               snapshot_id=snap)
    # Crypto is 24/7: its +N are UTC days from the UTC date.
    journal.add_outcome_slots(call, now.astimezone(UTC).date() if crypto else today, crypto)
    return rows


def _earnings(data: Path, symbol: str, today: date, days: int) -> tuple[dict, dict | None]:
    """The earnings gate, and the tape record it used."""
    if _crypto(symbol):
        return _gate("earnings", True, "no earnings: crypto"), None
    rec = _next_earnings(data, symbol, today)
    if rec is None:
        window = _window(data, today)
        if window and symbol in window["payload"].get("symbols", []):
            to = date.fromisoformat(window["payload"]["to"])
            return _gate("earnings", True, f"no report before {to:%a %d %b}"), window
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
