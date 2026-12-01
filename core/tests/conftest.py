import pytest


@pytest.fixture(autouse=True)
def _any_api_port(monkeypatch):
    """A core started by a test serves the app's API on a free port, never the real one."""
    monkeypatch.setenv("PH_API_PORT", "0")
