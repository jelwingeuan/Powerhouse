"""The MODE file: RUN, PAUSE_ALERTS, PAUSE_LLM or FULL_STOP. Missing means RUN."""

import logging
from pathlib import Path

from powerhouse.tape import Tape

log = logging.getLogger(__name__)

MODES = ("RUN", "PAUSE_ALERTS", "PAUSE_LLM", "FULL_STOP")  # least to most safe


def read_mode(data_dir: Path) -> str:
    try:
        mode = (Path(data_dir) / "MODE").read_text(encoding="utf-8").strip().upper()
    except FileNotFoundError:
        return "RUN"
    if mode not in MODES:
        log.error("unreadable MODE %r, treating it as FULL_STOP", mode)
        return "FULL_STOP"
    return mode


def set_mode(data_dir: Path, mode: str, reason: str, tape: Tape | None = None) -> None:
    """Set the mode. The user's way to re-arm after a trip."""
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}")
    # In place: on Mac the core (_powerhouse) owns MODE but not the root-owned data dir.
    # A read that catches the write half done sees "", which read_mode takes as FULL_STOP.
    (Path(data_dir) / "MODE").write_bytes(mode.encode("ascii"))
    log.warning("mode %s: %s", mode, reason)
    if tape is not None:
        payload = {"event": "mode", "mode": mode, "reason": reason}
        tape.append("system", "system", None, None, payload)


def trip(data_dir: Path, mode: str, reason: str, tape: Tape | None = None) -> bool:
    """Auto-trip: only ever moves to a safer mode, never back. True if the mode changed."""
    if mode in MODES and MODES.index(mode) <= MODES.index(read_mode(data_dir)):
        return False
    set_mode(data_dir, mode, reason, tape)
    return True
