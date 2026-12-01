"""Fixture: market-top-detector's CLI and report (composite: high means more top risk)."""

import argparse
import json
import os
from datetime import datetime

p = argparse.ArgumentParser()
p.add_argument("--api-key")
p.add_argument("--output-dir", default="reports/")
p.add_argument("--as-of")
a = p.parse_args()

os.makedirs(a.output_dir, exist_ok=True)
path = os.path.join(a.output_dir, f"market_top_{datetime.now():%Y-%m-%d_%H%M%S}.json")
with open(path, "w") as f:
    json.dump({"metadata": {"data_source": "fixture"},
               "composite": {"composite_score": 45, "zone": "Yellow"}}, f, indent=2)
print(f"JSON report saved to: {path}")
