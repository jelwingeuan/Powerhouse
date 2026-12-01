"""Fixture: uptrend-analyzer's CLI and report."""

import argparse
import json
import os
from datetime import datetime

p = argparse.ArgumentParser()
p.add_argument("--output-dir", default="reports/")
p.add_argument("--run-id")
a = p.parse_args()

os.makedirs(a.output_dir, exist_ok=True)
path = os.path.join(a.output_dir, f"uptrend_analysis_{datetime.now():%Y-%m-%d_%H%M%S}.json")
with open(path, "w") as f:
    json.dump({"metadata": {"data_source": "fixture"},
               "composite": {"composite_score": 50, "zone": "Neutral"}}, f, indent=2)
print(f"JSON report saved to: {path}")
