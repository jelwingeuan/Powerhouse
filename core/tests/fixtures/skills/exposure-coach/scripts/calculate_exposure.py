"""Fixture: exposure-coach's CLI and posture JSON. Fixed scores: composite 45, REDUCE_ONLY."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

SCORES = {"regime": 50, "top_risk": 55, "breadth": 55, "uptrend": 50, "institutional": None,
          "sector": None, "theme": None, "ftd": 20}

p = argparse.ArgumentParser()
for name in SCORES:
    p.add_argument(f"--{name.replace('_', '-')}", type=Path)
p.add_argument("--output-dir", type=Path, default=Path("reports"))
p.add_argument("--json-only", action="store_true")
p.add_argument("--as-of")
a = p.parse_args()

given = [k for k in SCORES if getattr(a, k) is not None and SCORES[k] is not None]
for k in given:
    json.loads(getattr(a, k).read_text(encoding="utf-8"))  # an input must be a readable report
now = datetime.now(UTC)
result = {
    "schema_version": "1.0", "generated_at": now.isoformat(), "exposure_ceiling_pct": 43,
    "bias": "NEUTRAL", "participation": "MODERATE", "recommendation": "REDUCE_ONLY",
    "confidence": "MEDIUM", "composite_score": 45.0,
    "component_scores": {f"{k}_score": SCORES[k] for k in given},
    "inputs_provided": given, "inputs_missing": [k for k in SCORES if k not in given],
    "rationale": "Fixture posture.",
}
a.output_dir.mkdir(parents=True, exist_ok=True)
path = a.output_dir / f"exposure_posture_{now:%Y-%m-%d_%H%M%S}.json"
path.write_text(json.dumps(result, indent=2), encoding="utf-8")
print(f"JSON report: {path}")
print(f"\nRecommendation: {result['recommendation']}")
