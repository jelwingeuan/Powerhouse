"""feeds.yaml: the feeds the core may run, with their hosts, keys, licence tags and cadence."""

from pathlib import Path

import yaml


def load_feeds(path: Path | None = None) -> dict:
    path = path or Path(__file__).with_name("feeds.yaml")
    return yaml.safe_load(path.read_text(encoding="utf-8"))
