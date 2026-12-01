"""Fixture: pre-trade-discipline-gate's CLI and decision JSON, with a few of its rules."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

RANK = ["GO", "NO_ACTIONABLE_ORDERS", "REVIEW_REQUIRED", "NO_GO"]
CHECKLIST = {
    "entry_in_written_plan": "entry is not confirmed in the written plan",
    "stop_predefined": "stop is not predefined",
    "size_within_plan": "size is not confirmed within plan",
}

p = argparse.ArgumentParser()
p.add_argument("--answers-file", type=Path, required=True)
p.add_argument("--state-dir", type=Path)
p.add_argument("--as-of")
p.add_argument("--revenge-window-hours", type=float, default=24.0)
p.add_argument("--market-regime-decision", type=Path)
p.add_argument("--circuit-breaker-decision", type=Path)
p.add_argument("--output-dir", type=Path, default=Path("reports/pre-trade-discipline"))
p.add_argument("--journal-dir", type=Path, default=Path("state/journal/pre-trade-discipline"))
p.add_argument("--json-only", action="store_true")
a = p.parse_args()


def artifact(path, name, ok, blocked):
    if path is None:
        return [("REVIEW_REQUIRED", f"{name} artifact not provided")]
    rec = json.loads(path.read_text(encoding="utf-8"))["recommendation"]
    if rec == ok:
        return []
    if rec in blocked:
        return [("NO_GO", f"{name} recommendation is {rec}")]
    return [("REVIEW_REQUIRED", f"{name} recommendation is unknown: {rec}")]


results = []
for c in json.loads(a.answers_file.read_text(encoding="utf-8"))["candidates"]:
    hits = [("NO_GO", why) for field, why in CHECKLIST.items() if c.get(field) is not True]
    for field in ("planned_risk_dollars", "actual_risk_dollars"):
        if c.get(field) is None:
            hits.append(("REVIEW_REQUIRED",
                         f"{field} is required and must be a finite non-negative number"))
    planned, actual = c.get("planned_risk_dollars"), c.get("actual_risk_dollars")
    if None not in (planned, actual) and actual > planned:
        hits.append(("NO_GO", f"actual risk {actual} exceeds planned risk {planned}"))
    hits += artifact(a.market_regime_decision, "market_regime", "NEW_ENTRY_ALLOWED",
                     {"REDUCE_ONLY", "CASH_PRIORITY"})
    hits += artifact(a.circuit_breaker_decision, "circuit_breaker", "TRADING_ALLOWED",
                     {"COOLDOWN", "HALTED", "TRADING_HALTED"})
    results.append({
        "symbol": c["symbol"].upper(), "thesis_id": None, "order_intent": c["order_intent"],
        "actionable": True, "decision": max((d for d, _ in hits), key=RANK.index, default="GO"),
        "reasons": [why for _, why in hits], "checklist_answers": {},
        "link_status": "not_requested",
    })

now = datetime.now(UTC)
result = {
    "schema_version": "1.0", "generated_at": now.isoformat(), "as_of": a.as_of,
    "overall_decision": max((r["decision"] for r in results), key=RANK.index,
                            default="NO_ACTIONABLE_ORDERS"),
    "candidate_results": results, "warnings": [], "rationale": "",
}
a.output_dir.mkdir(parents=True, exist_ok=True)
path = a.output_dir / f"pre_trade_discipline_decision_{now:%Y-%m-%d_%H%M%S}.json"
path.write_text(json.dumps(result, indent=2), encoding="utf-8")
print(f"JSON report: {path}")
print(f"\nDecision: {result['overall_decision']}")
