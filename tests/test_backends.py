"""Behaviour tests for BackendRegistry, direct HTTP backends, and sanctioned CLI plan bridges."""

import http.client
import io
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from email.message import Message as EmailMessage
from pathlib import Path
from types import TracebackType

import pytest

from phi.backends.auth import CredentialStore
from phi.backends.cli import CLI_SPECS, CliBackend, CliSpec
from phi.backends.http import GeminiApiBackend, HttpSpec, OpenAICompatibleBackend
from phi.backends.registry import BackendRegistry
from phi.core.errors import BackendError, PhiError
from phi.core.models import Effort, Message, Role, ToolCall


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
    assert registry.context_window("deepseek:deepseek-flash") == 1_048_576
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
    assert or_payload["reasoning"] == {"effort": "max"}

    def raise_http(_req: object, timeout: float = 0) -> object:
        raise urllib.error.HTTPError("https://x", 500, "err", EmailMessage(), io.BytesIO(b"fail"))

    monkeypatch.setattr("phi.backends.http.time.sleep", lambda _s: None)
    transient_attempts = 0

    def flaky_then_ok(_req: object, timeout: float = 0) -> _FakeHttpResponse:
        nonlocal transient_attempts
        _ = timeout
        transient_attempts += 1
        if transient_attempts == 1:
            raise urllib.error.HTTPError("https://x", 503, "busy", EmailMessage(), io.BytesIO(b""))
        return _FakeHttpResponse(body)

    monkeypatch.setattr(urllib.request, "urlopen", flaky_then_ok)
    assert backend.complete(msgs).text == "done(7)"
    assert transient_attempts == 2

    partial_attempts = 0

    def truncated_then_ok(_req: object, timeout: float = 0) -> _FakeHttpResponse:
        nonlocal partial_attempts
        _ = timeout
        partial_attempts += 1
        if partial_attempts == 1:
            raise http.client.IncompleteRead(b"")
        return _FakeHttpResponse(body)

    monkeypatch.setattr(urllib.request, "urlopen", truncated_then_ok)
    assert backend.complete(msgs).text == "done(7)"
    assert partial_attempts == 2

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
        {
            "status": "SUCCESS",
            "response": "done(11)",
            "usage": {"input_tokens": 10, "output_tokens": 4, "cache_read_tokens": 7},
        }
    )
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=json_out, stderr=""),
    )
    comp = backend.complete(msgs)
    assert comp.text == "done(11)"
    assert comp.usage.total_tokens == 14
    assert comp.usage.cached_tokens == 7
    assert "[CLI BRIDGE]" in CliBackend.render_prompt(msgs)
    assert "Do NOT call any of your own built-in tools" in CliBackend.render_prompt(msgs)

    empty_json = json.dumps({"status": "SUCCESS", "response": "", "usage": {"input_tokens": 5}})
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=empty_json, stderr=""),
    )
    with pytest.raises(BackendError, match="empty response"):
        backend.complete(msgs)

    failed_status = json.dumps(
        {"status": "ERROR", "response": "", "error": "tool permission denied"}
    )
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=failed_status, stderr=""),
    )
    with pytest.raises(BackendError, match="status `ERROR`"):
        backend.complete(msgs)

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout="   \n", stderr=""),
    )
    with pytest.raises(BackendError, match="empty output"):
        backend.complete(msgs)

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
    with pytest.raises(BackendError, match="timed out") as timeout_exc:
        backend.complete(huge_msgs)
    assert "failed" in str(timeout_exc.value)
    assert "xxxxxx" not in str(timeout_exc.value)
    assert len(str(timeout_exc.value)) < 300


