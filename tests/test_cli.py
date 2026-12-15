"""Behaviour tests for the phi CLI entry points driven in process and via `python -m phi`."""

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from phi.backends.auth import AuthSource, AuthStatus
from phi.backends.base import Backend, BackendStatus
from phi.backends.registry import BackendRegistry
from phi.cli.main import main
from phi.cli.worker import main as worker_main
from phi.core.models import Completion, Effort, Message, Usage
from phi.repl.protocol import FrameKind, WireFrame
from phi.tui.session import SessionStore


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
    assert payload["error"] == ""
    assert set(payload["usage"]) == {
        "input_tokens",
        "output_tokens",
        "cached_tokens",
        "reasoning_tokens",
    }
    assert payload["cost_usd"] == 0.0
    assert len(payload["trace"]) >= 4
    assert any("done(6 * 7)" in str(item.get("code", "")) for item in payload["trace"])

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
    assert "--last" in proc.stdout


def test_cli_plain_phi_accepts_tui_flags(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Plain `phi --backend ...` and `phi -l` launch and resume the TUI without `tui` subcommand."""
    registry = BackendRegistry()
    registry.register(_EchoCodeBackend())
    store = SessionStore(tmp_path / "sessions")

    monkeypatch.setattr(sys, "stdin", io.StringIO("multiply\n/exit\n"))
    assert main(["--backend", "fake:v1", "--effort", "high"], registry, store) == 0
    first_out = capsys.readouterr().out
    assert "42" in first_out
    assert "effort: high" in first_out

    monkeypatch.setattr(sys, "stdin", io.StringIO("/exit\n"))
    assert main(["-l"], registry, store) == 0
    resumed_out = capsys.readouterr().out
    assert "multiply" in resumed_out


class _LoopedBackend(_EchoCodeBackend):
    """A backend that never finishes, so the USD cap must stop the invocation."""

    provider = "deepseek"
    default_model = "deepseek-flash"

    def complete(
        self,
        messages: tuple[Message, ...],
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> Completion:
        _ = messages, effort
        return Completion(
            text="```python\nprint(1)\n```",
            model=model or self.default_model,
            usage=Usage(input_tokens=10_000, output_tokens=10_000),
        )


def test_cli_run_json_reports_error_and_enforces_max_usd(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`run --json` keeps the payload on a hook refusal and `--max-usd` stops a runaway loop."""
    looping = BackendRegistry()
    looping.register(_LoopedBackend())
    code = main(
        [
            "run",
            "loop",
            "--backend",
            "deepseek:deepseek-flash",
            "--json",
            "--max-turns",
            "5",
            "--max-usd",
            "0.001",
        ],
        registry=looping,
    )
    payload = json.loads(capsys.readouterr().out)
    assert code == 1
    assert "cost budget exceeded" in payload["error"]
    assert payload["result"] is None
    assert payload["trace"]
    assert payload["usage"]["output_tokens"] == 10_000


def test_cli_run_streams_progress_lines(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """`run --progress-file` appends one JSON line per completed model turn and keeps cost."""
    registry = BackendRegistry()
    registry.register(_EchoCodeBackend())
    path = tmp_path / "progress.jsonl"
    code = main(
        ["run", "multiply", "--backend", "fake:v1", "--progress-file", str(path)],
        registry=registry,
    )
    assert code == 0
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert lines and lines[0]["turn"] == 1
    assert set(lines[0]) >= {
        "input_tokens",
        "cached_tokens",
        "cache_pct",
        "output_tokens",
        "reasoning_tokens",
        "usd",
        "elapsed_s",
    }
    capsys.readouterr()
