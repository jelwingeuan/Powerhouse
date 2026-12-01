"""Fixture: market-breadth-analyzer's CLI, its report and the history file beside it."""

import argparse
import json
import os
from datetime import datetime

p = argparse.ArgumentParser()
p.add_argument("--detail-url")
p.add_argument("--summary-url")
p.add_argument("--output-dir", default="reports")
p.add_argument("--run-id")
a = p.parse_args()

os.makedirs(a.output_dir, exist_ok=True)
composite = {"composite_score": 55, "zone": "Neutral", "exposure_guidance": "Normal exposure"}
with open(os.path.join(a.output_dir, "market_breadth_history.json"), "w") as f:
    json.dump([{"composite_score": 55}], f)
path = os.path.join(a.output_dir, f"market_breadth_{datetime.now():%Y-%m-%d_%H%M%S}.json")
with open(path, "w") as f:
    json.dump({"metadata": {"data_source": "fixture"}, "composite": composite}, f, indent=2)
print(f"  JSON Report: {path}")