def test_cli_model_catalog_live_discovery_and_auth_error_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CLI providers expose known + live-discovered models and format exit-41 auth hints cleanly."""
    agy_out = (
        "\r⠋ Fetching available models...\rgemini-4-neon-high             Gemini 4 Neon (High)\n"
        "gemini-4-custom-beta           Gemini 4 Custom Beta\n"
    )
    gemini_out = (
        "Available Gemini Models:\n\n"
        "auto (Auto)\n"
        "  Description:   Let Gemini CLI decide\n\n"
        "gemini-2.5-pro (gemini-2.5-pro)\n"
        "gemini-3.5-pro-next (Gemini 3.5 Pro Next)\n"
    )
    assert CliBackend.parse_models_output(agy_out) == (
        ("gemini-4-neon-high", "Gemini 4 Neon (High)"),
        ("gemini-4-custom-beta", "Gemini 4 Custom Beta"),
    )
    assert CliBackend.parse_models_output(gemini_out) == (
        ("auto", "Auto"),
        ("gemini-2.5-pro", "gemini-2.5-pro"),
        ("gemini-3.5-pro-next", "Gemini 3.5 Pro Next"),
    )

    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        if cmd[0] == "agy":
            return subprocess.CompletedProcess(cmd, 0, stdout=agy_out, stderr="")
        if cmd[0] == "gemini":
            return subprocess.CompletedProcess(cmd, 0, stdout=gemini_out, stderr="")
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="nope")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.delenv("PHI_NO_DISCOVERY", raising=False)
    monkeypatch.delenv("PHI_NO_CLI_DISCOVERY", raising=False)

    registry = BackendRegistry()
    gem_specs = [m.spec for m in registry.models_for("gemini-cli")]
    assert "gemini-cli:default" in gem_specs
    assert "gemini-cli:gemini-2.5-pro" in gem_specs
    assert "gemini-cli:gemini-3.5-flash" in gem_specs
    assert "gemini-cli:gemini-3.5-pro-next" in gem_specs
    # Cached on second lookup
    assert len(calls) == 1
    assert [m.spec for m in registry.models_for("gemini-cli")] == gem_specs
    assert len(calls) == 1

    agy_specs = [m.spec for m in registry.models_for("agy-cli")]
    assert "agy-cli:gemini-4-neon-high" in agy_specs
    assert "agy-cli:gemini-4-custom-beta" in agy_specs

    # Exit-41 JSON auth failure is extracted cleanly with login hint (never cut mid-JSON)
    gem_backend = CliBackend(next(item for item in CLI_SPECS if item.provider == "gemini-cli"))
    auth_json = json.dumps(
        {
            "session_id": "abc",
            "error": {
                "type": "Error",
                "message": "Please set an Auth method in your settings.json or GEMINI_API_KEY",
            },
        }
    )
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 41, stdout=auth_json, stderr=""),
    )
    with pytest.raises(BackendError, match="phi auth login gemini-cli") as exc_info:
        gem_backend.complete((Message(role=Role.USER, content="hi"),))
    assert "Please set an Auth method" in str(exc_info.value)
    assert '"session_id"' not in str(exc_info.value)

    # Graceful fallback when CLI discovery fails or is disabled
    monkeypatch.setenv("PHI_NO_CLI_DISCOVERY", "1")
    fresh_reg = BackendRegistry()
    assert any(m.spec == "gemini-cli:gemini-2.5-pro" for m in fresh_reg.models_for("gemini-cli"))
    monkeypatch.delenv("PHI_NO_DISCOVERY", raising=False)
    monkeypatch.delenv("PHI_NO_CLI_DISCOVERY", raising=False)
    monkeypatch.setattr("shutil.which", lambda _name: None)
    assert gem_backend.discover_models() == ()


def test_cli_stream_json_warm_reuse_usage_timeout_and_cancel(tmp_path: Path) -> None:
    """CliBackend reuses warm stream-json sessions, accounts cache tokens, and cancels promptly."""
    fake_cli = tmp_path / "fake_agy.py"
    fake_cli.write_text(
        "import json, os, sys, time\n"
        "turn = 0\n"
        "for raw in sys.stdin:\n"
        "    frame = json.loads(raw)\n"
        "    content = frame['message']['content']\n"
        "    if 'SLEEP' in content:\n"
        "        time.sleep(5)\n"
        "    if 'EXIT_NOW' in content:\n"
        "        sys.exit(0)\n"
        "    turn += 1\n"
        "    cached = 0 if turn == 1 else 1000\n"
        "    uncached = 1200 if turn == 1 else 200\n"
        "    step = {'event': 'step_update', 'step_update': {'state': 'DONE', "
        "'step_type': 'agent_response', 'usage': {'input_tokens': uncached, "
        "'output_tokens': 15, 'cache_read_tokens': cached}}}\n"
        "    res = {'event': 'result', 'result': {'status': 'SUCCESS', "
        "'response': f'pid={os.getpid()} turn={turn} has_bridge={\"[CLI BRIDGE]\" in content}', "
        "'usage': {'input_tokens': uncached * turn, 'output_tokens': 15 * turn, "
        "'cache_read_tokens': cached}}}\n"
        "    print(json.dumps({'event': 'init'}), flush=True)\n"
        "    print(json.dumps(step), flush=True)\n"
        "    print(json.dumps(res), flush=True)\n",
        encoding="utf-8",
    )
    spec = CliSpec(
        provider="agy-cli",
        binary=sys.executable,
        base_args=(str(fake_cli),),
        stream_args=(str(fake_cli),),
        model_flag="--unused",
        input_excludes_cached=True,
        timeout=5.0,
    )
    backend = CliBackend(spec)
    try:
        m0 = Message(role=Role.SYSTEM, content="sys")
        m1 = Message(role=Role.USER, content="step 1")
        r1 = backend.complete((m0, m1), model="default")
        assert "turn=1" in r1.text and "has_bridge=True" in r1.text
        assert r1.usage.input_tokens == 1200 and r1.usage.cached_tokens == 0

        # Turn 2 matches synced prefix -> reuses exact same warm process and sends delta only!
        m2 = Message(role=Role.ASSISTANT, content=r1.text)
        m3 = Message(role=Role.USER, content="step 2")
        r2 = backend.complete((m0, m1, m2, m3), model="default")
        assert "turn=2" in r2.text and "has_bridge=False" in r2.text
        assert r1.text.split()[0] == r2.text.split()[0]
        assert r2.usage.input_tokens == 1200 and r2.usage.cached_tokens == 1000

        # Early EOF raises clean BackendError
        with pytest.raises(BackendError, match="stream"):
            backend.complete((Message(role=Role.USER, content="EXIT_NOW"),), model="default")

        # Live cancel(thread_id) aborts only the targeted thread's slow stream turn promptly
        main_tid = threading.get_ident()
        threading.Timer(0.15, lambda: backend.cancel(main_tid)).start()
        started = time.monotonic()
        with pytest.raises(BackendError, match="stream"):
            backend.complete((Message(role=Role.USER, content="SLEEP"),), model="default")
        assert time.monotonic() - started < 3.0
        backend.cancel()

        # Repeated close() stays idempotent across subsequent warm sessions
        backend.close()
        r3 = backend.complete((m0, m1), model="default")
        assert "turn=1" in r3.text
        backend.close()

        # Timeout raises concise BackendError without leaking argv
        short_backend = CliBackend(
            CliSpec(
                provider="agy-cli",
                binary=sys.executable,
                base_args=(str(fake_cli),),
                stream_args=(str(fake_cli),),
                input_excludes_cached=True,
                timeout=0.15,
            )
        )
        with pytest.raises(BackendError, match="timed out"):
            short_backend.complete((Message(role=Role.USER, content="SLEEP"),), model="default")
        short_backend.close()
    finally:
        backend.close()

    # Static decode_output also accounts for agy-cli input_excludes_cached via CLI_SPECS
    agy_raw = json.dumps(
        {
            "status": "SUCCESS",
            "response": "ok",
            "usage": {"input_tokens": 2191, "output_tokens": 10, "cache_read_tokens": 10973},
        }
    )
    decoded = CliBackend.decode_output(agy_raw, "agy-cli:gemini-4-hydrogen-high")
    assert decoded.usage.input_tokens == 13164
    assert decoded.usage.cached_tokens == 10973

    # A slug that already encodes its level must not get a second --effort (agy rejects the pair).
    slug_spec = CliSpec(
        provider="agy-cli",
        binary="agy",
        base_args=(),
        model_flag="--model",
        effort_flag="--effort",
    )
    slug_backend = CliBackend(slug_spec)
    assert slug_backend.build_stream_command("gemini-4-neon-xhigh", effort=Effort.MAX) == [
        "agy",
        "--model",
        "gemini-4-neon-xhigh",
    ]
    assert slug_backend.build_stream_command("gemini-4-neon", effort=Effort.HIGH) == [
        "agy",
        "--model",
        "gemini-4-neon",
        "--effort",
        "high",
    ]


def test_minimax_m4_catalog_and_model_level_effort_discovery(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """MiniMax M4 is listed as a top open model and efforts are fetched per model."""
    monkeypatch.delenv("PHI_NO_DISCOVERY", raising=False)
    monkeypatch.delenv("PHI_NO_DISCOVERY", raising=False)
    monkeypatch.delenv("PHI_NO_CLI_DISCOVERY", raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-ds")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")

    or_models_body = json.dumps(
        {
            "data": [
                {
                    "id": "minimax/minimax-m4",
                    "name": "MiniMax: MiniMax M4",
                    "context_length": 1_000_000,
                    "reasoning": {
                        "supported_efforts": ["max", "xhigh", "high", "medium", "low"],
                        "default_effort": "max",
                    },
                },
                {
                    "id": "openai/gpt-5",
                    "name": "OpenAI GPT-5",
                    "context_length": 400_000,
                    "reasoning": {
                        "supported_efforts": ["high", "medium", "low", "minimal"],
                        "default_effort": "medium",
                    },
                },
                {
                    "id": "qwen/qwen3-coder",
                    "name": "Qwen3 Coder",
                    "context_length": 262_144,
                    "reasoning": None,
                },
            ]
        }
    )
    ds_models_body = json.dumps(
        {
            "data": [
                {
                    "id": "deepseek-flash",
                    "name": "DeepSeek-V4.1-Flash",
                    "context_window": 1_048_576,
                    "effort": {"supported_levels": ["low", "high", "max"], "default_level": "high"},
                }
            ]
        }
    )
    agy_out = (
        "gemini-4-neon-low      Gemini 4 Neon (Low)\n"
        "gemini-4-neon-medium   Gemini 4 Neon (Medium)\n"
        "gemini-4-neon-high     Gemini 4 Neon (High)\n"
        "gemini-4-neon-xhigh    Gemini 4 Neon (XHigh)\n"
        "claude-opus-5-5-low    Claude Opus 5.5 (Low)\n"
        "claude-opus-5-5-medium\tClaude Opus 5.5 (Medium)\n"
        "claude-opus-5-5-high   Claude Opus 5.5 (High)\n"
    )

    def fake_urlopen(req: urllib.request.Request, timeout: float = 0) -> _FakeHttpResponse:
        _ = timeout
        if "openrouter.ai" in req.full_url:
            return _FakeHttpResponse(or_models_body)
        if "deepseek.com" in req.full_url:
            return _FakeHttpResponse(ds_models_body)
        raise urllib.error.URLError("unexpected url")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **_kw: subprocess.CompletedProcess(
            cmd, 0, stdout=agy_out if cmd[0] == "agy" else "", stderr=""
        ),
    )

    reg = BackendRegistry(store=CredentialStore(tmp_path / "creds.json"))
    open_top = [m for m in reg.catalog()[:5] if m.open_weights]
    assert any(m.spec == "openrouter:minimax/minimax-m4" for m in open_top)

    assert reg.efforts_for("openrouter:minimax/minimax-m4") == (
        Effort.LOW,
        Effort.MEDIUM,
        Effort.HIGH,
        Effort.XHIGH,
        Effort.MAX,
    )
    assert reg.default_effort_for("openrouter:minimax/minimax-m4") is Effort.MAX
    assert reg.efforts_for("openrouter:openai/gpt-5") == (
        Effort.MINIMAL,
        Effort.LOW,
        Effort.MEDIUM,
        Effort.HIGH,
    )
    assert reg.efforts_for("openrouter:qwen/qwen3-coder") == ()
    assert reg.efforts_for("deepseek:deepseek-flash") == (Effort.LOW, Effort.HIGH, Effort.MAX)
    assert reg.default_effort_for("deepseek:deepseek-flash") is Effort.HIGH
    assert reg.efforts_for("agy-cli:gemini-4-neon-high") == (
        Effort.LOW,
        Effort.MEDIUM,
        Effort.HIGH,
        Effort.XHIGH,
    )
    assert reg.efforts_for("agy-cli:claude-opus-5-5-high") == (
        Effort.LOW,
        Effort.MEDIUM,
        Effort.HIGH,
    )
    assert reg.efforts_for("claude-cli:opus") == (
        Effort.LOW,
        Effort.MEDIUM,
        Effort.HIGH,
        Effort.XHIGH,
        Effort.MAX,
    )

    # Regression checks from cross-family review:
    bare_ds = json.dumps({"data": [{"id": "deepseek-flash", "object": "model"}]})
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda _req, timeout=0: _FakeHttpResponse(bare_ds)
    )
    reg_bare = BackendRegistry(store=CredentialStore(tmp_path / "creds.json"))
    assert reg_bare.context_window("deepseek:deepseek-flash") == 1_048_576
    assert reg_bare.efforts_for("deepseek:deepseek-flash") == (Effort.LOW, Effort.HIGH, Effort.MAX)
    assert reg_bare.validate_effort("deepseek:deepseek-flash", None) is Effort.HIGH
    with pytest.raises(PhiError, match="invalid effort"):
        reg_bare.validate_effort("deepseek:deepseek-flash", Effort.XHIGH)


def test_deepseek_1214_catalog_and_model_badge_discovery() -> None:
    """DeepSeek V4.1 Flash 1214 is cataloged and /models badge metadata surfaces in model notes."""
    reg = BackendRegistry()
    specs = {m.spec: m for m in reg.catalog()}
    assert "openrouter:deepseek/deepseek-v4.1-flash-1214" in specs
    assert specs["openrouter:deepseek/deepseek-v4.1-flash-1214"].open_weights is True
    assert "1214" in specs["deepseek:deepseek-flash"].note

    payload = json.dumps(
        {
            "data": [
                {
                    "id": "deepseek-flash",
                    "name": "DeepSeek-V4.1-Flash",
                    "context_window": 1_048_576,
                    "effort": {"supported_levels": ["low", "high", "max"], "default_level": "high"},
                    "client_metadata": {"deepseek-harness": {"badge": {"text": "1214"}}},
                }
            ]
        }
    )
    parsed = OpenAICompatibleBackend.parse_models_payload(payload, "deepseek")
    assert len(parsed) == 1
    assert "(1214)" in parsed[0].note


def test_openai_tool_calls_and_interleaved_reasoning_wire_roundtrip(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Tool-enabled HTTP backends attach the python tool, decode reasoning/calls, and replay active CoT."""
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-ds")
    seen_payloads: list[dict[str, object]] = []
    body = json.dumps(
        {
            "model": "deepseek-flash",
            "choices": [
                {
                    "message": {
                        "content": "",
                        "reasoning_content": "plan step 1",
                        "tool_calls": [
                            {
                                "id": "call_abc",
                                "type": "function",
                                "function": {"name": "python", "arguments": '{"code": "x = 1"}'},
                            }
                        ],
                    }
                }
            ],
            "usage": {
                "prompt_tokens": 200,
                "completion_tokens": 50,
                "prompt_cache_hit_tokens": 128,
                "completion_tokens_details": {"reasoning_tokens": 35},
            },
        }
    )

    def capture(req: urllib.request.Request, timeout: float = 0) -> _FakeHttpResponse:
        _ = timeout
        assert isinstance(req.data, bytes)
        seen_payloads.append(json.loads(req.data.decode("utf-8")))
        return _FakeHttpResponse(body)

    monkeypatch.setattr(urllib.request, "urlopen", capture)
    reg = BackendRegistry(store=CredentialStore(tmp_path / "creds.json"))
    ds_backend, ds_model = reg.resolve("deepseek:deepseek-flash")
    assert ds_backend.supports_python_tool is True

    prior_call = ToolCall(id="call_old", name="python", arguments='{"code": "done(1)"}')
    active_call = ToolCall(id="call_cur", name="python", arguments='{"code": "y = 2"}')
    history = (
        Message(role=Role.SYSTEM, content="sys"),
        Message(role=Role.USER, content="turn 1"),
        Message(
            role=Role.ASSISTANT,
            content="",
            reasoning_content="stale old reasoning",
            tool_calls=(prior_call,),
        ),
        Message(role=Role.TOOL, content="done", tool_call_id="call_old"),
        Message(role=Role.ASSISTANT, content="Done."),
        Message(role=Role.USER, content="turn 2"),
        Message(
            role=Role.ASSISTANT,
            content="",
            reasoning_content="active reasoning",
            tool_calls=(active_call,),
        ),
        Message(role=Role.TOOL, content="stdout:\n2", tool_call_id="call_cur"),
    )
    comp = ds_backend.complete(history, model=ds_model, effort=Effort.HIGH)
    assert comp.reasoning_content == "plan step 1"
    assert comp.usage.reasoning_tokens == 35
    assert len(comp.tool_calls) == 1 and comp.tool_calls[0].id == "call_abc"

    wire = seen_payloads[-1]
    assert isinstance(wire["tools"], list)
    assert wire["tools"][0]["function"]["name"] == "python"
    wire_msgs = wire["messages"]
    assert isinstance(wire_msgs, list)
    # Old turn assistant drops stale reasoning; active turn assistant preserves reasoning_content
    assert "reasoning_content" not in wire_msgs[2]
    assert wire_msgs[6]["reasoning_content"] == "active reasoning"
    assert wire_msgs[7] == {"role": "tool", "tool_call_id": "call_cur", "content": "stdout:\n2"}

    # Non-tool backend (local) degrades tool history cleanly without sending tools or Role.TOOL
    local_backend, local_model = reg.resolve("local:qwen3")
    assert local_backend.supports_python_tool is False
    local_backend.complete(history, model=local_model)
    local_wire = seen_payloads[-1]
    assert "tools" not in local_wire
    local_msgs = local_wire["messages"]
    assert isinstance(local_msgs, list)
    assert all(m["role"] != "tool" for m in local_msgs)
    assert "python(call_cur)" in str(local_msgs[6]["content"])
