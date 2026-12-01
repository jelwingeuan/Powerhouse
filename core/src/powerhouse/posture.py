"""Market posture: the posture skills, exposure-coach, then the owner's posture rule. Plain code.

Each installed posture skill runs; one that fails is a missing input, its reason logged and
journalled (the surface reads "no data"). exposure-coach scores
what came back, unchanged. The rules.yaml `posture:` thresholds then turn its composite and
top-risk scores into "new entries allowed" or "cash priority" (so its REDUCE_ONLY reads
"cash priority"), with the exposure band its ceiling in band_step steps. The defaults are
exposure-coach's own thresholds. prob_pct maps "<verdict> <band>" to a % and ships empty.
With 2+ critical inputs missing the call reads "Posture: not enough data", never
exposure-coach's REDUCE_ONLY fallback, and is not scored. Each run is one "posture" call on
SPY, whose +N closes score it against its quote input, SPY's last regular-session price on
the tape. SPY reaches the tape only from the Finnhub socket, so SPY must be on the
watchlist; without it the quote and outcomes read "no price source".
"""

import logging
from datetime import datetime
from pathlib import Path

import yaml

from powerhouse import skills
from powerhouse.clock import NEW_YORK
from powerhouse.outcomes import quote

log = logging.getLogger(__name__)

# exposure-coach input: (skill, label)
INPUTS = {
    "breadth": ("market-breadth-analyzer", "breadth"),
    "uptrend": ("uptrend-analyzer", "uptrend"),
    "regime": ("macro-regime-detector", "macro regime"),
    "top_risk": ("market-top-detector", "market top"),
    "ftd": ("ftd-detector", "follow-through day"),
}
CRITICAL = {"breadth", "regime", "top_risk"}  # exposure-coach's own critical inputs
NOT_ENOUGH = "Posture: not enough data"
DEFAULTS = {"min_composite": 50, "min_top_risk": 40, "band_step": 20, "prob_pct": {}}


def _rules(data: Path) -> dict:
    try:
        doc = yaml.safe_load((data / "rules.yaml").read_text(encoding="utf-8")) or {}
        return {**DEFAULTS, **(doc.get("posture") or {})}
    except FileNotFoundError:
        return DEFAULTS
    except (OSError, yaml.YAMLError, AttributeError) as e:  # a half-saved edit
        log.warning("rules.yaml unreadable, posture uses the defaults: %s", e)
        return DEFAULTS


def run(data_dir: Path, journal, skills_dir: Path, now: datetime) -> int:
    """Records today's posture call; returns its id."""
    data = Path(data_dir)
    rules = _rules(data)
    snap = skills.snapshot_id(now)
    stamp = now.isoformat()
    inputs, ran, args, missing = [quote(data, "SPY", now)], [], ["--json-only"], set()

    def skill(name: str, skill_args: list[str]) -> dict:
        r = skills.run(skills_dir, name, skill_args, data / "runs" / snap / name)
        if r.get("reason") != "skill not installed":
            ran.append(name)
        if not r["ok"]:
            log.info("%s: %s", name, r["reason"])
        inputs.append({"source": name, "fetched_at": stamp, "as_of": stamp,
                       "payload": r["data"] if r["ok"] else {"failed": r["reason"]}})
        return r

    for key, (name, _) in INPUTS.items():
        r = skill(name, [])
        if r["ok"]:
            args += [f"--{key.replace('_', '-')}", str(r["path"])]
        else:
            missing.add(key)
    coach = skill("exposure-coach", args)
    if coach["ok"]:  # it also drops an input it can't use
        missing |= set(coach["data"].get("inputs_missing") or []) & INPUTS.keys()
    notes = [f"{len(INPUTS) - len(missing)} of {len(INPUTS)} inputs"]
    notes += [f"{label}: no data" for key, (_, label) in INPUTS.items() if key in missing]
    prob = None
    if not coach["ok"]:
        verdict = NOT_ENOUGH
        notes.append(f"exposure coach: {coach['reason']}")
    elif len(missing & CRITICAL) >= 2:
        verdict = NOT_ENOUGH
    else:
        d = coach["data"]
        top = (d.get("component_scores") or {}).get("top_risk_score")
        allowed = d["composite_score"] >= rules["min_composite"] and (
            top is None or top >= rules["min_top_risk"])
        verdict = "new entries allowed" if allowed else "cash priority"
        ceiling = d["exposure_ceiling_pct"]
        band = ceiling // rules["band_step"] * rules["band_step"]
        prob = (rules["prob_pct"] or {}).get(f"{verdict} {band}")
        notes.append(f"by your posture rule · ceiling {ceiling}% · band {band}")
    call = journal.record_call("posture", "SPY", verdict, " · ".join(notes), inputs, ran,
                               prob_pct=prob, snapshot_id=snap)
    if verdict != NOT_ENOUGH:
        journal.add_outcome_slots(call, now.astimezone(NEW_YORK).date())
    return call
