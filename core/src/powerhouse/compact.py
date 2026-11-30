"""Nightly compaction: each closed UTC day of tape JSONL becomes one Parquet file."""

import logging
import os
from datetime import date
from pathlib import Path

import duckdb

log = logging.getLogger(__name__)

COLUMNS = (
    "{source: 'VARCHAR', feed: 'VARCHAR', no_train: 'BOOLEAN', purge_on_cancel: 'BOOLEAN',"
    " source_ts: 'VARCHAR', received_ts: 'VARCHAR', symbol: 'VARCHAR', payload: 'JSON',"
    " sha256: 'VARCHAR'}"
)


def _sql_path(path: Path) -> str:
    return "'" + path.as_posix().replace("'", "''") + "'"


def compact_closed_days(data_dir: Path, today: date) -> list[Path]:
    """Write parquet/<source>/<day>.parquet for every day before today not yet done.

    The JSONL is never deleted. Returns the Parquet files written by this call.
    """
    data_dir = Path(data_dir)
    written = []
    con = duckdb.connect()  # in memory
    try:
        for jsonl in sorted((data_dir / "tape").glob("*/*.jsonl")):
            try:
                day = date.fromisoformat(jsonl.stem)
            except ValueError:
                continue
            out = data_dir / "parquet" / jsonl.parent.name / f"{jsonl.stem}.parquet"
            if day >= today or out.exists():
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_name(out.name + ".tmp")
            try:
                con.execute(
                    f"COPY (SELECT * FROM read_json({_sql_path(jsonl)},"
                    f" format = 'newline_delimited', columns = {COLUMNS}))"
                    f" TO {_sql_path(tmp)} (FORMAT parquet)"
                )
            except duckdb.Error:
                log.exception("compaction failed for %s", jsonl)
                tmp.unlink(missing_ok=True)
                continue
            os.replace(tmp, out)
            written.append(out)
    finally:
        con.close()
    return written
