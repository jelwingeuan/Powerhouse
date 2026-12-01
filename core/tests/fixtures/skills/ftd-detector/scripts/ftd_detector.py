"""Fixture: ftd-detector's CLI and report."""

import argparse
import json
import os
from datetime import datetime

p = argparse.ArgumentParser()
p.add_argument("--api-key")
p.add_argument("--output-dir", default="reports")
p.add_argument("--nasdaq-symbol", default="^IXIC")
a = p.parse_args()

os.makedirs(a.output_dir, exist_ok=True)
path = os.path.join(a.output_dir, f"ftd_detector_{datetime.now():%Y-%m-%d_%H%M%S}.json")
with open(path, "w") as f:
    json.dump({"market_state": {"combined_state": "NO_SIGNAL"},
               "quality_score": {"total_score": 20}}, f, indent=2)
print(f"  JSON report saved to: {path}")
