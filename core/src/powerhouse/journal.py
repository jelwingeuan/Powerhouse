"""The journal: every call with its point-in-time inputs and +1/+5/+20 outcomes (SQLite, WAL).

state/journal.db has one writer (the core) and readers in other processes. Calls and
their inputs are immutable: triggers refuse an UPDATE, a DELETE or a REPLACE, so no verdict,
stated % or input can be re-based on what happened later. Each input carries its licence
tags {vendor, adapter, no_train, purge_on_cancel}, from feeds.yaml by source. Plans are the
owner's, written in <data>/plans.yaml (the file the watchers read):
  - {id: P-0142, symbol: NVDA, entry: [140.5, 141.2], stop: 137.8}
plus optional side (else from where the stop sits), target, invalidation, expiry_day,
thesis, setup (the owner's name for it, e.g. breakout), skill (the screen it came from), and
the desk's trigger block and flat_by (triggers.py; the trigger stored as canonical JSON). A changed plan is a new version row, and so is one removed from the file (stage
"invalidated"); history is never updated.

What the owner did after acting in their own broker is journalled the same way (entries.py):
plan_events (copy stamps, took it, skip), fills (what they state they got; a correction is
a new row pointing at the first), excursions (MAE/MFE, computed once when a position
closes) and eod_answers (the end-of-day sheet), and alert_ratings (Useful or Noise on a P1
or P2 alert; a change of mind is a new row, the newest counting). All five are immutable,
like calls and inputs.

Practice (practice.py) has its own three tables, practice_sessions, practice_fills and
practice_seen (how far each day's replay has been watched): rows about replays of past
sessions, immutable too, and read by nothing that reads fills.
"""

import hashlib
import json
import logging
import secrets
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import yaml

from powerhouse import triggers
from powerhouse.clock import NEW_YORK, add_trading_days
from powerhouse.entries import crypto
from powerhouse.feeds import load_feeds
from powerhouse.skills import VENDOR

log = logging.getLogger(__name__)

HORIZONS = (1, 5, 20)  # trading days after the call
EXPIRY_DAYS = 10  # a plan without expiry_day expires this many trading days after it's written
MIN_REASON = 20  # characters in a typed override reason
OWNER_FIELDS = ("symbol", "side", "entry_lo", "entry_hi", "stop", "target", "invalidation",
                "expiry_day", "thesis", "setup", "skill", "trigger", "flat_by")

