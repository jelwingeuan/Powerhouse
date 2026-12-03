"""The skill runner against fixture skills: no owner's skills, no network."""

import shutil
import time
from datetime import date
from pathlib import Path

from powerhouse import skills

FIXTURES = Path(__file__).parent / "fixtures" / "skills"


def script(skills_dir: Path, name: str, body: str) -> None:
    path = skills_dir / name / "scripts" / skills.SCRIPTS[name][0]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def test_the_runner_reads_the_report_and_turns_each_failure_into_a_reason(tmp_path, monkeypatch):
    shutil.copytree(FIXTURES, tmp_path / "skills")
    run = tmp_path / "runs" / "S-1"
    ok = skills.run(tmp_path / "skills", "market-breadth-analyzer", [], run / "breadth")
    assert ok["ok"] and ok["data"]["composite"]["composite_score"] == 55
    assert ok["path"].name.startswith("market_breadth_2")  # not market_breadth_history.json

    assert skills.run(tmp_path / "none", "ftd-detector", [], run / "ftd") == {
        "ok": False, "reason": "skill not installed"}
    script(tmp_path / "skills", "macro-regime-detector", "import sys\n"
           "print('ERROR: missing required dependencies', file=sys.stderr)\nsys.exit(2)")
    assert skills.run(tmp_path / "skills", "macro-regime-detector", [], run / "macro") == {
        "ok": False, "reason": "failed (exit 2): ERROR: missing required dependencies"}
    script(tmp_path / "skills", "uptrend-analyzer", "pass")
    assert skills.run(tmp_path / "skills", "uptrend-analyzer", [], run / "up")["reason"] == (
        "wrote no report")

    monkeypatch.setattr(skills, "TIMEOUT_S", 1)
    script(tmp_path / "skills", "ftd-detector", "import time\ntime.sleep(30)")
    start = time.monotonic()
    slow = skills.run(tmp_path / "skills", "ftd-detector", [], run / "ftd")
    assert slow == {"ok": False, "reason": "no answer in 1 s"}
    assert time.monotonic() - start < 15


DUMP_ENV = """import json, os, sys
out = sys.argv[sys.argv.index("--output-dir") + 1]
open(os.path.join(out, "{report}"), "w").write(json.dumps(dict(os.environ)))
"""


def test_a_skill_gets_no_injected_secret_but_its_own_vendor_key(tmp_path, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "*")  # a bypass list would skip the egress proxy
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:tg-secret")
    monkeypatch.setenv("FMP_API_KEY", "fmp-secret")
    monkeypatch.setenv("PH_SECRET_NAMES", "TELEGRAM_BOT_TOKEN,FMP_API_KEY")
    skills_dir, run = tmp_path / "skills", tmp_path / "runs" / "S-1"
    script(skills_dir, "market-top-detector", DUMP_ENV.format(report="market_top_1.json"))
    script(skills_dir, "uptrend-analyzer", DUMP_ENV.format(report="uptrend_analysis_1.json"))
    top = skills.run(skills_dir, "market-top-detector", [], run / "top")["data"]
    up = skills.run(skills_dir, "uptrend-analyzer", [], run / "up")["data"]
    assert top["FMP_API_KEY"] == "fmp-secret" and "FMP_API_KEY" not in up
    for env in (top, up):
        assert "TELEGRAM_BOT_TOKEN" not in env and "PH_SECRET_NAMES" not in env
        assert env["PYTHONUTF8"] == "1" and "PATH" in env
        proxy_env = {key.lower(): value for key, value in env.items()}
        assert proxy_env["https_proxy"] == proxy_env["http_proxy"] == skills.PROXY
        assert not {"NO_PROXY", "no_proxy"} & env.keys()

    script(skills_dir, "ftd-detector", "import sys\nprint('HTTPError: 401 for "
           "https://financialmodelingprep.com/api?apikey=fmp-secret', file=sys.stderr)\n"
           "sys.exit(1)")
    reason = skills.run(skills_dir, "ftd-detector", [], run / "ftd")["reason"]
    assert reason == ("failed (exit 1): HTTPError: 401 for "
                      "https://financialmodelingprep.com/api?apikey=[REDACTED]")


def test_run_folders_over_30_days_old_are_removed(tmp_path):
    runs = tmp_path / "runs"
    for name in ("20261031T133000Z-aaaa", "20261101T133000Z-bbbb", "notes"):
        (runs / name).mkdir(parents=True)
    assert skills.prune_runs(tmp_path, date(2026, 12, 1)) == 1
    assert sorted(p.name for p in runs.iterdir()) == ["20261101T133000Z-bbbb", "notes"]
