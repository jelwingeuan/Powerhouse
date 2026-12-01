"""CI guards from the spec: never Yahoo, never yfinance (Yahoo's terms ban collection)."""

import ast
from pathlib import Path

import yaml

from powerhouse.feeds import load_feeds
from powerhouse.net import EGRESS

CORE = Path(__file__).parents[1]


def _yfinance(node: ast.AST) -> bool:
    if isinstance(node, ast.Import):
        names = [a.name for a in node.names]
    elif isinstance(node, ast.ImportFrom):
        names = [node.module or ""]
    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
        names = [node.value]  # importlib.import_module("yfinance")
    else:
        return False
    return any(n.split(".")[0] == "yfinance" for n in names)


def test_no_core_module_imports_yfinance():
    for path in (CORE / "src").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assert not any(_yfinance(n) for n in ast.walk(tree)), path.name
    assert 'name = "yfinance"' not in (CORE / "uv.lock").read_text(encoding="utf-8")


def test_feeds_and_egress_yaml_list_no_yahoo_host():
    egress = yaml.safe_load(EGRESS.read_text(encoding="utf-8"))
    hosts = [h for feed in load_feeds().values() for h in feed["hosts"]]
    hosts += egress["core"] + [s["host"] for s in egress["skills"]]
    assert hosts and not [h for h in hosts if "yahoo" in h.lower()]