SCHEMA = """
CREATE TABLE IF NOT EXISTS calls(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, kind TEXT NOT NULL,
  subject TEXT, verdict TEXT, reasoning TEXT, prob_pct REAL, snapshot_id TEXT NOT NULL,
  skills_json TEXT, feed_flags_json TEXT);
CREATE TABLE IF NOT EXISTS inputs(id INTEGER PRIMARY KEY, snapshot_id TEXT NOT NULL,
  source TEXT NOT NULL, fetched_at TEXT, as_of TEXT, payload_json TEXT, sha256 TEXT NOT NULL,
  licence_json TEXT);
CREATE INDEX IF NOT EXISTS inputs_snapshot ON inputs(snapshot_id);
CREATE TABLE IF NOT EXISTS plans(id TEXT NOT NULL, written_ts TEXT NOT NULL, symbol TEXT NOT NULL,
  side TEXT NOT NULL CHECK(side IN ('LONG', 'SHORT')), entry_lo REAL NOT NULL,
  entry_hi REAL NOT NULL, stop REAL NOT NULL, target REAL, invalidation TEXT, expiry_day TEXT,
  thesis TEXT, stage TEXT NOT NULL DEFAULT 'watching'
  CHECK(stage IN ('watching', 'near', 'triggered', 'invalidated', 'expired')),
  version INTEGER NOT NULL, setup TEXT, skill TEXT, trigger TEXT, flat_by TEXT,
  PRIMARY KEY(id, version));
CREATE TABLE IF NOT EXISTS outcomes(call_id INTEGER NOT NULL,
  horizon INTEGER NOT NULL CHECK(horizon IN (1, 5, 20)), due_day TEXT NOT NULL, filled_ts TEXT,
  value REAL, note TEXT, PRIMARY KEY(call_id, horizon));
CREATE TABLE IF NOT EXISTS overrides(id INTEGER PRIMARY KEY, ts TEXT NOT NULL,
  plan_id TEXT NOT NULL, gate TEXT NOT NULL, reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS positions(id INTEGER PRIMARY KEY, symbol TEXT NOT NULL,
  qty REAL NOT NULL, avg REAL, source TEXT NOT NULL CHECK(source IN ('typed', 'csv')),
  ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plan_events(id INTEGER PRIMARY KEY, ts TEXT NOT NULL,
  plan_id TEXT NOT NULL, version INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('copy', 'took_it', 'skip')), reason TEXT, fill_id INTEGER,
  source TEXT NOT NULL CHECK(source IN ('app', 'telegram')));
CREATE TABLE IF NOT EXISTS fills(id INTEGER PRIMARY KEY, ts TEXT NOT NULL,
  filled_ts TEXT NOT NULL, plan_id TEXT NOT NULL, version INTEGER NOT NULL,
  side TEXT NOT NULL CHECK(side IN ('LONG', 'SHORT')),
  kind TEXT NOT NULL CHECK(kind IN ('entry', 'exit')), qty REAL NOT NULL CHECK(qty > 0),
  price REAL NOT NULL CHECK(price > 0), fees REAL CHECK(fees IS NULL OR fees >= 0),
  source TEXT NOT NULL CHECK(source IN ('app', 'telegram')),
  correction_of INTEGER REFERENCES fills(id));
CREATE TABLE IF NOT EXISTS excursions(id INTEGER PRIMARY KEY, ts TEXT NOT NULL,
  plan_id TEXT NOT NULL, fill_ids TEXT NOT NULL, mae REAL, mfe REAL, mae_r REAL, mfe_r REAL,
  n INTEGER NOT NULL, source TEXT NOT NULL, note TEXT);
CREATE TABLE IF NOT EXISTS eod_answers(id INTEGER PRIMARY KEY, ts TEXT NOT NULL,
  day TEXT NOT NULL, question TEXT NOT NULL CHECK(question IN ('entered', 'what', 'why', 'feel')),
  plan_id TEXT, answer TEXT NOT NULL, source TEXT NOT NULL CHECK(source IN ('app', 'telegram')));
CREATE TABLE IF NOT EXISTS alert_ratings(id INTEGER PRIMARY KEY, ts TEXT NOT NULL,
  outbox_id INTEGER NOT NULL, rating TEXT NOT NULL CHECK(rating IN ('useful', 'noise')),
  source TEXT NOT NULL CHECK(source IN ('app', 'telegram')));
CREATE TABLE IF NOT EXISTS practice_sessions(id INTEGER PRIMARY KEY, ts TEXT NOT NULL,
  symbol TEXT NOT NULL, day TEXT NOT NULL, interval TEXT NOT NULL CHECK(interval IN ('1m', '5m')),
  setup TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS practice_fills(id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL
  REFERENCES practice_sessions(id), ts TEXT NOT NULL, at TEXT NOT NULL,
  side TEXT NOT NULL CHECK(side IN ('LONG', 'SHORT')),
  kind TEXT NOT NULL CHECK(kind IN ('entry', 'exit')), qty REAL NOT NULL CHECK(qty > 0),
  price REAL NOT NULL CHECK(price > 0), stop REAL, target REAL,
  correction_of INTEGER REFERENCES practice_fills(id));
CREATE TABLE IF NOT EXISTS practice_seen(id INTEGER PRIMARY KEY, ts TEXT NOT NULL,
  symbol TEXT NOT NULL, day TEXT NOT NULL, until TEXT NOT NULL);
"""
# REPLACE deletes without firing DELETE triggers (recursive_triggers is off), hence no_replace.
IMMUTABLE = "".join(f"""
CREATE TRIGGER IF NOT EXISTS {t}_no_update BEFORE UPDATE ON {t}
  BEGIN SELECT RAISE(ABORT, 'journal {t} are immutable'); END;
CREATE TRIGGER IF NOT EXISTS {t}_no_delete BEFORE DELETE ON {t}
  BEGIN SELECT RAISE(ABORT, 'journal {t} are immutable'); END;
CREATE TRIGGER IF NOT EXISTS {t}_no_replace BEFORE INSERT ON {t}
  WHEN EXISTS (SELECT 1 FROM {t} WHERE id = NEW.id)
  BEGIN SELECT RAISE(ABORT, 'journal {t} are immutable'); END;
""" for t in ("calls", "inputs", "plan_events", "fills", "excursions", "eod_answers",
           "alert_ratings", "practice_sessions", "practice_fills", "practice_seen"))


def _canon(payload) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _licence(source: str, feeds: dict) -> dict:
    """An input's tags: its feed's ("finnhub earnings", "coinbase quote", an FMP skill), else
    the spec's defaults, no_train included."""
    vendor = VENDOR.get(source) or source.split()[0]
    lic = (feeds.get(vendor) or {}).get("licence")
    if not lic:
        return {"vendor": None, "adapter": source, "no_train": True, "purge_on_cancel": False}
    return {"vendor": vendor, "adapter": source, "no_train": lic["no_train"],
            "purge_on_cancel": lic["purge_on_cancel"]}


