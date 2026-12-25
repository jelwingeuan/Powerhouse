"""What Today showed, saved once a minute: state/shown/<New York day>.jsonl, zipped once the
day is over (<day>.jsonl.gz). What a minute showed can't be worked out later, so it is kept
as it was, and nothing here is ever deleted.

One line a minute, with or without an app connected: {"v": the core's version, "open": whether
one was, "today": the model it was sent without LEFT_OUT, "posture": the GET /analysis/posture
answer, Today's market chart}. The answer's charts are big and change a few times a day, so a
line holds them only when they differ from the last ones written, on its file's first answer
and on the first after a start: a line without them has the last ones above it in the file. A
line without "posture": it could not be answered that minute. A line that isn't JSON was cut
short by a crash. A day may have a .gz and a .jsonl (a clock set back): the .gz is the earlier
part, and the next night joins them.

state/shown.json is {ts}: the last minute saved, for Health.
"""

import gzip
import json
import logging
import os
import threading
from datetime import date, datetime
from pathlib import Path

from powerhouse import __version__
from powerhouse.clock import NEW_YORK
from powerhouse.collectors import write_json

log = logging.getLogger(__name__)

LEFT_OUT = ("setup", "flyout", "tray", "disclaimer")
SAVED = Path("state") / "shown.json"
LOCK = threading.Lock()  # a line is never added to a day while it is being zipped


def _folder(data_dir: Path) -> Path:
    return Path(data_dir) / "state" / "shown"


class Shown:
    """Adds the lines, called from one thread."""

    def __init__(self, data_dir: Path):
        self.data = Path(data_dir)
        self.last = None  # (file, charts) last written

    def save(self, now: datetime, opened: bool, model: dict, posture: dict | None) -> None:
        path = _folder(self.data) / f"{now.astimezone(NEW_YORK).date()}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        line = {"v": __version__, "open": opened,
                "today": {k: v for k, v in model.items() if k not in LEFT_OUT}}
        with LOCK, open(path, "ab+") as f:
            size = f.seek(0, os.SEEK_END)
            last = self.last if size else None  # a new file: nothing above to look back to
            if posture is not None:
                charts = path, posture.get("charts")
                if charts == last:
                    posture = {k: v for k, v in posture.items() if k != "charts"}
                last, line["posture"] = charts, posture
            if size:
                f.seek(-1, os.SEEK_END)
                if f.read(1) != b"\n":  # half a line, from a crash: it stays on its own
                    f.write(b"\n")
            # ASCII, so no text can fail to be written.
            f.write(json.dumps(line, separators=(",", ":")).encode("ascii") + b"\n")
        self.last = last  # only once it is written
        write_json(self.data / SAVED, {"ts": now.isoformat()})


def zip_days(data_dir: Path, today: date) -> None:
    """Zips every New York day before today. One that fails stays as it is until next night."""
    for raw in sorted(_folder(data_dir).glob("*.jsonl")):
        if raw.stem >= today.isoformat():
            continue
        out = raw.with_name(raw.name + ".gz")
        tmp = out.with_name(out.name + ".tmp")
        try:
            with LOCK:
                # Zipped before: a stop between the two last steps here, or a clock set back.
                old = gzip.decompress(out.read_bytes()).splitlines() if out.exists() else []
                have = set(old)
                lines = old + [x for x in raw.read_bytes().splitlines() if x not in have]
                with open(tmp, "wb") as f:
                    f.write(gzip.compress(b"".join(x + b"\n" for x in lines)))
                    f.flush()
                    os.fsync(f.fileno())  # on the disk before the only other copy goes
                os.replace(tmp, out)
                raw.unlink()
        except Exception:
            log.exception("%s not zipped", raw.name)
            tmp.unlink(missing_ok=True)
