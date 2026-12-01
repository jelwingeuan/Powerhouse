"""Fixture: position-sizer's CLI and JSON report, fixed-fractional mode only.

Whole shares, or with --fractional units floored to --share-precision places.
"""

import argparse
import json
import math
import sys
from datetime import datetime
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--account-size", type=float, required=True)
p.add_argument("--entry", type=float)
p.add_argument("--stop", type=float)
p.add_argument("--risk-pct", type=float)
p.add_argument("--fractional", action="store_true")
p.add_argument("--share-precision", type=int, default=4)
p.add_argument("--output-dir", default="reports/")
a = p.parse_args()
if a.stop >= a.entry:
    print("Error: stop_price must be below entry_price for long trades", file=sys.stderr)
    sys.exit(1)

budget = a.account_size * a.risk_pct / 100
per_share = a.entry - a.stop
step = 10 ** (a.share_precision if a.fractional else 0)
shares = math.floor(budget / per_share * step) / step
result = {
    "schema_version": "1.0", "mode": "shares",
    "parameters": {"entry_price": a.entry, "account_size": a.account_size,
                   "stop_price": a.stop, "risk_pct": a.risk_pct},
    "calculations": {"fixed_fractional": {"method": "fixed_fractional", "shares": shares,
                                          "risk_per_share": per_share, "dollar_risk": budget,
                                          "stop_price": a.stop},
                     "atr_based": None, "kelly": None},
    "constraints_applied": [], "final_recommended_shares": shares,
    "final_position_value": shares * a.entry, "final_risk_dollars": round(shares * per_share, 2),
    "final_risk_pct": round(shares * per_share / a.account_size * 100, 2),
    "binding_constraint": None,
}
out = Path(a.output_dir)
out.mkdir(parents=True, exist_ok=True)
path = out / f"position_sizer_{datetime.now():%Y-%m-%d_%H%M%S}.json"
path.write_text(json.dumps(result, indent=2), encoding="utf-8")
print(f"JSON report: {path}")
