"""Append-only JSONL tape: one file per source per UTC day, never updated in place."""

import hashlib
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from filelock import FileLock

log = logging.getLogger(__name__)


class Tape:
    def __init__(self, data_dir: Path, licences: dict[str, dict] | None = None):
        """licences: each feed's licence tags from feeds.yaml, stamped on its records."""
        self.root = Path(data_dir) / "tape"
        self.licences = licences or {}
        self._locks: dict[str, FileLock] = {}
        self.listeners: list = []  # called with each record after it's written (watchers)

    def append(
        self,
        source: str,
        feed: str,
        symbol: str | None,
        source_ts: str | None,
        payload: dict,
        received_ts: str | None = None,
    ) -> dict:
        folder = self.root / source
        if source not in self._locks:
            folder.mkdir(parents=True, exist_ok=True)
            lock = FileLock(folder / ".lock", timeout=0)
            lock.acquire()  # raises filelock.Timeout if another writer holds this source
            self._locks[source] = lock
        received_ts = received_ts or datetime.now(UTC).isoformat()
        body = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        lic = self.licences.get(source, {})
        record = {
            "source": source,
            "feed": feed,
            "no_train": lic.get("no_train", True),
            "purge_on_cancel": lic.get("purge_on_cancel", False),
            "source_ts": source_ts,
            "received_ts": received_ts,
            "symbol": symbol,
            "payload": payload,
            "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        }
        day = datetime.fromisoformat(received_ts).astimezone(UTC).date()
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        # Opened per write so no handle stays open (Windows can't move an open file).
        with open(folder / f"{day.isoformat()}.jsonl", "ab") as f:
            f.write(line.encode("utf-8"))
        for listener in self.listeners:
            try:
                listener(record)
            except Exception:  # a watcher bug must never stop a collector writing
                log.exception("tape listener failed")
        return record

    def close(self) -> None:
        for lock in self._locks.values():
            lock.release()
        self._locks.clear()
