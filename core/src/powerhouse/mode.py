"""The MODE file: RUN, FULL_STOP or a "+"-joined set of pauses. Missing means RUN.

Pauses stack and never lift each other: "PAUSE_ALERTS+PAUSE_LLM" holds both.
"""

import logging
from pathlib import Path

from powerhouse.tape import Tape

log = logging.getLogger(__name__)

PAUSES = ("PAUSE_ALERTS", "PAUSE_LLM")  # in the order MODE spells them
FULL_STOP = frozenset({"FULL_STOP"})


def parse(text: str) -> frozenset:
    """{} for RUN, {"FULL_STOP"}, or a set of pauses. ValueError for anything else."""
    text = text.strip().upper()
    if text == "RUN":
        return frozenset()
    if text == "FULL_STOP":
        return FULL_STOP
    words = frozenset(text.split("+"))
    if not words <= set(PAUSES):
        raise ValueError(f"unknown mode {text!r}")
    return words


def spell(modes: frozenset) -> str:
    """The canonical MODE text for a set of modes."""
    if "FULL_STOP" in modes:
        return "FULL_STOP"
    return "+".join(p for p in PAUSES if p in modes) or "RUN"


def read_modes(data_dir: Path) -> frozenset:
    try:
        text = (Path(data_dir) / "MODE").read_text(encoding="utf-8")
    except FileNotFoundError:
        return frozenset()
    try:
        return parse(text)
    except ValueError:
        log.error("unreadable MODE %r, treating it as FULL_STOP", text)
        return FULL_STOP


def read_mode(data_dir: Path) -> str:
    return spell(read_modes(data_dir))


def _write(data_dir: Path, modes: frozenset, reason: str, tape: Tape | None) -> None:
    mode = spell(modes)
    # In place: on Mac the core (_powerhouse) owns MODE but not the root-owned data dir.
    # A read that catches the write half done sees "", which read_modes takes as FULL_STOP.
    (Path(data_dir) / "MODE").write_bytes(mode.encode("ascii"))
    log.warning("mode %s: %s", mode, reason)
    if tape is not None:
        payload = {"event": "mode", "mode": mode, "reason": reason}
        tape.append("system", "system", None, None, payload)


def set_mode(data_dir: Path, mode: str, reason: str, tape: Tape | None = None) -> None:
    """Replace the mode. The user's way to re-arm after a trip."""
    _write(data_dir, parse(mode), reason, tape)


def trip(data_dir: Path, mode: str, reason: str, tape: Tape | None = None) -> bool:
    """Auto-trip: adds a pause or sets FULL_STOP, never removes one. True if MODE changed."""
    now = read_modes(data_dir)
    new = parse(mode)
    target = FULL_STOP if "FULL_STOP" in now | new else now | new
    if target == now:
        return False
    _write(data_dir, target, reason, tape)
    return True
