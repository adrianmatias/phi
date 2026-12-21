"""Behaviour tests for the interactive TUI: sessions, commands, highlighting, history, pickers."""

import io
import os
import re
import shutil
import signal
import sys
import time
from pathlib import Path

import pytest

from phi import (
    AuthSource,
    AuthStatus,
    Backend,
    BackendRegistry,
    BackendStatus,
    Completion,
    Effort,
    EventKind,
    InterruptController,
    InterruptLevel,
    Message,
    PhiError,
    SessionStore,
    StepEvent,
    TraceHook,
    TuiApp,
    TuiConfig,
    TuiStreams,
    Usage,
)
from phi.cli.main import main
from phi.runtime.context import ANCHOR_FILES, WorkspaceContext
from phi.tui.activity import ActivityHook, TraceZoom
from phi.tui.commands import SLASH_COMMANDS, CommandRouter
from phi.tui.files import FileTreeCompleter
from phi.tui.interrupt import InterruptWatcher, WatcherCallbacks
from phi.tui.markdown import MarkdownRenderer
from phi.tui.panel import FlightPanel
from phi.tui.render import LiveMetrics, TuiRenderer
from phi.tui.session import WorkspaceProbe
from phi.tui.spiral import DEFAULT_SPIRAL, GLYPHS, GoldenSpiral, SpiralTone
from phi.tui.terminal import HistoryStore, KeyKind, KeyReader, LineEditor
from phi.tui.vocab import TUI_CONST, SlashCommand


