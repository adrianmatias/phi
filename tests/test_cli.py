"""Behaviour tests for the phi CLI entry points driven in process and via `python -m phi`."""

import io
import json
import subprocess
import sys

import pytest

from phi.backends.auth import AuthSource, AuthStatus
from phi.backends.base import Backend, BackendStatus
from phi.backends.registry import BackendRegistry
from phi.cli.main import main
from phi.cli.worker import main as worker_main
from phi.core.models import Completion, Effort, Message
from phi.repl.protocol import FrameKind, WireFrame


class _EchoCodeBackend(Backend):
    provider = "fake"
    default_model = "v1"

    def complete(
        self,
        messages: tuple[Message, ...],
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> Completion:
        assert messages
        _ = effort
        return Completion(text="```python\ndone(6 * 7)\n```", model=model or self.default_model)

    def status(self) -> BackendStatus:
        return BackendStatus(provider=self.provider, kind="test", available=True, detail="in-mem")

    def auth_status(self) -> AuthStatus:
        return AuthStatus(provider=self.provider, source=AuthSource.LOCAL, available=True)


def test_cli_backends_text_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    """`phi backends` lists providers in both table and JSON format."""
    assert main(["backends"]) == 0
    out = capsys.readouterr().out
    assert "agy-cli" in out
    assert "deepseek" in out

    assert main(["backends", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert any(row["provider"] == "gemini-cli" for row in rows)


def test_cli_run_end_to_end_and_error_exit(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`phi run` runs invoke end to end (with explicit or default backend) and exits 1 on error."""
    registry = BackendRegistry()
    registry.register(_EchoCodeBackend())

    assert main(["run", "multiply", "--backend", "fake:v1"], registry=registry) == 0
    assert capsys.readouterr().out.strip() == "42"

    monkeypatch.setenv("PHI_BACKEND", "fake:v1")
    assert main(["run", "multiply", "--json"], registry=registry) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["result"] == 42
    assert len(payload["trace"]) >= 4

    assert main(["run", "fail", "--backend", "missing:v1"], registry=registry) == 1
    assert "phi error" in capsys.readouterr().err


def test_cli_worker_main_and_module_entrypoint(monkeypatch: pytest.MonkeyPatch) -> None:
    """Worker CLI serves shutdown cleanly in process and `python -m phi --help` exits 0."""
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(WireFrame(kind=FrameKind.SHUTDOWN).model_dump_json() + "\n")
    )
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    assert worker_main() == 0

    proc = subprocess.run(
        [sys.executable, "-m", "phi", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "backends" in proc.stdout and "run" in proc.stdout
