import json

import pytest

from powerhouse.mode import read_mode, set_mode, trip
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


def test_trips_persist_and_never_reset(tmp_path):
    assert trip(tmp_path, "PAUSE_LLM", "spend cap") is True
    assert trip(tmp_path, "PAUSE_ALERTS", "alert storm") is False  # never steps down
    assert trip(tmp_path, "RUN", "all clear") is False
    assert read_mode(tmp_path) == "PAUSE_LLM"  # read back from disk, as after a restart
    assert trip(tmp_path, "FULL_STOP", "clock drift") is True
    set_mode(tmp_path, "RUN", "re-armed by me")
    assert read_mode(tmp_path) == "RUN"


def test_unreadable_mode_file_is_full_stop(tmp_path):
    (tmp_path / "MODE").write_text("garbage")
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