class _TelemetryBackend(Backend):
    """In-memory backend reporting configurable token and cache telemetry and recording effort."""

    provider = "sim"
    default_model = "fast"

    def __init__(self, usage: Usage) -> None:
        self._usage = usage
        self.efforts: list[Effort] = []

    def complete(
        self,
        messages: tuple[Message, ...],
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> Completion:
        assert messages
        self.efforts.append(effort)
        current = messages[-1].content.rsplit("Current request:", 1)[-1]
        if "STDOUT_ONLY" in current:
            code = "```python\nprint('visible stdout fallback')\ndone(None)\n```"
        elif "WITH_STDOUT" in current:
            code = "```python\nprint('step log line')\ndone('final answer')\n```"
        elif "DELEGATE_TEST" in current:
            code = "```python\nres = delegate('child job')\ndone(f'parent got {res}')\n```"
        elif "DICT_SUMMARY" in current:
            code = (
                "```python\n"
                "done({'task': 'audit', 'did': ['fixed a', {'nested': 'ok'}], "
                "'measured': {'gates': '13/13'}, 'notes': 'line1\\nline2', "
                "'empty_d': {}, 'empty_l': []})\n"
                "```"
            )
        else:
            code = (
                "```python\n"
                'done(f\'turns={len(history) if "history" in dir() else 0} effort='
                + str(effort)
                + "')\n```"
            )
        return Completion(
            text=code,
            model=model or self.default_model,
            usage=self._usage,
        )

    def status(self) -> BackendStatus:
        return BackendStatus(provider=self.provider, kind="test", available=True, detail="sim")

    def auth_status(self) -> AuthStatus:
        return AuthStatus(provider=self.provider, source=AuthSource.LOCAL, available=True)


def test_session_store_persistence_prefix_lookup_and_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SessionStore persists JSON atomically, resolves exact/prefix IDs, and guards errors."""
    custom_dir = tmp_path / "sessions"
    monkeypatch.setenv("PHI_SESSIONS_DIR", str(custom_dir))
    assert SessionStore.default_dir() == custom_dir

    monkeypatch.delenv("PHI_SESSIONS_DIR", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert SessionStore.default_dir() == tmp_path / "state" / "phi" / "sessions"

    store = SessionStore(custom_dir)
    assert store.list_sessions() == []

    s1 = store.create("deepseek:deepseek-chat", Effort.HIGH, 128_000)
    s2 = store.create("agy-cli:default", Effort.LOW, 1_000_000)
    assert len(store.list_sessions()) == 2
    assert store.load(s1.session_id).effort is Effort.HIGH
    assert store.load(s2.session_id.rsplit("-", 1)[-1]).session_id == s2.session_id

    with pytest.raises(PhiError, match="cannot be empty"):
        store.load("  ")
    with pytest.raises(PhiError, match="not found"):
        store.load("nonexistent-id")

    dup_a = custom_dir / "dup-01.json"
    dup_b = custom_dir / "dup-02.json"
    dup_a.write_text(s1.model_dump_json(), encoding="utf-8")
    dup_b.write_text(s2.model_dump_json(), encoding="utf-8")
    with pytest.raises(PhiError, match="ambiguous"):
        store.load("dup-")

    corrupt = custom_dir / "bad.json"
    corrupt.write_text("{broken", encoding="utf-8")
    with pytest.raises(PhiError, match="could not read"):
        store.load("bad")


def test_tui_commands_telemetry_sessions_and_effort_end_to_end(tmp_path: Path) -> None:
    """TuiApp drives prompts, slash commands, effort, sessions, and token/ctx/cache telemetry."""
    backend = _TelemetryBackend(Usage(input_tokens=1_200, output_tokens=300, cached_tokens=600))
    registry = BackendRegistry()
    registry.register(backend)
    store = SessionStore(tmp_path / "sessions")

    script = "\n".join(
        [
            "",
            "/help",
            "/s",
            "/select",
            "/models",
            "/effort",
            "/effort high",
            "/effort invalid-level",
            "first question",
            "second question",
            "/stats",
            "/auth",
            "/sessions",
            "/session new",
            "/model openrouter:deepseek/deepseek-r1",
            "/clear",
            "/bogus",
            "/exit",
        ]
    )
    out = io.StringIO()
    app = TuiApp(
        config=TuiConfig(backend_spec="sim:fast"),
        registry=registry,
        store=store,
        streams=TuiStreams(io.StringIO(script + "\n"), out),
    )
    first_id = app.session.session_id
    assert app.run() == 0

    rendered = out.getvalue()
    assert "cmds" in rendered and "keys" in rendered
    assert "matching commands for /s:" in rendered
    assert "interactive selector requires a TTY" in rendered
    assert "/stats" in rendered
    assert "effort set to high" in rendered
    assert "invalid effort" in rendered
    assert "turns=0 effort=high" in rendered
    assert "turns=1 effort=high" in rendered
    assert "cache hit:" in rendered and "50.0%" in rendered
    assert "3,000 total" in rendered
    assert "switched model to openrouter:deepseek/deepseek-r1" in rendered
    assert "cleared session" in rendered
    assert "unknown command `/bogus`" in rendered
    assert backend.efforts == [Effort.HIGH, Effort.HIGH]

    resumed_out = io.StringIO()
    resumed = TuiApp(
        config=TuiConfig(session_id=first_id),
        registry=registry,
        store=store,
        streams=TuiStreams(io.StringIO(f"/session {first_id}\n"), resumed_out),
    )
    assert resumed.run() == 0
    assert f"resumed session {first_id}" in resumed_out.getvalue()


def test_tui_estimated_context_and_renderer_and_cli_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """TUI estimates context when backend omits usage, formats scales, and launches via `phi`."""
    zero_backend = _TelemetryBackend(Usage())
    registry = BackendRegistry()
    registry.register(zero_backend)
    store = SessionStore(tmp_path / "sessions")

    monkeypatch.setattr(sys, "stdin", io.StringIO("hello\n/stats\n/quit\n"))
    assert main(["tui", "--backend", "sim:fast", "--effort", "low"], registry, store) == 0
    out = capsys.readouterr().out
    assert "ctx: ~" in out
    assert "effort: low" in out

    monkeypatch.setattr(sys, "stdin", io.StringIO("/exit\n"))
    monkeypatch.setenv("PHI_BACKEND", "sim:fast")
    assert main([], registry, store) == 0
    assert "phi" in capsys.readouterr().out

    colored = TuiRenderer(color=True)
    assert colored.format_tokens(500) == "500"
    assert colored.format_tokens(2_500) == "2.5k"
    assert colored.format_tokens(1_500_000) == "1.5M"
    assert colored.meter(0.5) == "[#####-----]"
    assert colored.sessions_table([], "none") == ("(no saved sessions)",)
    assert "\x1b[" in colored.error("boom")


class _FakeTty(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_tui_syntax_and_command_highlighting_and_history_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Highlighter styles commands, args, inline code, headings, and Python fences cleanly."""
    colored = TuiRenderer(color=True)
    hl = colored.highlighter
    valid = ("/model", "/effort", "/stats")

    cmd_styled = hl.highlight_input("/model openrouter:openrouter/auto", valid)
    assert colored.theme.command in cmd_styled
    assert colored.theme.arg in cmd_styled
    assert colored.theme.err in hl.highlight_input("/unknown", valid)
    assert colored.theme.builtin in hl.highlight_input("run `done(1)` now", valid)

    answer = (
        "# Heading\n"
        "Use `invoke` to call sub-agents.\n"
        "```python\n"
        "def f(x):\n"
        "    # comment\n"
        "    return done('ok', 42)\n"
        "```\n"
        "```bash\n"
        "echo hi\n"
        "```\n"
        "```python\n"
        "def broken(:\n"
        "    'unterminated"
    )
    py_styled = hl.highlight_python("def f(x):\n    # comment\n    return done('ok', 42)\n")
    assert colored.theme.keyword in py_styled
    assert colored.theme.comment in py_styled
    assert colored.theme.string in py_styled
    assert colored.theme.number in py_styled
    assert colored.theme.builtin in py_styled
    assert colored.theme.builtin in hl.highlight_python("def broken(:\n    'unterminated")

    # Pin moved (2026-12-10): Markdown answers render via Rich Markdown (`code_theme="ansi_dark"`).
    highlighted = colored.answer(answer)
    plain_hl = re.sub(r"\x1b\[[0-9;]*m", "", highlighted)
    assert colored.theme.accent in highlighted
    assert "\x1b[" in highlighted
    assert "Heading" in plain_hl and "echo hi" in plain_hl

    plain = TuiRenderer(color=False)
    assert "\x1b[" not in plain.answer(answer)
    assert "\x1b[" not in plain.highlighter.highlight_input("/model x", valid)

    hist_file = tmp_path / "hist.txt"
    monkeypatch.setenv("PHI_HISTORY_FILE", str(hist_file))
    assert HistoryStore.default_path() == hist_file
    monkeypatch.delenv("PHI_HISTORY_FILE", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    assert HistoryStore.default_path() == tmp_path / "xdg" / "phi" / "history"

    hs = HistoryStore(hist_file)
    assert hs.load() == []
    hs.save(["/stats", "", "/help"])
    assert hs.load() == ["/stats", "/help"]


def test_tui_interactive_autocomplete_history_and_pickers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Interactive TTY supports live prefix completion, Up/Down history, editing, and pickers."""
    registry = BackendRegistry()
    registry.register(_TelemetryBackend(Usage()))
    store = SessionStore(tmp_path / "sessions")
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("PHI_HISTORY_FILE", raising=False)

    openrouter_idx = registry.providers().index("openrouter")
    sim_idx = registry.providers().index("sim")
    down_to_openrouter = "\x1b[B" * ((openrouter_idx - sim_idx) % len(registry.providers()))

    keys = "".join(
        [
            # 1) Type /st + Tab -> /stats + Enter
            "/st\t\r",
            # 2) Type /s + Tab + Tab + Tab -> cycles /select -> /swarm -> /session + Ctrl-C cancel
            "/s\t\t\t\x03",
            # 3) Argument completion: /effort h + Tab -> /effort high + Enter
            "/effort h\t\r",
            # 4) Argument completion: /model open + Tab -> common prefix /model openrouter: + Ctrl-U
            "/model open\t\x15",
            # 5) Line + word editing: Ctrl+Left/Right, Alt+D, Ctrl+K, Ctrl+W, Home/End, Up/Down
            "one two three\x1b[1;5D\x1b[1;5D\x1b[1;5C\x1b[3;5~\x0b\x17\x15",
            "ab\x1b[D\x1b[C\x01\x05\x7f\x1b[D\x1b[3~\x17",
            # Up twice recalls /stats, Down once returns to /effort high, Enter runs it
            "\x1b[A\x1b[A\x1b[B\r",
            # 6) /session n + Tab -> /session new + Enter
            "/session n\t\r",
            # 7) Interactive /select: provider(openrouter) -> model(1st: minimax-m4) -> effort(max)
            "/select\r",
            down_to_openrouter + "\r",
            "\r",
            "jj\r",
            # 8) Interactive /model -> cursor starts at index 0; Up once -> custom model
            "/model\r",
            "\r",
            "\x1b[A\r",
            "minimax/minimax-m4\r",
            # 9) Interactive /effort -> move up (k) from max to xhigh -> Enter
            "/effort\r",
            "k\r",
            # 10) /keys shortcut help + Cancel pickers with q / Esc
            "/keys\r",
            "/select\r",
            "q",
            "/effort\r",
            "\x1b",
            # 11) Empty Ctrl-D exits cleanly
            "\x04",
        ]
    )
    fake_in = _FakeTty(keys)
    fake_out = _FakeTty()
    app = TuiApp(
        config=TuiConfig(backend_spec="sim:fast"),
        registry=registry,
        store=store,
        streams=TuiStreams(fake_in, fake_out),
    )
    assert app.run() == 0

    output = fake_out.getvalue()
    assert "Select provider" in output
    assert "Select model (openrouter)" in output
    assert "Select reasoning effort" in output
    assert "selected openrouter:minimax/minimax-m4 (effort: max" in output
    assert "switched model to openrouter:minimax/minimax-m4" in output
    assert "effort set to xhigh" in output
    assert "Ctrl+← / Ctrl+→" in output
    assert "selection cancelled" in output
    assert app.session.backend_spec == "openrouter:minimax/minimax-m4"
    assert app.session.effort is Effort.XHIGH
    assert "/stats" in app.history_store.load()


def test_tui_file_tree_completion_output_visibility_activity_and_delegations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TUI completes `@folder/file`, shows REPL stdout + activity, and explores delegations."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "notes.md").write_text("hello", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("ref", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    completer = FileTreeCompleter(tmp_path)
    root_items = completer.complete("check @d", 8)
    assert [item.label for item in root_items] == ["@docs/"]
    nested = completer.complete("check @docs/n", 13)
    assert [item.label for item in nested] == ["@docs/notes.md"]
    assert completer.referenced_files("read @docs/notes.md now") == ["docs/notes.md"]

    registry = BackendRegistry()
    registry.register(_TelemetryBackend(Usage(input_tokens=10, output_tokens=5)))
    store = SessionStore(tmp_path / "sessions")

    script = "\n".join(
        [
            "STDOUT_ONLY @docs/notes.md",
            "WITH_STDOUT",
            "DELEGATE_TEST",
            "DICT_SUMMARY",
            "/delegate sub alpha",
            "/swarm part one ; part two",
            "/delegations",
            "/delegations 1",
            "/exit",
        ]
    )
    out = io.StringIO()
    app = TuiApp(
        config=TuiConfig(backend_spec="sim:fast"),
        registry=registry,
        store=store,
        streams=TuiStreams(io.StringIO(script + "\n"), out),
    )
    assert app.run() == 0

    rendered = out.getvalue()
    assert "visible stdout fallback" in rendered
    assert "step log line" in rendered and "final answer" in rendered
    assert "task: audit" in rendered and "  - fixed a" in rendered
    assert "  gates: 13/13" in rendered
    assert "{'task':" not in rendered
    assert "delegated run(s) recorded" in rendered
    assert "↳ delegation" in rendered
    assert len(app.session.delegations) == 4

    assert "a: 1" in TuiRenderer.format_value('{"a": 1, "items": ["x"]}')
    assert TuiRenderer.format_value("{not json") == "{not json"
    clipped_out = TuiRenderer(color=True).repl_output("\n".join(f"L{i}" for i in range(20)))
    assert "8 earlier line(s) omitted" in clipped_out
    styled_summary = TuiRenderer(color=True).answer("task: demo\ndid:\n  - item one")
    assert "\x1b[" in styled_summary
    assert "task: demo" in styled_summary and "item one" in styled_summary

    # Interactive exploration of saved delegations via arrow-key picker + ActivityHook animation
    tty_in = _FakeTty("/delegations\r\r\x04")
    tty_out = _FakeTty()
    resumed = TuiApp(
        config=TuiConfig(session_id=app.session.session_id),
        registry=registry,
        store=store,
        streams=TuiStreams(tty_in, tty_out),
    )
    assert resumed.run() == 0
    assert "Explore delegated session" in tty_out.getvalue()

    spin_out = _FakeTty()
    hook = ActivityHook(spin_out, TuiRenderer(color=True))
    hook.start()
    hook.stop()
    assert spin_out.getvalue() is not None


class _MultiStepBackend(Backend):
    """Backend requiring 3 turns so turn-limit continuation and graceful pause can be proven."""

    provider = "stepper"
    default_model = "v1"

    def __init__(self) -> None:
        self.calls = 0

    def complete(
        self,
        messages: tuple[Message, ...],
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> Completion:
        _ = (messages, effort)
        self.calls += 1
        if self.calls == 1:
            code = "```python\nval = 20\nprint('step 1 ready')\n```"
        elif self.calls == 2:
            code = "```python\nval += 1\nprint('step 2 ready')\n```"
        else:
            code = "```python\ndone(f'completed:{val * 2}')\n```"
        return Completion(
            text=code,
            model=model or self.default_model,
            usage=Usage(input_tokens=100, output_tokens=20, cached_tokens=50),
        )

    def status(self) -> BackendStatus:
        return BackendStatus(provider=self.provider, kind="test", available=True, detail="step")

    def auth_status(self) -> AuthStatus:
        return AuthStatus(provider=self.provider, source=AuthSource.LOCAL, available=True)


def test_tui_flight_panel_turns_continuation_and_graceful_pause(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FlightPanel pins the bottom row via DECSTBM and TUI continues or pauses without data loss."""
    monkeypatch.delenv("NO_COLOR", raising=False)
    store = SessionStore(tmp_path / "sessions")
    registry = BackendRegistry()
    stepper = _MultiStepBackend()
    registry.register(stepper)

    # 1) Interactive TTY: hit max_turns=2 -> press Enter on picker to continue (+2) -> completes!
    tty_in = _FakeTty(
        "/turns 2\r/timeout 600\r/timeout\r/timeout 0\r/timeout nope\rgo\r\r/turns\r/turns bad\r\x04"
    )
    tty_out = _FakeTty()
    app = TuiApp(
        config=TuiConfig(backend_spec="stepper:v1", max_turns=2),
        registry=registry,
        store=store,
        streams=TuiStreams(tty_in, tty_out),
    )
    assert app.run() == 0
    rendered = tty_out.getvalue()
    assert "\x1b[1;" in rendered and "\x1b[r" in rendered
    assert "Reached 2 turns without done()" in rendered
    assert "completed:42" in rendered
    assert "max turns per prompt set to 2" in rendered
    assert "per-turn REPL timeout set to 600s" in rendered
    assert "invalid timeout" in rendered
    assert "invalid turn limit" in rendered
    assert app.timeout_seconds == 600.0
    assert app.session.stats.total_tokens == 360

    # 1b) Mid-run error still preserves accumulated tokens on session + flight panel
    err_reg = BackendRegistry()

    class _FailAfterOne(Backend):
        provider = "flaky"
        default_model = "v1"

        def __init__(self) -> None:
            self.n = 0

        def complete(
            self,
            messages: tuple[Message, ...],
            model: str = "",
            effort: Effort = Effort.MEDIUM,
        ) -> Completion:
            _ = (messages, model, effort)
            self.n += 1
            if self.n == 1:
                return Completion(
                    text="```python\nx = 1\n```",
                    model="v1",
                    usage=Usage(input_tokens=80, output_tokens=20, cached_tokens=40),
                )
            raise PhiError("network hiccup")

        def status(self) -> BackendStatus:
            return BackendStatus(provider="flaky", kind="test", available=True, detail="flaky")

        def auth_status(self) -> AuthStatus:
            return AuthStatus(provider="flaky", source=AuthSource.LOCAL, available=True)

    err_reg.register(_FailAfterOne())
    flaky_out = io.StringIO()
    flaky_app = TuiApp(
        config=TuiConfig(backend_spec="flaky:v1", max_turns=4),
        registry=err_reg,
        store=store,
        streams=TuiStreams(io.StringIO("try it\n/exit\n"), flaky_out),
    )
    assert flaky_app.run() == 0
    assert "network hiccup" in flaky_out.getvalue()
    assert flaky_app.session.stats.total_tokens == 100
    assert flaky_app.session.stats.cached_tokens == 40

    # 2) Non-TTY hitting max_turns=1 pauses gracefully, keeping stdout and token accounting
    stepper2 = _MultiStepBackend()
    registry.register(stepper2)
    out2 = io.StringIO()
    paused_app = TuiApp(
        config=TuiConfig(backend_spec="stepper:v1", max_turns=1),
        registry=registry,
        store=store,
        streams=TuiStreams(io.StringIO("run slow\n/exit\n"), out2),
    )
    assert paused_app.run() == 0
    paused_out = out2.getvalue()
    assert "step 1 ready" in paused_out
    assert "paused (" in paused_out
    assert paused_app.session.stats.total_tokens == 120

    # 3) FlightPanel resize (real SIGWINCH) + live update + dir/git branch display
    repo_dir = tmp_path / "demo_repo"
    (repo_dir / ".git").mkdir(parents=True)
    (repo_dir / ".git" / "HEAD").write_text("ref: refs/heads/feat/flight\n", encoding="utf-8")
    sub_dir = repo_dir / "nested"
    sub_dir.mkdir()
    assert FlightPanel.workspace_label(sub_dir) == "nested (feat/flight)"

    (repo_dir / ".git" / "HEAD").write_text("abcdef1234567890\n", encoding="utf-8")
    assert FlightPanel.workspace_label(repo_dir) == "demo_repo (abcdef1)"

    wt_meta = tmp_path / "wt_meta"
    wt_meta.mkdir()
    (wt_meta / "HEAD").write_text("ref: refs/heads/wt-branch\n", encoding="utf-8")
    wt_dir = tmp_path / "wt_checkout"
    wt_dir.mkdir()
    (wt_dir / ".git").write_text(f"gitdir: {wt_meta}\n", encoding="utf-8")
    assert FlightPanel.workspace_label(wt_dir) == "wt_checkout (wt-branch)"

    plain_dir = tmp_path / "no_git_here"
    plain_dir.mkdir()
    assert FlightPanel.workspace_label(plain_dir) == "no_git_here"

    monkeypatch.chdir(sub_dir)
    (repo_dir / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    panel_out = _FakeTty()
    panel = FlightPanel(panel_out, TuiRenderer(color=True))
    panel.open(app.session)
    assert panel.active is True
    panel.set_live(LiveMetrics(activity="⠋ ◈ thinking t1", usage=Usage(input_tokens=50)))
    panel.refresh()
    signal.raise_signal(signal.SIGWINCH)
    assert panel.active is True
    panel.close()
    assert panel.active is False
    panel_text = panel_out.getvalue()
    assert "thinking t1" in panel_text
    assert "nested (main)" in panel_text


def test_session_last_alias_tail_navigator_and_interrupt_hotkeys(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`last`/`prev` aliases, resumed session tail, `/nav`, and interrupt hotkeys work end-to-end."""
    store = SessionStore(tmp_path / "sessions")
    with pytest.raises(PhiError, match="no saved sessions"):
        store.load("last")

    registry = BackendRegistry()
    registry.register(_TelemetryBackend(Usage(input_tokens=25, output_tokens=15)))

    # Seed two sessions with exchanges + delegation so `last`, tail, and `/nav` have real content
    out1 = io.StringIO()
    first_app = TuiApp(
        config=TuiConfig(backend_spec="sim:fast"),
        registry=registry,
        store=store,
        streams=TuiStreams(
            io.StringIO("first prompt\nDELEGATE_TEST\nDICT_SUMMARY\n/exit\n"),
            out1,
        ),
    )
    assert first_app.run() == 0
    first_id = first_app.session.session_id

    # `phi tui --last` resumes the latest session and displays its tail at launch
    monkeypatch.setattr(
        sys,
        "stdin",
        io.StringIO("/tail 2\n/tail bad\n/nav\n/nav sessions\n/nav delegations\n/exit\n"),
    )
    assert main(["tui", "--last"], registry=registry, session_store=store) == 0
    cli_out = capsys.readouterr().out
    assert f"session {first_id}" in cli_out
    assert "first prompt" in cli_out or "DICT_SUMMARY" in cli_out
    assert "invalid tail count" in cli_out
    assert "● active" in cli_out

    # Start a new session, then `/session last` switches straight back to first_id with tail!
    out2 = io.StringIO()
    second_app = TuiApp(
        config=TuiConfig(backend_spec="sim:fast"),
        registry=registry,
        store=store,
        streams=TuiStreams(io.StringIO("/session last\n/session 1\n/exit\n"), out2),
    )
    assert second_app.run() == 0
    assert f"resumed session {first_id}" in out2.getvalue()
    assert "task: audit" in out2.getvalue()

    # Interactive TTY `/nav` picks delegated child (index 1), then `/nav` picks other session, then `/session`
    nav_in = _FakeTty("/nav\r\x1b[B\r/nav\r\x1b[B\x1b[B\r/session\r\r\x04")
    nav_out = _FakeTty()
    nav_app = TuiApp(
        config=TuiConfig(session_id=first_id),
        registry=registry,
        store=store,
        streams=TuiStreams(nav_in, nav_out),
    )
    assert nav_app.run() == 0
    nav_text = nav_out.getvalue()
    assert "Agent & Session Navigator" in nav_text
    assert "↳ delegation" in nav_text
    assert "Select session to resume" in nav_text

    # InterruptWatcher hotkey escalation across pause, resume, cancel children, stop, emergency kill
    ctrl = InterruptController()
    watcher = InterruptWatcher(io.StringIO(), ctrl)
    assert "paused" in watcher.handle_byte("\x10")
    assert ctrl.level is InterruptLevel.PAUSE
    assert "resumed" in watcher.handle_byte("r")
    assert ctrl.level is InterruptLevel.NONE
    assert "paused" in watcher.handle_byte("\x1b")
    assert "resumed" in watcher.handle_byte("\x10")
    assert "delegated" in watcher.handle_byte("\x18")
    assert ctrl.level is InterruptLevel.CANCEL_CHILDREN
    assert "stopping turn" in watcher.handle_byte("\x03")
    assert ctrl.level is InterruptLevel.STOP_TURN
    assert "emergency kill" in watcher.handle_byte("\x03")
    assert ctrl.level is InterruptLevel.EMERGENCY_KILL
    ctrl2 = InterruptController()
    assert "emergency kill" in InterruptWatcher(io.StringIO(), ctrl2).handle_byte("\x1c")
    assert ctrl2.level is InterruptLevel.EMERGENCY_KILL

    # Real Linux PTY test for live InterruptWatcher thread (focus/scroll/arrow sequences ignored!)
    master, slave = os.openpty()
    try:
        slave_in = os.fdopen(slave, "r", encoding="utf-8", closefd=False)
        notices: list[str] = []
        live_ctrl = InterruptController()
        live_watcher = InterruptWatcher(
            slave_in, live_ctrl, WatcherCallbacks(on_notice=notices.append)
        )
        live_watcher.start()
        try:
            # Focus-in, focus-out, arrow-up, and mouse scroll must NOT trigger phantom pauses
            os.write(master, b"\x1b[I\x1b[O\x1b[A\x1b[<64;10;10M")
            time.sleep(0.15)
            assert live_ctrl.level is InterruptLevel.NONE
            assert notices == []

            os.write(master, b"\x10")
            deadline = time.monotonic() + 1.5
            while live_ctrl.level is not InterruptLevel.PAUSE and time.monotonic() < deadline:
                time.sleep(0.02)
            assert live_ctrl.level is InterruptLevel.PAUSE
            os.write(master, b"\x03")
            deadline = time.monotonic() + 1.5
            while live_ctrl.level is not InterruptLevel.STOP_TURN and time.monotonic() < deadline:
                time.sleep(0.02)
            assert live_ctrl.level is InterruptLevel.STOP_TURN
            # Pause hotkey after STOP_TURN must be a no-op
            assert live_watcher.handle_byte("\x10") == ""
        finally:
            live_watcher.stop()
            slave_in.close()
        assert len(notices) >= 2
    finally:
        os.close(master)
        os.close(slave)


def test_kv_prefix_cache_invariants_across_prompts_resume_children_and_compact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Static anchor prefix and append-only messages stay byte-identical across prompts & resume."""
    (tmp_path / "AGENTS.md").write_text("# agents contract\nrule one\n", encoding="utf-8")
    (tmp_path / "objective.md").write_text("# objective\nwin\n", encoding="utf-8")
    (tmp_path / "now.md").write_text(
        "volatile state should never enter static prefix", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)

    prefix = WorkspaceContext(tmp_path).render_prefix()
    assert "AGENTS.md" in prefix and "objective.md" in prefix
    assert "volatile state" not in prefix

    repo_prefix = WorkspaceContext(Path(__file__).resolve().parents[1]).render_prefix()
    for anchor in ANCHOR_FILES:
        assert f"=== {anchor} ===" in repo_prefix

    monkeypatch.setenv("PHI_NO_ANCHOR_CACHE", "1")
    assert WorkspaceContext(tmp_path).render_prefix() == ""
    monkeypatch.delenv("PHI_NO_ANCHOR_CACHE", raising=False)

    seen: list[tuple[Message, ...]] = []

    class _PrefixProbeBackend(Backend):
        provider = "probe"
        default_model = "v1"

        def complete(
            self,
            messages: tuple[Message, ...],
            model: str = "",
            effort: Effort = Effort.MEDIUM,
        ) -> Completion:
            _ = effort
            seen.append(messages)
            last = messages[-1].content
            if "SPAWN_CHILD" in last:
                code = "```python\nr = delegate('CHILD_WORK')\ndone(f'got:{r}')\n```"
            else:
                code = f"```python\ndone('ok-{len(seen)}')\n```"
            return Completion(
                text=code,
                model=model or self.default_model,
                usage=Usage(input_tokens=1_000, output_tokens=50, cached_tokens=980),
            )

        def status(self) -> BackendStatus:
            return BackendStatus(provider="probe", kind="test", available=True, detail="probe")

        def auth_status(self) -> AuthStatus:
            return AuthStatus(provider="probe", source=AuthSource.LOCAL, available=True)

    registry = BackendRegistry()
    registry.register(_PrefixProbeBackend())
    store = SessionStore(tmp_path / "sessions")

    out1 = io.StringIO()
    app1 = TuiApp(
        config=TuiConfig(backend_spec="probe:v1"),
        registry=registry,
        store=store,
        streams=TuiStreams(io.StringIO("SPAWN_CHILD\nsecond prompt\n/stats\n/exit\n"), out1),
    )
    assert app1.run() == 0
    assert "98.0% last turn" in out1.getvalue()
    assert "append-only message(s)" in out1.getvalue()

    # seen[0] = Ex1 parent, seen[1] = Ex1 child, seen[2] = Ex2 parent
    assert seen[1][0] == seen[0][0]
    assert "AGENTS.md" in seen[0][0].content
    assert seen[2][: len(seen[0])] == seen[0]
    assert len(seen[2]) == len(seen[0]) + 2

    # Resume saved session and send a 3rd prompt: prefix MUST remain byte-identical!
    out2 = io.StringIO()
    app2 = TuiApp(
        config=TuiConfig(session_id="last"),
        registry=registry,
        store=store,
        streams=TuiStreams(io.StringIO("third prompt\n/compact\nfourth prompt\n/exit\n"), out2),
    )
    assert app2.run() == 0
    assert "compacted message prefix" in out2.getvalue()

    # seen[3] = Ex3 after resume (extends seen[2] verbatim!), seen[4] = Ex4 after /compact (fresh)
    assert seen[3][: len(seen[2])] == seen[2]
    assert len(seen[4]) == 2
    assert seen[4][0] == seen[0][0]
    assert "Conversation so far:" in seen[4][1].content


def test_tui_auto_compacts_oversized_message_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A prefix above its context-window budget is dropped to exchange summaries."""
    from phi.tui import app as app_module

    monkeypatch.setattr(app_module, "PREFIX_COMPACT_RATIO", 0.0005)
    seen: list[int] = []

    class _BigBackend(Backend):
        provider = "big"
        default_model = "v1"

        def complete(
            self,
            messages: tuple[Message, ...],
            model: str = "",
            effort: Effort = Effort.MEDIUM,
        ) -> Completion:
            _ = effort
            seen.append(sum(len(m.content) for m in messages))
            return Completion(
                text="```python\ndone('x' * 400)\n```",
                model=model or self.default_model,
                usage=Usage(input_tokens=10, output_tokens=10, cached_tokens=0),
            )

        def status(self) -> BackendStatus:
            return BackendStatus(provider="big", kind="test", available=True, detail="big")

        def auth_status(self) -> AuthStatus:
            return AuthStatus(provider="big", source=AuthSource.LOCAL, available=True)

    registry = BackendRegistry()
    registry.register(_BigBackend())
    store = SessionStore(tmp_path / "sessions")
    out = io.StringIO()
    app = TuiApp(
        config=TuiConfig(backend_spec="big:v1"),
        registry=registry,
        store=store,
        streams=TuiStreams(io.StringIO("first\nsecond\n/exit\n"), out),
    )
    assert app.run() == 0
    assert "auto-compacted message prefix" in out.getvalue()
    assert app.session.messages == []
    assert len(app.session.exchanges) == 2
    assert len(seen) == 2 and seen[1] < seen[0] + 2_000


def test_enriched_session_metadata_live_refresh_title_and_search(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sessions track latest descriptive title, pwd, branch, status, files, and search by them."""
    repo = tmp_path / "alpha_repo"
    (repo / ".git").mkdir(parents=True)
    (repo / ".git" / "HEAD").write_text("ref: refs/heads/feat/alpha\n", encoding="utf-8")
    (repo / "notes.md").write_text("hello", encoding="utf-8")
    monkeypatch.chdir(repo)

    registry = BackendRegistry()
    registry.register(_TelemetryBackend(Usage(input_tokens=50, output_tokens=20)))
    store = SessionStore(tmp_path / "sessions")

    out = io.StringIO()
    app = TuiApp(
        config=TuiConfig(backend_spec="sim:fast"),
        registry=registry,
        store=store,
        streams=TuiStreams(
            io.StringIO("take the latest prompt DICT_SUMMARY @notes.md\n/stats\n/exit\n"),
            out,
        ),
    )
    assert app.run() == 0
    assert app.session.pwd == str(repo.resolve())
    assert app.session.branch == "feat/alpha"
    assert app.session.title == "audit"
    assert app.session.status == "ok"
    assert "notes.md" in app.session.files_touched
    stats_out = out.getvalue()
    assert "title:" in stats_out and "audit" in stats_out
    assert "workspace:" in stats_out and "feat/alpha" in stats_out
    assert "files:" in stats_out and "notes.md" in stats_out

    # Switch branch mid-session, pin custom /title, and verify latest branch updates without losing pin
    (repo / ".git" / "HEAD").write_text("ref: refs/heads/release/v2\n", encoding="utf-8")
    out2 = io.StringIO()
    app2 = TuiApp(
        config=TuiConfig(session_id="last"),
        registry=registry,
        store=store,
        streams=TuiStreams(
            io.StringIO("/title\n/title Pinned Release Audit\nWITH_STDOUT\n/sessions\n/exit\n"),
            out2,
        ),
    )
    assert app2.run() == 0
    assert app2.session.branch == "release/v2"
    assert app2.session.title == "Pinned Release Audit"
    assert app2.session.title_pinned is True
    assert "alpha_repo (release/v2)" in out2.getvalue()
    assert "Pinned Release Audit" in out2.getvalue()

    # Search by title, branch, dir, and referenced file
    assert store.load("Pinned Release").session_id == app.session.session_id
    assert store.load("release/v2").session_id == app.session.session_id
    assert store.load("notes.md").session_id == app.session.session_id
    assert any("Pinned Release" in item.description for item in app2.router.suggest("/session pin"))

    # Ambiguous metadata query raises clear error
    store.create("sim:fast")
    with pytest.raises(PhiError, match="ambiguous"):
        store.load("alpha_repo")

    assert TuiRenderer.format_age("") == "-"
    assert TuiRenderer.format_age("not-a-date") == "-"
    assert TuiRenderer.format_age("2020-01-01T00:00:00+00:00").endswith("d")


def test_markdown_renderer_and_zoomable_hierarchical_observability(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MarkdownRenderer formats headings/tables/lists/fences, and `/zoom` + `/trace` zoom live."""
    md = (
        "# Title\n"
        "## Section\n"
        "### Sub\n"
        "Text with **bold**, *italic*, `code`, and [phi](https://example.com).\n"
        "> quoted note\n"
        "---\n"
        "- [x] done item\n"
        "- [ ] todo item\n"
        "- plain bullet\n"
        "1. first step\n"
        "| col | val |\n"
        "| --- | --- |\n"
        "| a   | 1   |\n"
        "```python\n"
        "done(1 + 2)\n"
        "```\n"
    )
    # Pin moved (2026-12-10): MarkdownRenderer now delegates to Rich Markdown instead of hand-rolled regexes.
    rendered_md = MarkdownRenderer(color=True, width=80).render(md)
    stripped_md = re.sub(r"\x1b\[[0-9;]*m", "", rendered_md)
    assert "Title" in stripped_md and "Section" in stripped_md
    assert "✓" in stripped_md and "☐" in stripped_md and "•" in stripped_md
    assert "quoted note" in stripped_md and "col" in stripped_md and "done(1 + 2)" in stripped_md
    assert "**bold**" not in stripped_md and "\x1b[" in rendered_md
    assert "\x1b[" not in MarkdownRenderer(color=False).render(md)

    assert TraceZoom.parse("0") is TraceZoom.COMPACT
    assert TraceZoom.parse("verbose") is TraceZoom.VERBOSE
    assert TraceZoom.COMPACT.next_level() is TraceZoom.NORMAL
    with pytest.raises(PhiError, match="invalid zoom"):
        TraceZoom.parse("mega")

    monkeypatch.delenv("NO_COLOR", raising=False)

    class _VerifyBackend(Backend):
        provider = "verify"
        default_model = "v1"

        def __init__(self) -> None:
            self.n = 0

        def complete(
            self,
            messages: tuple[Message, ...],
            model: str = "",
            effort: Effort = Effort.MEDIUM,
        ) -> Completion:
            _ = effort
            self.n += 1
            if "CHILD_STEP" in messages[-1].content:
                code = "```python\nprint('ok 4 passed')\ndone('child-verified')\n```"
            elif self.n == 1:
                code = "```python\n1 / 0\n```"
            else:
                code = (
                    "```python\n"
                    "print('13/13 green · 42 passed')\n"
                    "sub = delegate('CHILD_STEP')\n"
                    "done(f'## Verified\\n- [x] {sub}')\n"
                    "```"
                )
            return Completion(
                text=code,
                model=model or self.default_model,
                usage=Usage(input_tokens=400, output_tokens=60, cached_tokens=360),
            )

        def status(self) -> BackendStatus:
            return BackendStatus(provider="verify", kind="test", available=True, detail="v")

        def auth_status(self) -> AuthStatus:
            return AuthStatus(provider="verify", source=AuthSource.LOCAL, available=True)

    registry = BackendRegistry()
    registry.register(_VerifyBackend())
    store = SessionStore(tmp_path / "sessions")

    # Drive TTY session across compact/verbose live zoom + interactive /trace + /zoom picker
    tty_in = _FakeTty(
        "/trace\r/zoom verbose\rrun check\r/trace\r\x1b[B\r/trace\r\x1b[B\x1b[B\x1b[B\r/zoom\r\r\x04"
    )
    tty_out = _FakeTty()
    app = TuiApp(
        config=TuiConfig(backend_spec="verify:v1"),
        registry=registry,
        store=store,
        streams=TuiStreams(tty_in, tty_out),
    )
    assert app.run() == 0
    out_text = tty_out.getvalue()
    assert "no execution trace yet" in out_text
    assert "live zoom set to verbose" in out_text
    assert "ZeroDivisionError" in out_text
    assert "13/13 green" in out_text
    assert "┌─ ↳ d1" in out_text and "└─ ✓ d1" in out_text
    assert "Execution Trace" in out_text
    assert "Select live observability zoom" in out_text
    assert len(app.session.exchanges[-1].steps) == 2

    # Non-TTY `/trace` overview + `/trace 1` zoomed turn + Ctrl+O live zoom hotkey
    pipe_out = io.StringIO()
    pipe_app = TuiApp(
        config=TuiConfig(session_id=app.session.session_id),
        registry=registry,
        store=store,
        streams=TuiStreams(io.StringIO("/trace\n/trace 1\n/trace 99\n/zoom\n/exit\n"), pipe_out),
    )
    assert pipe_app.run() == 0
    piped = pipe_out.getvalue()
    assert "▼ run check" in piped and "turn 1" in piped
    assert "turn `99` not found" in piped
    assert any(item.label == "verbose" for item in pipe_app.router.suggest("/zoom v"))

    ctrl = InterruptController()
    hook = ActivityHook(_FakeTty(), TuiRenderer(color=True), controller=ctrl)
    watcher = InterruptWatcher(
        io.StringIO(), ctrl, WatcherCallbacks(on_zoom=lambda: f"zoom:{hook.cycle_zoom()}")
    )
    assert watcher.handle_byte("\x0f") == "zoom:verbose"
    assert watcher.handle_byte("\x0f") == "zoom:compact"

    # Regression: live trace skips leading imports and does not latch onto prose/filenames like `errors.py`.
    assert (
        TuiRenderer.code_preview("import os\nfrom pathlib import Path\nprint(Path.cwd())\n")
        == "print(Path.cwd())"
    )
    noise_out = _FakeTty()
    noise_hook = ActivityHook(noise_out, TuiRenderer(color=False))
    noise_hook.on_event(
        StepEvent(
            EventKind.EXEC_EXIT,
            0,
            1,
            "inspect",
            code="import subprocess\nprint('ls')\n",
            stdout="README.md\nsrc/\ncli/\nerrors.py\nturned five gates red on a green tree\n",
        )
    )
    rendered_noise = noise_out.getvalue()
    assert "print('ls')" in rendered_noise
    assert "README.md" in rendered_noise
    assert "errors.py" not in rendered_noise

    # Protocol nudges (DSML markup, empty code) render as dim note, not as a red ✗ failure.
    nudge_out = _FakeTty()
    nudge_hook = ActivityHook(nudge_out, TuiRenderer(color=False))
    nudge_hook.on_event(
        StepEvent(
            EventKind.EXEC_EXIT,
            0,
            3,
            "nudge",
            code="",
            error="DSML/XML tool-call markup is not supported in phi.",
            protocol_error=True,
        )
    )
    nudge_text = nudge_out.getvalue()
    # Normal zoom: the step line names the slip (`no python`) without a red ✗ or an error dump.
    assert "DSML/XML tool-call markup" not in nudge_text
    assert "✗" not in nudge_text
    # Verbose zoom still shows the full nudge text for diagnosis, styled as a dim note.
    verbose_out = _FakeTty()
    verbose_hook = ActivityHook(verbose_out, TuiRenderer(color=False))
    verbose_hook.zoom = TraceZoom.VERBOSE
    verbose_hook.on_event(
        StepEvent(
            EventKind.EXEC_EXIT,
            0,
            3,
            "nudge",
            code="",
            error="DSML/XML tool-call markup is not supported in phi.",
            protocol_error=True,
        )
    )
    verbose_text = verbose_out.getvalue()
    assert "DSML/XML tool-call markup" in verbose_text
    assert "✗" not in verbose_text


def test_key_reader_over_real_pty_decodes_arrows_escape_and_utf8() -> None:
    """KeyReader configures real TTY termios, restores it, and decodes ANSI + UTF-8 bytes."""
    master_fd, slave_fd = os.openpty()
    try:
        slave_stream = os.fdopen(slave_fd, "r", encoding="utf-8", closefd=False)
        try:
            with KeyReader(slave_stream) as reader:
                os.write(master_fd, b"\x1b[A\x1b[B\x1b[3~\x1b")
                assert reader.read_key().kind is KeyKind.UP
                assert reader.read_key().kind is KeyKind.DOWN
                assert reader.read_key().kind is KeyKind.DELETE
                assert reader.read_key().kind is KeyKind.ESC

                os.write(master_fd, "é€😀".encode())
                assert reader.read_key().text == "é"
                assert reader.read_key().text == "€"
                assert reader.read_key().text == "😀"

                paste = "line one\nline two\n" + "β" * 80
                os.write(master_fd, b"\x1b[200~" + paste.encode() + b"\x1b[201~\x1b[A")
                pasted = reader.read_key()
                assert pasted.kind is KeyKind.PASTE
                assert pasted.text == paste
                assert reader.read_key().kind is KeyKind.UP
        finally:
            slave_stream.close()
    finally:
        os.close(master_fd)
        os.close(slave_fd)


def test_key_reader_bracketed_paste_and_line_editor_real_pty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bracketed paste and burst typing render once, normalize newlines, and submit cleanly."""
    monkeypatch.setattr(
        shutil, "get_terminal_size", lambda _fallback=(100, 24): os.terminal_size((80, 24))
    )
    editor = LineEditor(TuiRenderer(color=False))
    master, slave = os.openpty()
    try:
        slave_stream = os.fdopen(slave, "r", encoding="utf-8", closefd=False)
        try:
            out = io.StringIO()
            payload = "pasted line one\nsecond line two"
            os.write(master, b"\x1b[200~" + payload.encode() + b"\x1b[201~\r")
            line = editor.read_line(KeyReader(slave_stream), out, [])
            assert line == "pasted line one second line two"
            rendered = out.getvalue()
            assert rendered.count("\r\x1b[2K") == 3
            assert "\x1b[?2004h" in rendered and "\x1b[?2004l" in rendered

            burst_out = io.StringIO()
            os.write(master, b"abc" + b"def" * 40 + b"\r")
            burst = editor.read_line(KeyReader(slave_stream), burst_out, [])
            assert burst == "abc" + "def" * 40
            assert burst_out.getvalue().count("\r\x1b[2K") <= 4
        finally:
            slave_stream.close()
    finally:
        os.close(master)
        os.close(slave)


def test_tui_bracketed_paste_submits_one_prompt_without_per_char_redraw(tmp_path: Path) -> None:
    """A bracketed paste through TuiApp is inserted as one text event and submitted intact."""
    registry = BackendRegistry()
    registry.register(_TelemetryBackend(Usage(input_tokens=10, output_tokens=5)))
    store = SessionStore(tmp_path / "sessions")
    pasted = "pasted prompt one\nsecond line with `code` and @mention"
    out = _FakeTty()
    app = TuiApp(
        config=TuiConfig(backend_spec="sim:fast"),
        registry=registry,
        store=store,
        streams=TuiStreams(_FakeTty(f"\x1b[200~{pasted}\x1b[201~\r\x04"), out),
    )
    assert app.run() == 0
    assert app.session.exchanges[-1].prompt == pasted.replace("\n", " ")
    rendered = out.getvalue()
    assert rendered.count("\r\x1b[2K") <= 8


def test_session_picker_scrolls_long_lists_above_and_below_fold(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`/session` windows long lists, scrolls smoothly across the fold, and keeps the panel intact."""
    monkeypatch.setattr(
        "shutil.get_terminal_size", lambda _fallback=(100, 24): os.terminal_size((80, 12))
    )
    store = SessionStore(tmp_path / "sessions")
    for i in range(30):
        created = store.create("sim:fast", Effort.MEDIUM, 128_000)
        rec = created.model_copy(
            update={
                "session_id": f"202611-{i:02d}",
                "updated_at": f"2026-11-01T00:{i:02d}:00+00:00",
                "title": f"Session number {i}",
            }
        )
        store.save(rec)
        (store.directory / f"{created.session_id}.json").unlink()
    ordered = store.list_sessions()
    assert [rec.session_id for rec in ordered] == [f"202611-{i:02d}" for i in range(29, -1, -1)]

    registry = BackendRegistry()
    registry.register(_TelemetryBackend(Usage()))
    keys = "".join(
        [
            "/session\r",
            # PageDown 0->8, Down 8->9, Down 9->10, PageUp 10->2, End ->29, Home ->0,
            # PageDown ->8, Down ->9, Down ->10, Enter
            "\x1b[6~\x1b[B\x1b[B\x1b[5~\x1b[F\x1b[H\x1b[6~\x1b[B\x1b[B\r",
            "\x04",
        ]
    )
    tty_out = _FakeTty()
    app = TuiApp(
        config=TuiConfig(session_id=ordered[0].session_id),
        registry=registry,
        store=store,
        streams=TuiStreams(_FakeTty(keys), tty_out),
    )
    assert app.run() == 0
    rendered = tty_out.getvalue()
    assert app.session.session_id == ordered[10].session_id
    assert "Select session to resume" in rendered
    assert "[1-8/30]" in rendered and "[23-30/30]" in rendered
    assert "[4-11/30]" in rendered
    assert rendered.count("↑/↓ move") == 10
    assert "\x1b[J" not in rendered


def test_live_steering_hotkey_flight_panel_actions_and_delegation_hints(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FlightPanel renders clear labels + live actions; Ctrl+S/s steers; delegations show ids."""
    monkeypatch.delenv("NO_COLOR", raising=False)
    store = SessionStore(tmp_path / "sessions")
    registry = BackendRegistry()
    registry.register(_TelemetryBackend(Usage(input_tokens=40, output_tokens=10, cached_tokens=20)))

    out = io.StringIO()
    app = TuiApp(
        config=TuiConfig(backend_spec="sim:fast"),
        registry=registry,
        store=store,
        streams=TuiStreams(io.StringIO("DELEGATE_TEST\n/exit\n"), out),
    )
    assert app.run() == 0
    rendered = out.getvalue()
    del_id = app.session.delegations[0].delegation_id
    assert f"#{del_id}" in rendered
    assert "/delegations <id|#>" in rendered

    # Clear flight-panel labels (deleg N, sess:xxxx, steer:N) + live action bar
    renderer = TuiRenderer(color=False)
    live = LiveMetrics(
        activity="⠋ ◈ thinking t2 1.5s [normal]",
        action_hint="keys: Ctrl+S steer · Esc/Ctrl+P pause · Ctrl+C stop",
        steering_queued=1,
    )
    bar = renderer.flight_panel(app.session, 160, live=live)
    actions = renderer.action_bar(160, live=live)
    assert "deleg 1" in bar
    assert f"sess:{app.session.session_id.rsplit('-', 1)[-1]}" in bar
    assert "steer:1" in bar
    assert "Ctrl+S steer" in actions and "Esc/Ctrl+P pause" in actions
    assert "cmds:" in renderer.action_bar(120)

    # ActivityHook emits delegation id + inspect command + steering state on FlightPanel
    panel_out = _FakeTty()
    panel = FlightPanel(panel_out, TuiRenderer(color=False))
    panel.open(app.session)
    ctrl = InterruptController()
    hook = ActivityHook(panel_out, TuiRenderer(color=False), panel=panel, controller=ctrl)
    hook.on_event(
        StepEvent(
            EventKind.INVOKE_ENTER,
            1,
            0,
            "Review plan critically",
            run_id="abc123",
            model="agy-cli:gemini-4-neon-high",
        )
    )
    hook.on_event(
        StepEvent(
            EventKind.INVOKE_EXIT,
            1,
            1,
            "Review plan critically",
            run_id="abc123",
            model="agy-cli:gemini-4-neon-high",
            result="3 defects found",
        )
    )
    hook.set_modal("steer")
    hook.on_event(StepEvent(EventKind.MODEL_EXIT, 0, 1, "root", usage=Usage(input_tokens=10)))
    hook.set_modal("")
    panel.close()
    panel_text = panel_out.getvalue()
    assert "#abc123" in panel_text
    assert "Ctrl+T" in panel_text
    assert "/delegations abc123" in panel_text
    assert "STEER:" in panel_text

    # InterruptWatcher live steering via Ctrl+S (0x13) and `s` while paused, plus cancel restore
    s_ctrl = InterruptController()
    answers = iter(["fan out with swarm", "", "check tests"])
    watcher = InterruptWatcher(
        io.StringIO(), s_ctrl, WatcherCallbacks(on_steer=lambda: next(answers))
    )
    assert "steering queued: fan out with swarm" in watcher.handle_byte("\x13")
    assert s_ctrl.level is InterruptLevel.NONE
    assert s_ctrl.drain_steering(0) == ["fan out with swarm"]

    assert "steer cancelled" in watcher.handle_byte("\x13")
    assert s_ctrl.level is InterruptLevel.NONE

    assert "paused" in watcher.handle_byte("\x1b")
    assert "steering queued: check tests" in watcher.handle_byte("s")
    assert s_ctrl.level is InterruptLevel.NONE
    assert s_ctrl.drain_steering(0) == ["check tests"]


def test_flight_panel_zoom_resize_cleanup_and_live_delegation_inspector(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Zoom/resize clears old panel rows without homing cursor; Ctrl+T inspects live delegations."""
    # 1) FlightPanel zoom-out, zoom-in, tiny pane, and zero trailing-space reflow padding
    size = [os.terminal_size((100, 24))]
    monkeypatch.setattr("shutil.get_terminal_size", lambda _fb=(100, 24): size[0])
    renderer = TuiRenderer(color=False)
    store = SessionStore(tmp_path / "sessions")
    session = store.create("sim:fast", Effort.HIGH, 128_000)

    bar = renderer.flight_panel(session, 160)
    assert not bar.endswith("   ")

    panel_out = _FakeTty()
    panel = FlightPanel(panel_out, renderer)
    panel.open(session)
    panel_out.truncate(0)
    panel_out.seek(0)

    # Zoom out (24 -> 36 rows): SIGWINCH defers work; next write clears old rows 23..24 & restores cursor
    size[0] = os.terminal_size((140, 36))
    signal.raise_signal(signal.SIGWINCH)
    assert panel_out.getvalue() == ""
    panel.write("output line\n")
    grow_out = panel_out.getvalue()
    assert "\x1b[23;1H\x1b[2K\x1b[24;1H\x1b[2K" in grow_out
    assert "\x1b[1;34r\x1b8" in grow_out
    assert "\x1b[?2026h" in grow_out and "\x1b[?2026l" in grow_out
    assert "output line\n" in grow_out

    # Zoom in (36 -> 16 rows): cursor clamped to scroll_end=14 so it never lands on pinned rows 15..16
    panel_out.truncate(0)
    panel_out.seek(0)
    size[0] = os.terminal_size((80, 16))
    signal.raise_signal(signal.SIGWINCH)
    panel.refresh()
    shrink_out = panel_out.getvalue()
    assert "\x1b[1;14r\x1b[14;1H" in shrink_out

    # Tiny pane (< MIN_PANEL_ROWS): resets scroll margins cleanly
    panel_out.truncate(0)
    panel_out.seek(0)
    size[0] = os.terminal_size((80, 5))
    panel.refresh()
    assert panel.active is False
    assert "\x1b[r" in panel_out.getvalue()

    # 2) Live delegation inspection mid-run via Ctrl+T (`\x14`) and `d` while paused + modal buffering
    registry = BackendRegistry()
    registry.register(_TelemetryBackend(Usage(input_tokens=50, output_tokens=20)))
    # Keys: Enter picks running child #live01 on 1st Ctrl+T; Down+Down+Enter picks root on 2nd; Esc cancels 3rd
    tty_in = _FakeTty("\r\x1b[B\x1b[B\r\x1b")
    tty_out = _FakeTty()
    size[0] = os.terminal_size((120, 30))
    app = TuiApp(
        config=TuiConfig(backend_spec="sim:fast"),
        registry=registry,
        store=store,
        streams=TuiStreams(tty_in, tty_out),
    )

    trace = TraceHook()
    ctrl = InterruptController()
    activity = ActivityHook(tty_out, TuiRenderer(color=False), panel=app.panel, controller=ctrl)
    watcher = InterruptWatcher(
        tty_in,
        ctrl,
        WatcherCallbacks(on_inspect=lambda: app.inspect_live(trace, activity)),
    )
    assert "no live delegations" in watcher.handle_byte("\x14")

    # Seed an in-flight running child, a completed child, and a root step
    for ev in (
        StepEvent(EventKind.INVOKE_ENTER, 0, 0, "Root task", run_id="root00", model="sim:fast"),
        StepEvent(
            EventKind.EXEC_EXIT,
            0,
            1,
            "Root task",
            code="print('root step')",
            stdout="root step\n",
            run_id="root00",
            model="sim:fast",
        ),
        StepEvent(
            EventKind.INVOKE_ENTER,
            1,
            0,
            "Audit security posture live",
            run_id="live01",
            model="agy-cli:gemini-4-neon-high",
        ),
        StepEvent(
            EventKind.MODEL_EXIT,
            1,
            1,
            "Audit security posture live",
            usage=Usage(input_tokens=300, output_tokens=40),
            run_id="live01",
            model="agy-cli:gemini-4-neon-high",
        ),
        StepEvent(
            EventKind.EXEC_EXIT,
            1,
            1,
            "Audit security posture live",
            code="print('checking auth')",
            stdout="checking auth\n",
            run_id="live01",
            model="agy-cli:gemini-4-neon-high",
        ),
        StepEvent(
            EventKind.INVOKE_ENTER,
            1,
            0,
            "Finished critic check",
            run_id="done02",
            model="deepseek:deepseek-flash",
        ),
        StepEvent(
            EventKind.INVOKE_EXIT,
            1,
            1,
            "Finished critic check",
            result="2 defects",
            run_id="done02",
            model="deepseek:deepseek-flash",
        ),
    ):
        trace.on_event(ev)

    # Trigger Ctrl+T mid-run -> selects running child #live01
    assert watcher.handle_byte("\x14") == ""
    # Pause and press `d` -> selects root turns
    assert "paused" in watcher.handle_byte("\x1b")
    assert watcher.handle_byte("d") == ""
    # Ctrl+T and Esc -> cancels cleanly
    assert watcher.handle_byte("\x14") == ""

    # Verify ActivityHook buffers live lines during modal and flushes cleanly afterwards
    activity.set_modal("inspect")
    activity.on_event(
        StepEvent(
            EventKind.EXEC_EXIT,
            0,
            2,
            "Root task",
            code="print('buffered-during-modal')",
            stdout="buffered-during-modal\n",
            run_id="root00",
            model="sim:fast",
        )
    )
    assert "buffered-during-modal" not in tty_out.getvalue()
    activity.set_modal("")

    inspected = tty_out.getvalue()
    assert "● running" in inspected and "✓ done" in inspected
    assert "↳ delegation live01 (depth 1) [running]" in inspected
    assert "Audit security posture live" in inspected
    assert "(running…)" in inspected
    assert "checking auth" in inspected
    assert "root step" in inspected
    assert "buffered-during-modal" in inspected


def test_golden_spiral_launch_banner_and_phi_iconography(tmp_path: Path) -> None:
    """Launch banner renders a framed mathematical golden spiral and cohesive φ iconography."""
    store = SessionStore(tmp_path / "sessions")
    session = store.create("deepseek:deepseek-flash", Effort.MEDIUM, 1_000_000)

    # Wide launch intro includes the golden-cut frame, two-tone Braille spiral, and <=100 col fit.
    colored = TuiRenderer(color=True)
    wide = colored.banner(session, show_status=False, width=100)
    plain = TuiRenderer(color=False).banner(session, show_status=False, width=100)
    assert "╭" in wide and "─" in wide and "│" in wide and "╰" in wide
    assert "φ phi" in wide and "φ = 1 + 1/φ" in wide
    assert colored.theme.gold in wide and colored.theme.arg in wide
    assert "deepseek:deepseek-flash" in wide
    version = f"v{TuiRenderer.phi_version()}"
    assert re.search(r"^v\d+\.\d+", version) or version == "vdev"
    assert version in wide and version in TuiRenderer(color=False).banner(
        session, show_status=True, width=50
    )
    assert any("\u2801" <= ch <= "\u28ff" for ch in wide)
    assert max(len(line) for line in plain.splitlines()) <= 100

    # Framed spans separate frame, nested square cuts, outer sweep, and inner curl cleanly.
    spans = DEFAULT_SPIRAL.framed_spans()
    tones = {tone for row in spans for _text, tone in row}
    assert {SpiralTone.FRAME, SpiralTone.CUT, SpiralTone.OUTER, SpiralTone.INNER} <= tones
    assert len(spans) == DEFAULT_SPIRAL.rows
    assert spans[0][0][0].startswith("╭")

    # Outer frame centerline and interior dot cascade both hold φ proportion without border clipping.
    phi = (1 + 5**0.5) / 2
    outer_ratio = (DEFAULT_SPIRAL.cols - 1) / (2 * (DEFAULT_SPIRAL.rows - 1))
    assert abs(outer_ratio - phi) < 0.03
    inner_w, inner_h = (DEFAULT_SPIRAL.cols - 2) * 2, (DEFAULT_SPIRAL.rows - 2) * 4
    squares = DEFAULT_SPIRAL.squares()
    assert len(squares) >= 5
    for sx, sy, side in squares:
        assert sx >= 0.0 and sx + side <= inner_w - 1
        assert sy >= 0.0 and sy + side <= inner_h - 1
    rendered_rows = ["".join(text for text, _tone in row) for row in spans]
    top_inner = rendered_rows[1][1:-1]
    bot_inner = rendered_rows[-2][1:-1]
    assert sum("⠁" <= ch <= "⣿" for ch in top_inner) >= 12
    assert sum("⠁" <= ch <= "⣿" for ch in bot_inner) >= 10
    assert "     " not in top_inner.strip()

    # Tiny canvas with no room for internal cuts degrades safely without crashing.
    tiny = GoldenSpiral(rows=1).framed_spans()
    assert len(tiny) == 1

    # Narrow terminals degrade cleanly to a compact spiral-free header without line-wrap glitches.
    narrow = TuiRenderer(color=False).banner(session, show_status=True, width=50)
    assert "φ phi" in narrow and "cmds" in narrow and "model:" in narrow
    assert "╭" not in narrow

    # Unified golden-spiral iconography across prompt, answer, FlightPanel, and spinner.
    assert TuiRenderer(color=False).prompt_prefix() == GLYPHS.prompt
    assert TuiRenderer(color=False).answer("ok").startswith(GLYPHS.answer)
    assert GLYPHS.ready in TuiRenderer(color=False).flight_panel(session, 140)

    # Single-point SlashCommand & TUI_CONST drive banner cmds, idle action bar, and router specs.
    registered = {spec.name for spec in SLASH_COMMANDS}
    assert set(SlashCommand) == registered
    assert all(cmd in registered for cmd in TUI_CONST.banner_commands)
    assert all(cmd in plain for cmd in TUI_CONST.banner_commands)
    assert TuiRenderer(color=False).action_bar(160).strip() == TUI_CONST.idle_action_hint()


def test_start_of_run_prompt_verification_and_empty_code_label(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TuiApp prints prompt and `@file` latest-section verification BEFORE the first model call."""
    log_dir = tmp_path / "log"
    log_dir.mkdir()
    (log_dir / "mat.md").write_text(
        "# 2026-12-10\n\n## prompt\n- older task\n\n## prompt\n- verify prompt display at start\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    out = io.StringIO()
    seen_before_model: list[str] = []

    class _OrderCheckBackend(_TelemetryBackend):
        provider = "probe"
        default_model = "fast"

        def __init__(self) -> None:
            super().__init__(Usage(input_tokens=10, output_tokens=5))

        def complete(
            self,
            messages: tuple[Message, ...],
            model: str = "",
            effort: Effort = Effort.MEDIUM,
        ) -> Completion:
            seen_before_model.append(out.getvalue())
            return super().complete(messages, model=model, effort=effort)

    reg = BackendRegistry()
    reg.register(_OrderCheckBackend())
    store = SessionStore(tmp_path / "sessions")
    app = TuiApp(
        TuiConfig(backend_spec="probe:fast", effort=Effort.HIGH),
        reg,
        store,
        streams=TuiStreams(
            in_stream=io.StringIO("take the latest prompt at @log/mat.md\n/exit\n"),
            out_stream=out,
        ),
    )
    assert app.run() == 0
    assert seen_before_model, "backend should have been called"
    before = seen_before_model[0]
    assert "probe:fast" in before and "high" in before
    assert "@log/mat.md" in before
    assert "verify prompt display at start" in before
    assert "older task" not in before

    # Empty code never displays as misleading bare `python`.
    assert TuiRenderer.code_preview("", fallback="(no python)") == "(no python)"

    # Tall spiral canvas exercises the width-constrained golden-ratio branch too.
    tall = GoldenSpiral(rows=6).framed_spans()
    assert len(tall) == 6
    assert any("\u2801" <= ch <= "\u28ff" for row in tall for text, _tone in row for ch in text)

    # Bounded inline errors and smart title derivation (skipping generic `Done` & command dumps).
    giant_err = TuiRenderer(color=False).error(
        "\n".join(f"line {i}: " + "X" * 200 for i in range(12))
    )
    assert len(giant_err) <= 640 and "truncated" in giant_err

    assert (
        WorkspaceProbe.derive_title(
            "take the latest prompt at @log/mat.md",
            "## Done\n\nUpgraded stream-json bridge and verified gates.",
        )
        == "Upgraded stream-json bridge and verified gates."
    )
    assert "Command '[" not in WorkspaceProbe.derive_title(
        "take the latest prompt",
        "(interrupted: CLI `agy-cli` failed: Command '['agy', '--print=giant']')",
    )


def test_tui_model_level_efforts_validation_and_switch(tmp_path: Path) -> None:
    """/effort validates and completes per-model efforts and /model adjusts unsupported effort."""
    reg = BackendRegistry()
    store = SessionStore(tmp_path / "sessions")
    renderer = TuiRenderer(color=False)
    router = CommandRouter(reg, store, renderer)

    session = store.create("openrouter:minimax/minimax-m4", Effort.MAX, 1_000_000)
    router.active_spec = session.backend_spec
    items = router.suggest("/effort ")
    assert [it.label for it in items] == ["low", "medium", "high", "xhigh", "max"]

    out = router.execute("/effort xhigh", session)
    assert out.session.effort is Effort.XHIGH

    # Switching to deepseek-flash (no xhigh) auto-adjusts to its default effort (high).
    switched = router.execute("/model deepseek:deepseek-flash", out.session)
    assert switched.session.effort is Effort.HIGH
    with pytest.raises(PhiError, match="invalid effort"):
        router.execute("/effort xhigh", switched.session)

    # Non-reasoning model reports no configurable reasoning efforts cleanly.
    no_reason = router.execute("/model openrouter:qwen/qwen3-coder", switched.session)
    res = router.execute("/effort", no_reason.session)
    assert any("does not expose" in line for line in res.lines)
