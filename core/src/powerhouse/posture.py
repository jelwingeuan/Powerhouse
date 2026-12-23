"""Market posture: the posture skills, exposure-coach, then the owner's posture rule. Plain code.

Each installed posture skill runs; one that fails is a missing input, its reason logged and
journalled (the surface reads "no data"). exposure-coach scores
what came back, unchanged. The rules.yaml `posture:` thresholds then turn its composite and
top-risk scores into "new entries allowed" or "cash priority" (so its REDUCE_ONLY reads
"cash priority"), with the exposure band its ceiling in band_step steps. The defaults are
exposure-coach's own thresholds. prob_pct maps "<verdict> <band>" to a % and ships empty.
With 2+ critical inputs missing the call reads "Posture: not enough data", never
exposure-coach's REDUCE_ONLY fallback, and is not scored. Each run is one "posture" call on
SPY, whose +N closes score it against its quote input: SPY's last regular-session price on
the tape, or its last daily close from moomoo, named as that, when the tape's price is older
than that close or missing. Only the first scored call of a trading day gets outcomes.

The three skills that ask FMP for prices run on moomoo's stored daily bars once those reach
the last session (collectors/moomoo_history.py, skill_prices.py): offline, with no key. The
indexes are read as SPY and QQQ, which each report's row says (read_as) as the skill itself
calls them the indexes, and moomoo has no VIX or Treasury yields, so those parts of
a skill score take its own missing-data path. Without the bars, or if a skill fails on them
and an FMP key is set, it runs its own way. The two that fetch Monty's CSVs do so, and run on
the tape's copy when that fails. again() says when a call that missed an input can
have it, so signing in to OpenD gives a verdict in minutes.

fill_past() works out what the rule would have said on each of the last SESSIONS sessions,
from the bars and Monty's CSV rows dated before that session, as a call at its open would
have had them, into state/posture_past.json. It is never journalled, never scored and always
shown as worked out. Its limits: the breadth CSV marks its peaks and troughs afterwards, so
past runs get none; its older rows are as published today, not as first published; and the
closes are adjusted for the dividends paid since.
"""

import csv
import functools
import json
import logging
import os
import shutil
import tempfile
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import yaml

from powerhouse import skills
from powerhouse.clock import NEW_YORK, regular_hours
from powerhouse.collectors import moomoo_history as history
from powerhouse.collectors import monty
from powerhouse.feeds import load_feeds
from powerhouse.outcomes import quote
from powerhouse.skill_prices import STAND_IN

log = logging.getLogger(__name__)

# exposure-coach input: (skill, label)
INPUTS = {
    "breadth": ("market-breadth-analyzer", "breadth"),
    "uptrend": ("uptrend-analyzer", "uptrend"),
    "regime": ("macro-regime-detector", "macro regime"),
    "top_risk": ("market-top-detector", "market top"),
    "ftd": ("ftd-detector", "follow-through day"),
}
ON_CSVS = ("market-breadth-analyzer", "uptrend-analyzer")  # the skills that read Monty's CSVs
CRITICAL = {"breadth", "regime", "top_risk"}  # exposure-coach's own critical inputs
NOT_ENOUGH = "Posture: not enough data"
AT_CLOSE = timedelta(minutes=5)  # a last print this near the close is the close
DEFAULTS = {"min_composite": 50, "min_top_risk": 40, "band_step": 20, "prob_pct": {}}


def _rules(data: Path) -> dict:
    try:
        doc = yaml.safe_load((data / "rules.yaml").read_text(encoding="utf-8")) or {}
        return {**DEFAULTS, **(doc.get("posture") or {})}
    except FileNotFoundError:
        return DEFAULTS
    except (OSError, yaml.YAMLError, AttributeError) as e:  # a half-saved edit
        log.warning("rules.yaml unreadable, posture uses the defaults: %s", e)
        return DEFAULTS


def _verdict(composite: float | None, top: float | None, missing, rules: dict) -> str:
    """The owner's rule on exposure-coach's composite and top-risk scores."""
    if composite is None or len(CRITICAL & set(missing)) >= 2:
        return NOT_ENOUGH
    allowed = composite >= rules["min_composite"] and (
        top is None or top >= rules["min_top_risk"])
    return "new entries allowed" if allowed else "cash priority"


