"""Skill scripts from <data>/skills (copied there from the owner's install), run as code.

Each runs as a subprocess with the venv interpreter, an argument list and no shell, a 60 s
timeout, and its CWD and --output-dir at <data>/runs/<snapshot_id>/<skill>. A skill that is
missing, fails or hangs comes back as {"ok": False, "reason": ...}, never as an exception.
Skill code is third-party: it gets no secret phd injected but its own vendor's key, its
HTTP goes through the core's egress proxy (egress_proxy.py), and its stderr is redacted
before it reaches the journal. Run folders are removed after RUNS_DAYS: their reports hold
vendor data (FMP's terms ban a stored archive). A run on stored files (`stored`, posture.py)
goes through skill_prices.py instead: no network, no vendor key.
"""

import json
import os
import secrets
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from powerhouse import redact
from powerhouse.feeds import load_feeds

# skill: (its script, the report it writes into --output-dir)
SCRIPTS = {
    "pre-trade-discipline-gate": (
        "check_pre_trade_discipline.py", "pre_trade_discipline_decision_*.json"
    ),
    "drawdown-circuit-breaker": ("check_circuit_breaker.py", "circuit_breaker_decision_*.json"),
    "position-sizer": ("position_sizer.py", "position_sizer_*.json"),
    "exposure-coach": ("calculate_exposure.py", "exposure_posture_*.json"),
    "market-breadth-analyzer": ("market_breadth_analyzer.py", "market_breadth_[0-9]*.json"),
    "uptrend-analyzer": ("uptrend_analyzer.py", "uptrend_analysis_*.json"),
    "market-top-detector": ("market_top_detector.py", "market_top_*.json"),
    "ftd-detector": ("ftd_detector.py", "ftd_detector_*.json"),
    "macro-regime-detector": ("macro_regime_detector.py", "macro_regime_*.json"),
}
# Skills that fetch a vendor's data: they get that feed's key, their reports its licence tags.
VENDOR = {"market-top-detector": "fmp", "ftd-detector": "fmp", "macro-regime-detector": "fmp"}
TIMEOUT_S = 60
RUNS_DAYS = 30
# The core's egress proxy, set when it starts. Nothing listens on this default, so without
# the proxy a skill has no network at all, never an unguarded one.
PROXY = NO_NETWORK = "http://127.0.0.1:9"


def snapshot_id(now: datetime) -> str:
    """The journal's snapshot id format, made before the skills run so they write under it."""
    return f"{now.astimezone(UTC):%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}"


def _env(name: str, offline: bool = False) -> dict:
    """os.environ without the secrets phd injected, bar the skill's own vendor key, and with
    every proxy variable pointing at the egress proxy (no bypass list). offline: neither."""
    feeds = load_feeds()
    own = feeds[VENDOR[name]]["env"] if name in VENDOR and not offline else None
    hidden = set(redact.secret_names()) | {c["env"] for c in feeds.values() if c["env"]}
    hidden = (hidden | {"PH_SECRET_NAMES"}) - {own}
    proxied = ("http_proxy", "https_proxy", "all_proxy", "no_proxy")
    # PATH, SYSTEMROOT and TEMP stay: Windows needs them. Its pipes default to a code page.
    env = {k: v for k, v in os.environ.items() if k not in hidden and k.lower() not in proxied}
    proxy = {k: NO_NETWORK if offline else PROXY
             for k in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy")}
    # No bytecode: nothing is written beside a skill.
    return env | proxy | {"PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}


def prune_runs(data_dir: Path, today: date) -> int:
    """Removes runs/<snapshot_id> folders over RUNS_DAYS old; returns how many."""
    removed = 0
    for folder in (Path(data_dir) / "runs").glob("*"):
        try:
            made = datetime.strptime(folder.name[:8], "%Y%m%d").date()
        except ValueError:
            continue
        if (today - made).days > RUNS_DAYS and folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
            removed += 1
    return removed


def run(skills_dir: Path, name: str, args: list[str], out_dir: Path,
        stored: tuple | None = None) -> dict:
    """{"ok": True, "data", "path"} for the report the skill wrote, else {"ok": False, "reason"}.
    stored: (bars folder, last day it may see, CSV folder) for a run offline on those files."""
    script, report = SCRIPTS[name]
    path = Path(skills_dir) / name / "scripts" / script
    if not path.is_file():
        return {"ok": False, "reason": "skill not installed"}
    out_dir.mkdir(parents=True, exist_ok=True)
    runner = ["-m", "powerhouse.skill_prices", *map(str, stored)] if stored else []
    try:
        done = subprocess.run(
            [sys.executable, *runner, str(path), *args, "--output-dir", str(out_dir)],
            cwd=out_dir,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=TIMEOUT_S,
            env=_env(name, offline=bool(stored)),
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "reason": f"no answer in {TIMEOUT_S} s"}
    except OSError as e:
        return {"ok": False, "reason": f"did not start: {e.strerror}"}
    if done.returncode:
        last = done.stderr.decode("utf-8", "replace").strip().splitlines()[-1:]
        return {"ok": False, "reason": f"failed (exit {done.returncode})" + "".join(
            f": {redact.Redact().scrub(line.strip())}" for line in last)}
    found = sorted(out_dir.glob(report))
    try:
        return {"ok": True, "data": json.loads(found[-1].read_bytes()), "path": found[-1]}
    except IndexError:
        return {"ok": False, "reason": "wrote no report"}
    except (OSError, ValueError):
        return {"ok": False, "reason": "report unreadable"}
