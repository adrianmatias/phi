"""Shared pytest fixtures keeping unit tests offline and deterministic by default."""

import pytest


@pytest.fixture(autouse=True)
def _disable_live_model_discovery(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent BackendRegistry from probing live HTTP/CLI endpoints unless a test opts in."""
    monkeypatch.setenv("PHI_NO_DISCOVERY", "1")
