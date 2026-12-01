"""Fixture: macro-regime-detector's CLI and report."""

import argparse
import json
import os
from datetime import datetime

p = argparse.ArgumentParser()
p.add_argument("--api-key")
p.add_argument("--output-dir", default="reports")
p.add_argument("--days", type=int, default=600)
a = p.parse_args()

os.makedirs(a.output_dir, exist_ok=True)
path = os.path.join(a.output_dir, f"macro_regime_{datetime.now():%Y-%m-%d_%H%M%S}.json")
regime = {"current_regime": "transitional", "regime_label": "Transitional", "confidence": "medium"}
with open(path, "w") as f:
    json.dump({"regime": regime, "composite": {"data_quality": {"available_count": 6}}}, f,
              indent=2)
print(f"JSON report saved to: {path}")
