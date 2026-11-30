import json

import pytest

from powerhouse.mode import read_mode, read_modes, set_mode, trip
from powerhouse.tape import Tape


def test_missing_mode_file_is_run(tmp_path):
    assert read_mode(tmp_path) == "RUN"


def test_set_mode_writes_file_and_tape_event(tmp_path):
    tape = Tape(tmp_path)
    set_mode(tmp_path, "PAUSE_ALERTS", "holiday", tape)
    tape.close()
    assert (tmp_path / "MODE").read_text() == "PAUSE_ALERTS"
    [line] = next((tmp_path / "tape/system").glob("*.jsonl")).read_bytes().splitlines()
    event = json.loads(line)
    assert event["source"] == "system"
    assert event["payload"] == {"event": "mode", "mode": "PAUSE_ALERTS", "reason": "holiday"}
    with pytest.raises(ValueError):
        set_mode(tmp_path, "OFF", "typo")


def test_pauses_stack_and_never_lift_each_other(tmp_path):
    assert trip(tmp_path, "PAUSE_ALERTS", "clock drift") is True
    assert trip(tmp_path, "PAUSE_LLM", "spend cap") is True
    assert trip(tmp_path, "PAUSE_ALERTS", "alert storm") is False  # already held
    assert trip(tmp_path, "RUN", "all clear") is False  # a trip never lifts a pause
    # Read back from disk, as after a restart.
    assert read_modes(tmp_path) == {"PAUSE_ALERTS", "PAUSE_LLM"}
    assert (tmp_path / "MODE").read_text() == "PAUSE_ALERTS+PAUSE_LLM"
    assert trip(tmp_path, "FULL_STOP", "canary") is True
    assert trip(tmp_path, "PAUSE_LLM", "spend cap") is False  # FULL_STOP already covers it
    assert read_modes(tmp_path) == {"FULL_STOP"}


def test_set_mode_re_arms(tmp_path):
    set_mode(tmp_path, "pause_llm+pause_alerts", "going away")
    assert read_mode(tmp_path) == "PAUSE_ALERTS+PAUSE_LLM"
    set_mode(tmp_path, "PAUSE_LLM", "re-armed alerts")  # replaces: alerts lift, AI stays paused
    assert read_modes(tmp_path) == {"PAUSE_LLM"}
    set_mode(tmp_path, "RUN", "re-armed by me")
    assert read_modes(tmp_path) == frozenset()
    for junk in ("PAUSE_ALERTS+", "RUN+PAUSE_LLM", "FULL_STOP+PAUSE_LLM", "SLEEP"):
        with pytest.raises(ValueError):
            set_mode(tmp_path, junk, "typo")


def test_unreadable_mode_file_is_full_stop(tmp_path):
    for garbage in ("garbage", "", "PAUSE_ALERTS+OFF"):
        (tmp_path / "MODE").write_text(garbage)
        assert read_modes(tmp_path) == {"FULL_STOP"}
        assert read_mode(tmp_path) == "FULL_STOP"


def test_trip_works_when_only_the_mode_file_is_writable(tmp_path):
    # On Mac the core owns MODE but not the data dir, which stays root's.
    (tmp_path / "MODE").write_text("RUN")
    tmp_path.chmod(0o555)
    try:
        assert trip(tmp_path, "PAUSE_ALERTS", "clock drift") is True
        assert read_mode(tmp_path) == "PAUSE_ALERTS"
    finally:
        tmp_path.chmod(0o755)