def skill_hash(folder: Path) -> str | None:
    """sha256 over a skill folder's files (path and bytes); None if it isn't installed."""
    if not folder.is_dir():
        return None
    h = hashlib.sha256()
    for f in sorted(p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        h.update(f.relative_to(folder).as_posix().encode("utf-8") + b"\0")
        h.update(f.read_bytes())
    return h.hexdigest()


def _plan_row(p: dict) -> dict:
    """The owner's fields of one plans.yaml entry; KeyError/TypeError/ValueError if unusable."""
    pid = str(p["id"]).strip()
    entry = p["entry"] if isinstance(p["entry"], list) else [p["entry"]]
    lo, hi = min(map(float, entry)), max(map(float, entry))
    stop = float(p["stop"])
    side = str(p.get("side") or ("LONG" if stop < lo else "SHORT")).strip().upper()
    if not pid or side not in ("LONG", "SHORT"):
        raise ValueError("a plan needs an id and a LONG or SHORT side")
    text = {k: str(p[k]).strip() if p.get(k) is not None else None
            for k in ("invalidation", "thesis", "setup", "skill")}
    symbol = str(p["symbol"]).strip().upper()
    desk = p.get("trigger") is not None or p.get("flat_by") is not None
    coin = desk and crypto(symbol)
    return {
        "id": pid, "symbol": symbol, "side": side,
        "trigger": triggers.parse(p.get("trigger"), coin),
        "flat_by": triggers.parse_flat_by(p.get("flat_by"), coin),
        "entry_lo": lo, "entry_hi": hi, "stop": stop,
        "target": float(p["target"]) if p.get("target") is not None else None,
        "expiry_day": date.fromisoformat(str(p["expiry_day"])).isoformat()
        if p.get("expiry_day") else None,
        **text,
    }


class Journal:
    def __init__(self, data_dir: Path, now=None):
        self.data = Path(data_dir)
        self.now = now or (lambda: datetime.now(UTC))
        state = self.data / "state"
        state.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(state / "journal.db", timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        if "licence_json" not in {r[1] for r in self.db.execute("PRAGMA table_info(inputs)")}:
            self.db.execute("ALTER TABLE inputs ADD COLUMN licence_json TEXT")  # pre-tag journal
        have = {r[1] for r in self.db.execute("PRAGMA table_info(plans)")}
        for col in ("setup", "skill", "trigger", "flat_by"):  # a journal from before plans had them
            if col not in have:
                self.db.execute(f"ALTER TABLE plans ADD COLUMN {col} TEXT")
        self.db.executescript(IMMUTABLE)

    def close(self) -> None:
        self.db.close()

    def record_call(self, kind: str, subject: str | None, verdict: str, reasoning: str,
                    inputs: list[dict], skills: list[str], prob_pct: float | None = None,
                    feed_flags: dict | None = None, snapshot_id: str | None = None) -> int:
        """One call and its inputs ({source, fetched_at, as_of, payload}) in one transaction.

        An input's optional "licence" overrides its tags from feeds.yaml (a tape record's own).
        skills are names under <data>/skills; each is stored with its content hash. Without
        feed_flags, the watchdog's current state/feeds.json flags are stored.
        """
        now = self.now()
        snap = snapshot_id or f"{now.astimezone(UTC):%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}"
        flags = self._feed_flags() if feed_flags is None else feed_flags
        hashes = {name: skill_hash(self.data / "skills" / name) for name in skills}
        feeds = load_feeds()
        with self.db:
            for i in inputs:
                body = _canon(i.get("payload"))
                lic = {**_licence(i["source"], feeds), **(i.get("licence") or {})}
                self.db.execute(
                    "INSERT INTO inputs(snapshot_id, source, fetched_at, as_of, payload_json,"
                    " sha256, licence_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (snap, i["source"], i.get("fetched_at"), i.get("as_of"), body,
                     hashlib.sha256(body.encode("utf-8")).hexdigest(), _canon(lic)),
                )
            cur = self.db.execute(
                "INSERT INTO calls(ts, kind, subject, verdict, reasoning, prob_pct, snapshot_id,"
                " skills_json, feed_flags_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (now.astimezone(UTC).isoformat(), kind, subject, verdict, reasoning, prob_pct,
                 snap, _canon(hashes), _canon(flags)),
            )
        return cur.lastrowid

    def _feed_flags(self) -> dict:
        try:
            feeds = json.loads((self.data / "state" / "feeds.json").read_bytes())["feeds"]
            return {n: "blind" if f["blind"] else "idle" if f["idle"] else "ok"
                    for n, f in feeds.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {}  # no watchdog status yet

    def add_outcome_slots(self, call_id: int, day: date, crypto: bool = False) -> None:
        """Pending +1/+5/+20 slots for a call made on `day`: NYSE trading days, or for crypto
        (24/7) UTC days, `day` then being the UTC date."""
        with self.db:
            self.db.executemany(
                "INSERT OR IGNORE INTO outcomes(call_id, horizon, due_day) VALUES (?, ?, ?)",
                [(call_id, n, (day + timedelta(days=n) if crypto else add_trading_days(day, n))
                  .isoformat()) for n in HORIZONS],
            )

    def record_override(self, plan_id: str, gate: str, reason: str) -> int:
        reason = (reason or "").strip()
        if len(reason) < MIN_REASON:
            raise ValueError(f"an override reason needs at least {MIN_REASON} characters")
        with self.db:
            cur = self.db.execute(
                "INSERT INTO overrides(ts, plan_id, gate, reason) VALUES (?, ?, ?, ?)",
                (self.now().astimezone(UTC).isoformat(), plan_id, gate, reason),
            )
        return cur.lastrowid

    def plan(self, plan_id: str) -> dict | None:
        """The latest version of a plan."""
        row = self.db.execute(
            "SELECT * FROM plans WHERE id = ? ORDER BY version DESC LIMIT 1", (plan_id,)
        ).fetchone()
        return dict(row) if row else None

    def sync_plans(self, path: Path | None = None) -> list[str]:
        """Journal plans.yaml: ids of the plans that got a new version row (new or changed).

        A plan gone from the file gets an "invalidated" version row and is not listed.
        """
        path = Path(path or self.data / "plans.yaml")
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, yaml.YAMLError) as e:  # a half-saved edit: journal nothing until fixed
            log.warning("plans.yaml unreadable: %s", e)
            return []
        if doc is not None and not isinstance(doc, list):
            log.warning("plans.yaml is not a list of plans")
            return []
        now = self.now()
        changed: list[str] = []
        seen: set[str] = set()
        with self.db:
            for p in doc or []:
                try:
                    row = _plan_row(p)
                except (KeyError, TypeError, ValueError, AttributeError) as e:
                    log.warning("plans.yaml: skipped %r: %s", p, e)
                    if isinstance(p, dict) and p.get("id") is not None:
                        seen.add(str(p["id"]).strip())  # mid-edit: kept, not invalidated
                    continue
                if row["id"] in seen:
                    log.warning("plans.yaml: %s appears twice, the first one counts", row["id"])
                    continue
                seen.add(row["id"])
                last = self.plan(row["id"])
                # Without expiry_day the stored default isn't the owner's, so it isn't compared.
                if last and last["stage"] != "invalidated" and all(
                        last[k] == row[k] for k in OWNER_FIELDS
                        if k != "expiry_day" or row[k] is not None):
                    continue
                if row["expiry_day"] is None:
                    today = now.astimezone(NEW_YORK).date()
                    row["expiry_day"] = add_trading_days(today, EXPIRY_DAYS).isoformat()
                self.db.execute(
                    "INSERT INTO plans(id, written_ts, symbol, side, entry_lo, entry_hi, stop,"
                    " target, invalidation, expiry_day, thesis, setup, skill, trigger, flat_by,"
                    " version) VALUES (:id, :ts, :symbol, :side, :entry_lo, :entry_hi, :stop,"
                    " :target, :invalidation, :expiry_day, :thesis, :setup, :skill, :trigger,"
                    " :flat_by, :version)",
                    {**row, "ts": now.astimezone(UTC).isoformat(),
                     "version": last["version"] + 1 if last else 1},
                )
                changed.append(row["id"])
            gone = self.db.execute(
                "SELECT id, version FROM plans p WHERE stage != 'invalidated'"
                " AND version = (SELECT max(version) FROM plans WHERE id = p.id)"
            ).fetchall()
            for pid, version in gone:
                if pid not in seen:
                    self.db.execute(
                        "INSERT INTO plans SELECT id, ?, symbol, side, entry_lo, entry_hi, stop,"
                        " target, invalidation, expiry_day, thesis, 'invalidated', version + 1,"
                        " setup, skill, trigger, flat_by FROM plans WHERE id = ? AND version = ?",
                        (now.astimezone(UTC).isoformat(), pid, version),
                    )
        return changed
