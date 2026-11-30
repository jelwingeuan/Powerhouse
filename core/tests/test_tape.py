import hashlib
import json

import filelock
import pytest

from powerhouse.tape import Tape

TS = "2026-11-27T23:59:59.500000+00:00"


def test_append_writes_documented_keys_and_sha256(tmp_path):
    tape = Tape(tmp_path)
    payload = {"price": "97000.1", "side": "é", "a": [1, 2]}
    rec = tape.append("coinbase", "ws", "BTC-USD", "2026-11-27T23:59:59Z", payload, TS)
    tape.close()

    line = (tmp_path / "tape/coinbase/2026-11-27.jsonl").read_bytes()
    assert line.endswith(b"\n") and line.count(b"\n") == 1
    stored = json.loads(line)
    assert stored == rec
    assert list(stored) == [
        "source", "feed", "no_train", "purge_on_cancel", "source_ts", "received_ts", "symbol",
        "payload", "sha256",
    ]
    assert (stored["no_train"], stored["purge_on_cancel"]) == (True, False)  # no licence given
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert stored["sha256"] == hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def test_append_never_rewrites_a_line(tmp_path):
    tape = Tape(tmp_path)
    tape.append("kraken", "ws", "BTC/USD", None, {"n": 1}, TS)
    path = tmp_path / "tape/kraken/2026-11-27.jsonl"
    first = path.read_bytes()
    tape.append("kraken", "ws", "BTC/USD", None, {"n": 2}, TS)
    tape.close()
    both = path.read_bytes()
    assert both.startswith(first) and both.count(b"\n") == 2


def test_one_writer_per_source(tmp_path):
    a, b = Tape(tmp_path), Tape(tmp_path)
    a.append("edgar", "atom", None, None, {"n": 1}, TS)
    with pytest.raises(filelock.Timeout):
        b.append("edgar", "atom", None, None, {"n": 2}, TS)
    b.append("halts", "rss", None, None, {"n": 1}, TS)  # other sources are free
    a.close()
    b.append("edgar", "atom", None, None, {"n": 2}, TS)
    b.close()
