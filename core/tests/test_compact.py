from datetime import date

import duckdb

from powerhouse.compact import compact_closed_days
from powerhouse.tape import Tape


def test_closed_day_round_trips_and_today_is_skipped(tmp_path):
    tape = Tape(tmp_path)
    for i in range(3):
        tape.append("coinbase", "ws", "BTC-USD", None, {"i": i, "x": {"é": [i]}},
                    f"2026-11-27T10:00:0{i}+00:00")
    tape.append("coinbase", "ws", "BTC-USD", None, {"i": 9}, "2026-11-29T00:00:01+00:00")
    tape.close()

    written = compact_closed_days(tmp_path, date(2026, 11, 29))
    out = tmp_path / "parquet/coinbase/2026-11-27.parquet"
    assert written == [out]
    con = duckdb.connect()
    rows = con.execute(f"SELECT payload->>'i' FROM read_parquet('{out.as_posix()}')").fetchall()
    con.close()
    assert [r[0] for r in rows] == ["0", "1", "2"]
    assert not (tmp_path / "parquet/coinbase/2026-11-29.parquet").exists()
    assert (tmp_path / "tape/coinbase/2026-11-27.jsonl").exists()  # JSONL is kept
    assert list(out.parent.glob("*.tmp")) == []

    assert compact_closed_days(tmp_path, date(2026, 11, 29)) == []  # already done