def _assess(skill) -> tuple[dict, set]:
    """Runs every input's skill, then exposure-coach on their reports, through
    skill(name, args): (exposure-coach's result, the missing inputs)."""
    args, missing = ["--json-only"], set()
    for key, (name, _) in INPUTS.items():
        r = skill(name, [])
        if r["ok"]:
            args += [f"--{key.replace('_', '-')}", str(r["path"])]
        else:
            missing.add(key)
    coach = skill("exposure-coach", args)
    if coach["ok"]:  # it also drops an input it can't use
        missing |= set(coach["data"].get("inputs_missing") or []) & INPUTS.keys()
    return coach, missing


def _csvs(data: Path, folder: Path, marks: bool = True) -> Path:
    """Monty's CSVs as the tape has them, written into folder under their own file names.
    marks=False clears the peak and trough marks."""
    folder.mkdir(parents=True, exist_ok=True)
    rows, _ = monty.latest(data)
    for feed, (url, _, key, _) in monty.FILES.items():
        mine = sorted((r["payload"] for (f, _, _), r in rows.items() if f == feed),
                      key=lambda p: p[key])
        path = folder / url.rsplit("/", 1)[1]
        if not mine:
            path.unlink(missing_ok=True)
            continue
        tmp = path.with_name(path.name + ".tmp")  # whole or not at all: a past run reuses it
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            out = csv.DictWriter(f, list(mine[-1]), restval="", extrasaction="ignore")
            out.writeheader()
            out.writerows(p if marks else {
                c: "False" if c.startswith("Is_") else v for c, v in p.items()} for p in mine)
        os.replace(tmp, path)
    return folder


def _on_files(skills_dir: Path, name: str, args: list[str], out: Path, stored: tuple) -> dict:
    # The script's own option: the Nasdaq index is read as QQQ, and its report says so.
    extra = ["--nasdaq-symbol", "QQQ"] if name == "ftd-detector" else []
    return skills.run(skills_dir, name, [*args, *extra], out, stored)


def _spy(data: Path, now: datetime, day: date) -> dict:
    """The call's price: SPY on the tape at day's close or since, else its daily close from
    moomoo, else an older one from the tape, all as of their own time."""
    got = quote(data, "SPY", now)
    doc = history.read(data, "SPY")
    close = regular_hours(day)[1]
    if not doc or doc["bars"][-1]["date"] != day.isoformat() or (
            got["as_of"] and datetime.fromisoformat(got["as_of"]) >= close - AT_CLOSE):
        return got
    return {"source": "moomoo daily close quote", "fetched_at": now.isoformat(),
            "as_of": close.isoformat(),
            "payload": {"symbol": "SPY", "price": doc["bars"][-1]["close"],
                        "note": f"last daily close, {day}"}}


def _scored_day(journal, now: datetime) -> bool:
    """True when a call now is its day's first scored one, on a trading day."""
    day = now.astimezone(NEW_YORK).date()
    start = datetime.combine(day, time(), NEW_YORK).astimezone(UTC).isoformat()
    return regular_hours(day) is not None and not journal.db.execute(
        "SELECT 1 FROM outcomes o JOIN calls c ON c.id = o.call_id"
        " WHERE c.kind = 'posture' AND c.ts >= ? LIMIT 1", (start,)).fetchone()


