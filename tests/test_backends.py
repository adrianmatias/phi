"""Behaviour tests for BackendRegistry, direct HTTP backends, and sanctioned CLI plan bridges."""

import io
import json
import subprocess
import urllib.error
import urllib.request
from email.message import Message as EmailMessage
from pathlib import Path
from types import TracebackType

import pytest

from phi.backends.auth import CredentialStore
from phi.backends.cli import CLI_SPECS, CliBackend
from phi.backends.http import GeminiApiBackend, HttpSpec, OpenAICompatibleBackend
from phi.backends.registry import BackendRegistry
from phi.core.errors import BackendError
from phi.core.models import Effort, Message, Role


class _FakeHttpResponse:
    def __init__(self, body: str) -> None:
        self._body = body.encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _tb: TracebackType | None,
    ) -> None:
        return None


def test_registry_resolves_builtin_providers_and_reports_statuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BackendRegistry resolves provider[:model], maps :default, and picks default_spec."""
    registry = BackendRegistry()
    backend, model = registry.resolve("deepseek:deepseek-v4-pro")
    assert backend.provider == "deepseek"
    assert model == "deepseek-v4-pro"

    _, default_ds = registry.resolve("deepseek:default")
    assert default_ds == "deepseek-flash"
    assert registry.context_window("deepseek:deepseek-flash") == 1_000_000
    assert registry.catalog()[0].open_weights is True
    assert registry.providers()[0] == "deepseek"

    cli_backend, default_model = registry.resolve("agy-cli:default")
    assert cli_backend.provider == "agy-cli"
    assert default_model == ""

    monkeypatch.setenv("PHI_BACKEND", "deepseek:deepseek-chat")
    assert registry.default_spec() == "deepseek:deepseek-chat"

    monkeypatch.delenv("PHI_BACKEND", raising=False)
    assert registry.default_spec() != ""

    empty_registry = BackendRegistry()
    monkeypatch.setattr(empty_registry, "statuses", list)
    with pytest.raises(BackendError, match="no ready backend found"):
        empty_registry.default_spec()

    names = [s.provider for s in registry.statuses()]
    assert {
        "agy-cli",
        "claude-cli",
        "codex-cli",
        "deepseek",
        "gemini-api",
        "gemini-cli",
        "local",
        "openrouter",
    } <= set(names)

    or_backend, or_model = registry.resolve("openrouter:deepseek/deepseek-r1:free")
    assert or_backend.provider == "openrouter"
    assert or_model == "deepseek/deepseek-r1:free"
    _, or_default = registry.resolve("openrouter:default")
    assert or_default == "deepseek/deepseek-v4-flash"
    assert registry.context_window("openrouter:google/gemini-2.5-pro") == 1_000_000
    assert len(registry.models_for("openrouter")) >= 3

    with pytest.raises(BackendError, match="unknown backend"):
        registry.resolve("nonexistent:v1")


def test_openai_compatible_backend_decodes_and_handles_errors(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """OpenAICompatibleBackend sends Bearer auth when configured and decodes response + errors."""
    store = CredentialStore(tmp_path / "creds.json")
    spec = HttpSpec("deepseek", "https://api.deepseek.com/v1", "deepseek-chat", "DEEPSEEK_API_KEY")
    backend = OpenAICompatibleBackend(spec, store=store)
    msgs = (Message(role=Role.USER, content="hi"),)

    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert backend.status().available is False
    with pytest.raises(BackendError, match="missing DEEPSEEK_API_KEY"):
        backend.complete(msgs)

    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    assert backend.status().available is True

    body = json.dumps(
        {
            "model": "deepseek-chat",
            "choices": [{"message": {"content": "done(7)"}}],
            "usage": {
                "prompt_tokens": 12,
                "completion_tokens": 8,
                "prompt_cache_hit_tokens": 6,
            },
        }
    )
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: _FakeHttpResponse(body))
    completion = backend.complete(msgs, model="deepseek-reasoner", effort=Effort.HIGH)
    assert completion.text == "done(7)"
    assert completion.usage.total_tokens == 20
    assert completion.usage.cached_tokens == 6

    local = OpenAICompatibleBackend(HttpSpec("local", "http://127.0.0.1:11434/v1", "llama3.2"))
    assert local.status().available is True
    assert local.complete(msgs).text == "done(7)"

    seen_requests: list[urllib.request.Request] = []

    def capture_openrouter(req: urllib.request.Request, timeout: float = 0) -> _FakeHttpResponse:
        _ = timeout
        seen_requests.append(req)
        return _FakeHttpResponse(body)

    monkeypatch.setenv("OPENROUTER_API_KEY", "or-test")
    monkeypatch.setattr(urllib.request, "urlopen", capture_openrouter)
    or_backend, or_model = BackendRegistry(store=store).resolve("openrouter:deepseek/deepseek-r1")
    or_comp = or_backend.complete(msgs, model=or_model, effort=Effort.MAX)
    assert or_comp.text == "done(7)"
    assert seen_requests[-1].get_header("X-title") == "phi"
    raw_data = seen_requests[-1].data
    assert isinstance(raw_data, bytes)
    or_payload = json.loads(raw_data.decode("utf-8"))
    assert or_payload["reasoning"] == {"effort": "high"}

    def raise_http(_req: object, timeout: float = 0) -> object:
        raise urllib.error.HTTPError("https://x", 500, "err", EmailMessage(), io.BytesIO(b"fail"))

    monkeypatch.setattr(urllib.request, "urlopen", raise_http)
    with pytest.raises(BackendError, match="HTTP 500"):
        backend.complete(msgs)

    def raise_url(_req: object, timeout: float = 0) -> object:
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", raise_url)
    with pytest.raises(BackendError, match="network error"):
        backend.complete(msgs)

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: _FakeHttpResponse("{}"))
    with pytest.raises(BackendError, match="malformed response"):
        backend.complete(msgs)

    empty = json.dumps({"choices": []})
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: _FakeHttpResponse(empty))
    with pytest.raises(BackendError, match="empty choices"):
        backend.complete(msgs)


def test_gemini_api_backend_decodes_and_handles_errors(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """GeminiApiBackend encodes system_instruction + turns and decodes generateContent JSON."""
    backend = GeminiApiBackend(store=CredentialStore(tmp_path / "creds.json"))
    msgs = (
        Message(role=Role.SYSTEM, content="sys"),
        Message(role=Role.USER, content="q"),
        Message(role=Role.ASSISTANT, content="a"),
    )
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert backend.status().available is False
    with pytest.raises(BackendError, match="missing GEMINI_API_KEY"):
        backend.complete(msgs)

    monkeypatch.setenv("GEMINI_API_KEY", "g-test")
    assert backend.status().available is True

    body = json.dumps(
        {
            "candidates": [{"content": {"parts": [{"text": "done(9)"}]}}],
            "usageMetadata": {
                "promptTokenCount": 10,
                "candidatesTokenCount": 4,
                "cachedContentTokenCount": 5,
            },
        }
    )
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: _FakeHttpResponse(body))
    completion = backend.complete(msgs, model="gemini-2.5-pro")
    assert completion.text == "done(9)"
    assert completion.model == "gemini-2.5-pro"
    assert completion.usage.total_tokens == 14
    assert completion.usage.cached_tokens == 5

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: _FakeHttpResponse("bad"))
    with pytest.raises(BackendError, match="malformed response"):
        backend.complete(msgs)

    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda req, timeout=0: _FakeHttpResponse(json.dumps({"candidates": []})),
    )
    with pytest.raises(BackendError, match="empty candidates"):
        backend.complete(msgs)


@pytest.mark.parametrize(
    ("provider", "model", "expected_fragment"),
    [
        (
            "agy-cli",
            "default",
            ["agy", "--output-format", "json", "--disable-slash-commands", "--print=hello"],
        ),
        (
            "agy-cli",
            "gemini-4",
            [
                "agy",
                "--output-format",
                "json",
                "--disable-slash-commands",
                "--model",
                "gemini-4",
                "--print=hello",
            ],
        ),
        (
            "gemini-cli",
            "gemini-2.5-pro",
            ["gemini", "--output-format", "json", "-m", "gemini-2.5-pro", "-p", "hello"],
        ),
        (
            "claude-cli",
            "sonnet",
            ["claude", "--output-format", "json", "--model", "sonnet", "-p", "hello"],
        ),
        ("codex-cli", "o3", ["codex", "exec", "--model", "o3", "hello"]),
    ],
)
def test_cli_backend_builds_sanctioned_commands(
    provider: str,
    model: str,
    expected_fragment: list[str],
) -> None:
    """CliBackend builds exact official headless commands from declarative CliSpec entries."""
    spec = next(item for item in CLI_SPECS if item.provider == provider)
    assert CliBackend(spec).build_command("hello", model) == expected_fragment

    if provider == "agy-cli":
        high_cmd = CliBackend(spec).build_command("hello", model, effort=Effort.HIGH)
        assert "--effort" in high_cmd and "high" in high_cmd


def test_cli_backend_executes_and_decodes_json_and_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CliBackend decodes JSON print output, falls back to text, and wraps CLI failures."""
    spec = next(item for item in CLI_SPECS if item.provider == "gemini-cli")
    backend = CliBackend(spec)
    msgs = (Message(role=Role.USER, content="hi"),)

    monkeypatch.setattr("shutil.which", lambda _name: None)
    assert backend.status().available is False
    with pytest.raises(BackendError, match="not found on PATH"):
        backend.complete(msgs)

    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    assert backend.status().available is True

    json_out = json.dumps(
        {"response": "done(11)", "usage": {"input_tokens": 3, "output_tokens": 4}}
    )
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=json_out, stderr=""),
    )
    comp = backend.complete(msgs)
    assert comp.text == "done(11)"
    assert comp.usage.total_tokens == 7

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout="plain text\n", stderr=""),
    )
    assert backend.complete(msgs).text == "plain text"

    huge_msgs = (Message(role=Role.USER, content="x" * 130_000),)
    seen_cmd: list[list[str]] = []

    def capture_cmd(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
        seen_cmd.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    monkeypatch.setattr(subprocess, "run", capture_cmd)
    assert backend.complete(huge_msgs).text == "ok"
    assert len(seen_cmd[-1][-1].encode("utf-8")) <= 96_000
    assert "truncated" in seen_cmd[-1][-1]

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 2, stdout="", stderr="auth error"),
    )
    with pytest.raises(BackendError, match="exited 2"):
        backend.complete(msgs)

    def raise_timeout(cmd: list[str], **_kw: object) -> object:
        raise subprocess.TimeoutExpired(cmd, 1.0)

    monkeypatch.setattr(subprocess, "run", raise_timeout)
    with pytest.raises(BackendError, match="failed"):
        backend.complete(msgs)
