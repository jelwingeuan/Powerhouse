"""state/quality.json: a per-day, per-source data-quality report for the Health screen.

{"ts": ISO UTC, "days": {"YYYY-MM-DD": {"<source>": {"gaps": [], "disagreements": [], "late": [],
"quota_misses": [{"symbol", "why"}]}}}}, New York days, the last KEEP_DAYS kept. For now
only quota_misses is filled, from state/moomoo_quota.json's "missed" (each symbol and reason
once a day); the other lists stay empty. build() runs in the core's loop every EVERY_S.
"""

import copy
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from powerhouse.clock import NEW_YORK

KEEP_DAYS = 30
EVERY_S = 300
LISTS = ("gaps", "disagreements", "late", "quota_misses")


def _read(path: Path):
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None


def build(data_dir: Path, now: datetime) -> dict:
    """Folds the quota file's misses into the report, drops old days, and rewrites the file
    (temp + rename), once there is something to report."""
    state = Path(data_dir) / "state"
    old = _read(state / "quality.json")
    days = old.get("days") if isinstance(old, dict) and isinstance(old.get("days"), dict) else {}
    doc = {"days": copy.deepcopy(days)}
    quota = _read(state / "moomoo_quota.json")
    try:
        day = datetime.fromisoformat(quota["ts"]).astimezone(NEW_YORK).date().isoformat()
    except (TypeError, KeyError, ValueError):
        day = None
    if day:
        src = doc["days"].setdefault(day, {}).setdefault("moomoo", {})
        for k in LISTS:
            src.setdefault(k, [])
        for m in quota.get("missed") or []:
            if not isinstance(m, dict):
                continue
            row = {"symbol": str(m.get("symbol")), "why": str(m.get("why"))}
            if row not in src["quota_misses"]:
                src["quota_misses"].append(row)
    first = (now.astimezone(NEW_YORK).date() - timedelta(days=KEEP_DAYS - 1)).isoformat()
    doc["days"] = {d: v for d, v in sorted(doc["days"].items()) if d >= first}
    doc = {"ts": now.astimezone(UTC).isoformat(timespec="seconds"), **doc}
    if old is not None or doc["days"]:
        state.mkdir(parents=True, exist_ok=True)
        tmp = state / "quality.json.tmp"
        tmp.write_bytes(json.dumps(doc, indent=1).encode("utf-8"))
        os.replace(tmp, state / "quality.json")
    return doc