def run(data_dir: Path, journal, skills_dir: Path, now: datetime) -> int:
    """Records today's posture call; returns its id."""
    data = Path(data_dir)
    rules, feeds = _rules(data), load_feeds()
    snap = skills.snapshot_id(now)
    stamp, day = now.isoformat(), history.session(now)
    inputs, ran = [_spy(data, now, day)], []
    ready = history.ready(data, now)
    close = regular_hours(day)[1].isoformat()
    if ready:
        inputs.append({"source": "moomoo daily bars", "fetched_at": stamp, "as_of": close,
                       "payload": {"session": day.isoformat(), "read_as": STAND_IN, "closes": {
                           s: doc["bars"][-1]["close"] for s in history.SYMBOLS
                           if (doc := history.read(data, s))}}})

    @functools.cache
    def stored() -> tuple:
        return data / history.DAILY, day, _csvs(data, data / "work" / "posture")

    def skill(name: str, skill_args: list[str]) -> dict:
        out, on_bars = data / "runs" / snap / name, name in ready
        if on_bars:
            r = _on_files(skills_dir, name, skill_args, out, stored())
            on_bars = r["ok"] or not os.environ.get(feeds["fmp"]["env"])
        if not on_bars:
            r = skills.run(skills_dir, name, skill_args, out)
        if not r["ok"] and name in ON_CSVS and any(stored()[2].iterdir()):
            r = _on_files(skills_dir, name, skill_args, out, stored())
        if r.get("reason") != "skill not installed":
            ran.append(name)
        if not r["ok"]:
            log.info("%s: %s", name, r["reason"])
        row = {"source": name, "fetched_at": stamp, "as_of": close if on_bars else stamp,
               "payload": r["data"] if r["ok"] else {"failed": r["reason"]}}
        if on_bars:
            lic = feeds["moomoo"]["licence"]
            row["payload"] = {**row["payload"], "prices_from": "moomoo daily bars",
                              "read_as": STAND_IN}
            row["licence"] = {"vendor": "moomoo", "no_train": lic["no_train"],
                              "purge_on_cancel": lic["purge_on_cancel"]}
        inputs.append(row)
        return r

    coach, missing = _assess(skill)
    notes = [f"{len(INPUTS) - len(missing)} of {len(INPUTS)} inputs"]
    notes += [f"{label}: no data" for key, (_, label) in INPUTS.items() if key in missing]
    d = coach["data"] if coach["ok"] else {}
    verdict = _verdict(d.get("composite_score"),
                       (d.get("component_scores") or {}).get("top_risk_score"), missing, rules)
    prob = None
    if not coach["ok"]:
        notes.append(f"exposure coach: {coach['reason']}")
    elif verdict != NOT_ENOUGH:
        ceiling = d["exposure_ceiling_pct"]
        band = ceiling // rules["band_step"] * rules["band_step"]
        prob = (rules["prob_pct"] or {}).get(f"{verdict} {band}")
        notes.append(f"by your posture rule · ceiling {ceiling}% · band {band}")
    first = _scored_day(journal, now)
    call = journal.record_call("posture", "SPY", verdict, " · ".join(notes), inputs, ran,
                               prob_pct=prob, snapshot_id=snap)
    if verdict != NOT_ENOUGH and first:
        journal.add_outcome_slots(call, now.astimezone(NEW_YORK).date())
    return call


def missed(reasoning: str | None) -> set[str]:
    """The inputs a call's notes name as "no data"."""
    said = (reasoning or "").split(" · ")
    return {key for key, (_, label) in INPUTS.items() if f"{label}: no data" in said}


def again(data_dir: Path, journal, now: datetime) -> bool:
    """True when moomoo's bars can fill an input the last call missed: they were stored after
    it began, and no more are on their way. So once per arrival, at any hour."""
    last = journal.db.execute("SELECT reasoning, snapshot_id FROM calls WHERE kind = 'posture'"
                              " ORDER BY id DESC LIMIT 1").fetchone()
    want = missed(last["reasoning"]) if last else set(INPUTS)
    if not {INPUTS[k][0] for k in want} & history.ready(data_dir, now):
        return False
    came = history.arrived(data_dir, now)
    began = datetime.strptime(last["snapshot_id"][:16], "%Y%m%dT%H%M%SZ").replace(
        tzinfo=UTC) if last else None
    return came is not None and (began is None or came > began)


SESSIONS = 90
TRIES = 3  # a worked-out session that missed an input is run again this often
PAST = Path("state") / "posture_past.json"


