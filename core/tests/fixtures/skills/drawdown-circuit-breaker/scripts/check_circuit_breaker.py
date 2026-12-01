"""Fixture: drawdown-circuit-breaker's CLI and decision JSON for an empty thesis state."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--state-dir", type=Path, default=Path("state/theses"))
p.add_argument("--account-size", type=float, required=True)
p.add_argument("--as-of")
p.add_argument("--max-daily-loss-pct", type=float, default=2.0)
p.add_argument("--cooldown-hours", type=float, default=24.0)
p.add_argument("--output-dir", type=Path, default=Path("reports"))
p.add_argument("--json-only", action="store_true")
a = p.parse_args()

now = datetime.now(UTC)
result = {
    "schema_version": "1.0", "generated_at": now.isoformat(), "as_of_date": a.as_of,
    "recommendation": "TRADING_ALLOWED", "triggered_rules": [],
    "metrics": {"realized_pnl_today": 0.0, "consecutive_losses": 0, "theses_scanned": 0},
    "account_size": a.account_size, "data_quality": "EMPTY_STATE", "warnings": [],
    "config": {"max_daily_loss_pct": a.max_daily_loss_pct, "cooldown_hours": a.cooldown_hours},
    "rationale": "No circuit breaker rule is active.",
}
a.output_dir.mkdir(parents=True, exist_ok=True)
path = a.output_dir / f"circuit_breaker_decision_{now:%Y-%m-%d_%H%M%S}.json"
path.write_text(json.dumps(result, indent=2), encoding="utf-8")
print(f"JSON report: {path}")
print(f"\nRecommendation: {result['recommendation']}")