def _past(data: Path) -> dict:
    """{session: {as_of, missing, symbols, tries, composite, top, ceiling}}, as stored."""
    try:
        return dict(json.loads((data / PAST).read_bytes())["days"])
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def past_days(data_dir: Path) -> dict[date, dict]:
    """The worked-out sessions by the owner's rule as it stands: {day: {verdict, ceiling,
    as_of}}, ceiling None when there was not enough data."""
    rules, out = _rules(Path(data_dir)), {}
    for day, d in _past(Path(data_dir)).items():
        verdict = _verdict(d["composite"], d["top"], d["missing"], rules)
        out[date.fromisoformat(day)] = {
            "verdict": verdict, "as_of": d["as_of"],
            "ceiling": None if verdict == NOT_ENOUGH else d["ceiling"]}
    return out


def first_live(journal) -> date | None:
    """The New York day of the first live call with a verdict."""
    (ts,) = journal.db.execute("SELECT min(ts) FROM calls WHERE kind = 'posture'"
                               " AND verdict != ?", (NOT_ENOUGH,)).fetchone()
    return datetime.fromisoformat(ts).astimezone(NEW_YORK).date() if ts else None


def fill_past(data_dir: Path, journal, skills_dir: Path, now: datetime, most: int = 3,
              halt=lambda: False) -> int:
    """Works out up to `most` sessions before today and the first live verdict, newest first,
    each stored as it is done, until halt() is true; returns how many. A session that missed
    an input or its ceiling is worked out again up to TRIES times, and when bars of more
    symbols are stored. It waits for the bars and Monty's CSVs."""
    data = Path(data_dir)
    spy = history.read(data, "SPY")
    # SPY's bars come first: the rest may still be on their way.
    if not spy or (now - datetime.fromisoformat(spy["ts"]) < history.QUIET
                   and history.arrived(data, now) is None) or any(
            not (Path(skills_dir) / name / "scripts").is_dir()
            for name in [*(n for n, _ in INPUTS.values()), "exposure-coach"]):
        return 0
    held = sum(history.read(data, s) is not None for s in history.SYMBOLS)
    days = [b["date"] for b in spy["bars"]]
    end = min(filter(None, (now.astimezone(NEW_YORK).date(), first_live(journal)))).isoformat()
    done = _past(data)
    pairs = list(zip(days, days[1:]))[-SESSIONS:]  # (the last bar it may see, the session)
    todo = [(before, day) for before, day in reversed(pairs) if day < end and (
        day not in done or ((done[day]["missing"] or done[day]["composite"] is None) and (
            done[day]["tries"] < TRIES or done[day]["symbols"] < held)))][:most]
    if not todo:
        return 0
    work = data / "work" / "posture_past"
    tape = max((p.stat().st_mtime for p in (data / "tape" / monty.SOURCE).glob("*.jsonl")),
               default=0.0)
    names = [work / url.rsplit("/", 1)[1] for url, *_ in monty.FILES.values()]
    if not all(p.exists() and p.stat().st_mtime >= tape for p in names):
        _csvs(data, work, marks=False)
    if not all(p.exists() for p in names):
        return 0
    for left in work.glob("tmp*"):  # a killed core's: one job at a time runs here
        shutil.rmtree(left, ignore_errors=True)
    count = 0
    for before, day in todo:
        if halt():
            break
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            stored = data / history.DAILY, before, work

            def skill(name: str, args: list[str], out=Path(tmp), stored=stored) -> dict:
                if name == "exposure-coach":
                    return skills.run(skills_dir, name, args, out / name)
                return _on_files(skills_dir, name, args, out / name, stored)

            coach, missing = _assess(skill)
        d = coach["data"] if coach["ok"] else {}
        done[day] = {
            "as_of": regular_hours(date.fromisoformat(before))[1].isoformat(),
            "missing": sorted(missing), "symbols": held,
            "tries": done.get(day, {}).get("tries", 0) + 1, "composite": d.get("composite_score"),
            "top": (d.get("component_scores") or {}).get("top_risk_score"),
            "ceiling": d.get("exposure_ceiling_pct")}
        doc = {"ts": now.astimezone(UTC).isoformat(),
               "days": {k: done[k] for k in sorted(done) if k >= pairs[0][1]}}
        path = data / PAST
        tmp_path = path.with_name(path.name + ".tmp")
        tmp_path.write_text(json.dumps(doc), encoding="utf-8")
        os.replace(tmp_path, path)
        count += 1
    return count
