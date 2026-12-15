"""Composable ActivityHook driving live FlightPanel telemetry and zoomable hierarchical traces."""

import re
import threading
import time
from enum import StrEnum
from typing import TextIO

from phi.core.errors import PhiError
from phi.core.models import Effect, EventKind, InterruptLevel, StepEvent, Usage
from phi.hooks.base import Hook, InterruptController
from phi.tui.panel import FlightPanel
from phi.tui.render import LiveMetrics, TuiRenderer
from phi.tui.spiral import GLYPHS
from phi.tui.vocab import TUI_CONST, Hotkey, ModalKind, SlashCommand

SPINNER_FRAMES: tuple[str, ...] = GLYPHS.spinner
TICK_SECONDS = 0.08
SNIPPET_LIMIT = 56
NORMAL_PREVIEW_LINES = 3
VERBOSE_PREVIEW_LINES = 12
SIGNAL_LINE_RE = re.compile(
    r"(?:^\s*(?:FAIL\b|ERROR[:\s]|ok\s{2,}|green:|not green:|Traceback\b|E\s+)"
    r"|\b\d+\s+(?:passed|failed)\b"
    r"|\b\d+/\d+\s+green\b"
    r"|\b(?:AssertionError|SyntaxError|TypeError|ValueError|RuntimeError|ModuleNotFoundError):)",
    re.IGNORECASE,
)
PASS_LINE_RE = re.compile(
    r"(?:^\s*(?:ok\s{2,}|green:)|\b\d+\s+passed\b|\b\d+/\d+\s+green\b)",
    re.IGNORECASE,
)
MODAL_BADGES: dict[ModalKind, str] = {
    ModalKind.STEER: "↪ steering",
    ModalKind.INSPECT: "🔎 inspecting",
}
MODAL_HINTS: dict[ModalKind, str] = {
    ModalKind.STEER: f"STEER: type guidance + Enter · {Hotkey.STOP} cancel",
    ModalKind.INSPECT: f"INSPECT: {Hotkey.HISTORY} choose delegation · Enter open · Esc return",
}
INTERRUPT_BADGES: dict[InterruptLevel, str] = {
    InterruptLevel.PAUSE: "⏸ PAUSED",
    InterruptLevel.CANCEL_CHILDREN: "⚡ cancelling children",
    InterruptLevel.STOP_TURN: "■ stopping turn",
    InterruptLevel.EMERGENCY_KILL: "☠ emergency kill",
}


class TraceZoom(StrEnum):
    """Live observability detail level toggled via `/zoom` or `Ctrl+O` mid-execution."""

    COMPACT = "compact"
    NORMAL = "normal"
    VERBOSE = "verbose"

    def next_level(self) -> TraceZoom:
        """Cycle compact -> normal -> verbose -> compact."""
        order = (TraceZoom.COMPACT, TraceZoom.NORMAL, TraceZoom.VERBOSE)
        return order[(order.index(self) + 1) % len(order)]

    @classmethod
    def parse(cls, raw: str) -> TraceZoom:
        """Parse a zoom name or numeric alias (`0`, `1`, `2`), raising PhiError otherwise."""
        aliases = {
            "0": cls.COMPACT,
            "1": cls.NORMAL,
            "2": cls.VERBOSE,
            "compact": cls.COMPACT,
            "normal": cls.NORMAL,
            "verbose": cls.VERBOSE,
        }
        if found := aliases.get(raw.strip().lower()):
            return found
        raise PhiError(f"invalid zoom `{raw}`; choose from: compact (0), normal (1), verbose (2)")


class ActivityHook(Hook):
    """Lifecycle Hook animating FlightPanel and emitting zoomable hierarchical live traces."""

    def __init__(
        self,
        out_stream: TextIO,
        renderer: TuiRenderer,
        *,
        panel: FlightPanel | None = None,
        controller: InterruptController | None = None,
    ) -> None:
        self._out = out_stream
        self._renderer = renderer
        self._panel = panel
        self._controller = controller
        self._animate = out_stream.isatty()
        self.zoom = TraceZoom.NORMAL
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._started = time.monotonic()
        self._icon = GLYPHS.thinking
        self._label = "starting"
        self._active_children: set[str] = set()
        self._in_tok = 0
        self._out_tok = 0
        self._cached_tok = 0
        self._last_in = 0
        self._turn_usage: dict[str, Usage] = {}
        self._frame = 0
        self._visible = False
        self._modal: ModalKind = ModalKind.NONE
        self._buffered_live: list[str] = []

    def _emit_raw(self, chunk: str) -> None:
        if self._panel is not None:
            self._panel.write(chunk)
            return
        self._out.write(chunk)
        self._out.flush()

    def set_modal(self, mode: ModalKind | str) -> None:
        """Enter or leave an inline interactive modal (`steer`, `inspect`, or `` to resume)."""
        kind = mode if isinstance(mode, ModalKind) else ModalKind(mode)
        pending: list[str] = []
        with self._lock:
            self._modal = kind
            if kind is not ModalKind.NONE and self._visible:
                self._out.write("\r\x1b[2K")
                self._out.flush()
                self._visible = False
            elif kind is ModalKind.NONE and self._buffered_live:
                pending = list(self._buffered_live)
                self._buffered_live.clear()
        for chunk in pending:
            self._emit_raw(chunk)

    def cycle_zoom(self) -> TraceZoom:
        """Advance live observability zoom level safely from a hotkey listener."""
        with self._lock:
            self.zoom = self.zoom.next_level()
            return self.zoom

    @staticmethod
    def _snippet(text: str) -> str:
        first = next((line.strip() for line in text.splitlines() if line.strip()), "")
        return f"{first[:SNIPPET_LIMIT]}…" if len(first) > SNIPPET_LIMIT else first

    @staticmethod
    def _tree_prefix(depth: int) -> str:
        return "  " + ("│  " * depth)

    def start(self) -> None:
        """Start background spinner animation when running on an interactive TTY."""
        self._started = time.monotonic()
        self._stop_event.clear()
        if not self._animate:
            return
        self._thread = threading.Thread(target=self._spin_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the spinner thread cleanly and clear any inline indicator."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=0.5)
            self._thread = None
        with self._lock:
            if self._visible:
                self._out.write("\r\x1b[2K")
                self._out.flush()
                self._visible = False

    def _interrupt_badge(self) -> str:
        if self._controller is None:
            return ""
        return INTERRUPT_BADGES.get(self._controller.level, "")

    def _action_hint_locked(self) -> str:
        if hint := MODAL_HINTS.get(self._modal):
            return hint
        if self._controller is not None and self._controller.level is InterruptLevel.PAUSE:
            return f"PAUSED: {TUI_CONST.paused_controls()}"
        return TUI_CONST.running_action_hint(str(self.zoom))

    def _current_badge_locked(self) -> LiveMetrics:
        elapsed = time.monotonic() - self._started
        spin = SPINNER_FRAMES[self._frame % len(SPINNER_FRAMES)]
        self._frame += 1
        active_count = len(self._active_children)
        if modal_text := MODAL_BADGES.get(self._modal):
            text = modal_text
        elif override := self._interrupt_badge():
            text = override
        elif active_count > 1:
            text = f"{spin} {GLYPHS.swarm} swarm ({active_count}) {elapsed:.1f}s [{self.zoom}]"
        else:
            text = f"{spin} {self._icon} {self._label} {elapsed:.1f}s [{self.zoom}]"
        usage = Usage(
            input_tokens=self._in_tok,
            output_tokens=self._out_tok,
            cached_tokens=self._cached_tok,
        )
        queued = self._controller.pending_steering() if self._controller is not None else 0
        return LiveMetrics(
            activity=text,
            usage=usage,
            last_prompt_tokens=self._last_in,
            action_hint=self._action_hint_locked(),
            steering_queued=queued,
        )

    def _tick(self) -> None:
        with self._lock:
            metrics = self._current_badge_locked()
            if self._panel is not None and self._panel.active:
                self._panel.set_live(metrics)
                return
            if self._modal:
                return
            max_w = max(20, self._renderer.term_width() - 4)
            text = self._renderer.highlighter.style(
                f"  {self._renderer.fit(metrics.activity, max_w)}",
                self._renderer.theme.dim,
            )
            self._out.write(f"\r\x1b[2K{text}")
            self._out.flush()
            self._visible = True

    def _spin_loop(self) -> None:
        while not self._stop_event.is_set():
            self._tick()
            self._stop_event.wait(TICK_SECONDS)

    def _write_live(self, text: str) -> None:
        if not self._animate:
            return
        if self._modal:
            self._buffered_live.append(f"{text}\n")
            return
        prefix = "\r\x1b[2K" if self._visible else ""
        self._visible = False
        self._emit_raw(f"{prefix}{text}\n")

    def _describe_event(self, event: StepEvent) -> tuple[str, str]:
        tag = f"d{event.depth}·t{event.turn}" if event.depth > 0 else f"t{event.turn}"
        if event.kind is EventKind.MODEL_ENTER:
            return GLYPHS.thinking, f"thinking {tag}"
        if event.kind is EventKind.EXEC_ENTER:
            return GLYPHS.exec, f"python {tag}"
        if event.kind is EventKind.INVOKE_ENTER and event.depth > 0:
            return GLYPHS.delegate, f"delegate d{event.depth}"
        return self._icon, self._label

    def _record_model_exit(self, event: StepEvent) -> None:
        self._in_tok += event.usage.input_tokens
        self._out_tok += event.usage.output_tokens
        self._cached_tok += event.usage.cached_tokens
        if event.usage.input_tokens > 0:
            self._last_in = event.usage.input_tokens
        if event.run_id:
            self._turn_usage[event.run_id] = event.usage

    def _record_metrics(self, event: StepEvent) -> None:
        if event.kind is EventKind.MODEL_EXIT:
            self._record_model_exit(event)
            return
        if not event.run_id:
            return
        if event.kind is EventKind.INVOKE_ENTER and event.depth > 0:
            self._active_children.add(event.run_id)
        elif event.kind is EventKind.INVOKE_EXIT:
            self._active_children.discard(event.run_id)

    @staticmethod
    def _select_signal_lines(text: str, limit: int) -> list[str]:
        non_empty = [line.rstrip() for line in text.splitlines() if line.strip()]
        if len(non_empty) <= limit:
            return non_empty
        salient = [line for line in non_empty if SIGNAL_LINE_RE.search(line)]
        if salient:
            return salient[-limit:]
        return non_empty[:limit]

    def _format_turn_meta(self, event: StepEvent) -> str:
        usage = self._turn_usage.get(event.run_id, Usage())
        parts: list[str] = []
        if usage.total_tokens > 0:
            tok = self._renderer.format_tokens(usage.total_tokens)
            hit = (usage.cached_tokens / usage.input_tokens * 100) if usage.input_tokens else 0.0
            parts.append(f"{tok} tok · {hit:.0f}% cache")
        out_lines = len(event.stdout.splitlines()) if event.stdout.strip() else 0
        if out_lines:
            parts.append(f"{out_lines} line(s)")
        return f" ({', '.join(parts)})" if parts else ""

    def _emit_code_lines(self, code: str, pad: str) -> None:
        code_lines = code.splitlines()[:VERBOSE_PREVIEW_LINES]
        styled = self._renderer.highlighter.highlight_python("\n".join(code_lines))
        for row in styled.splitlines():
            self._write_live(f"{pad}│  {row}")

    def _emit_preview_lines(self, text: str, pad: str, *, is_error: bool) -> None:
        max_w = max(24, self._renderer.term_width() - len(pad) - 4)
        limit = VERBOSE_PREVIEW_LINES if self.zoom is TraceZoom.VERBOSE else NORMAL_PREVIEW_LINES
        for line in self._select_signal_lines(text, limit):
            clipped = self._renderer.fit(line, max_w)
            if is_error:
                styled = self._renderer.highlighter.style(f"✗ {clipped}", self._renderer.theme.err)
            else:
                is_pass = bool(PASS_LINE_RE.search(line))
                color = self._renderer.theme.ok if is_pass else self._renderer.theme.dim
                styled = self._renderer.highlighter.style(f"· {clipped}", color)
            self._write_live(f"{pad}│  {styled}")

    def _emit_exec_details(self, event: StepEvent, branch_pad: str) -> None:
        if self.zoom is TraceZoom.VERBOSE and event.code.strip():
            self._emit_code_lines(event.code, branch_pad)
        if event.error.strip():
            self._emit_preview_lines(event.error, branch_pad, is_error=not event.protocol_error)
            return
        if event.stdout.strip():
            self._emit_preview_lines(event.stdout, branch_pad, is_error=False)

    def _should_emit_details(self, event: StepEvent) -> bool:
        if self.zoom is TraceZoom.VERBOSE:
            return True
        if event.protocol_error:
            return False
        return self.zoom is TraceZoom.NORMAL and (event.depth == 0 or bool(event.error.strip()))

    def _emit_exec_exit(self, event: StepEvent) -> None:
        if event.depth > 0 and self.zoom is TraceZoom.COMPACT:
            return
        pad = self._tree_prefix(event.depth)
        has_err = bool(event.error.strip()) and not event.protocol_error
        tag = f"d{event.depth}·t{event.turn}" if event.depth > 0 else f"t{event.turn}"
        code_hint = self._snippet(self._renderer.code_preview(event.code, fallback="(no python)"))
        meta = self._format_turn_meta(event)
        max_w = max(24, self._renderer.term_width() - 2)
        summary = self._renderer.fit(
            f"{pad}├─ {GLYPHS.err if has_err else GLYPHS.exec} {tag}  {code_hint}{meta}", max_w
        )
        style = self._renderer.theme.err if has_err else self._renderer.theme.dim
        self._write_live(self._renderer.highlighter.style(summary, style))
        if self._should_emit_details(event):
            self._emit_exec_details(event, pad)

    def _emit_child_enter(self, event: StepEvent) -> None:
        if self.zoom is TraceZoom.COMPACT:
            return
        pad = self._tree_prefix(event.depth - 1)
        rid = f" #{event.run_id}" if event.run_id else ""
        msg = f"{pad}┌─ {GLYPHS.delegate} d{event.depth}{rid} [{event.model}] {self._snippet(event.task)}"
        self._write_live(
            self._renderer.highlighter.style(
                self._renderer.fit(msg, self._renderer.term_width() - 2),
                self._renderer.theme.accent,
            )
        )
        if event.run_id:
            hint = (
                f"{pad}│  live inspect: {Hotkey.INSPECT} · "
                f"after run: {SlashCommand.DELEGATIONS} {event.run_id}"
            )
            self._write_live(self._renderer.highlighter.style(hint, self._renderer.theme.dim))

    def _emit_child_exit(self, event: StepEvent) -> None:
        pad = self._tree_prefix(event.depth - 1)
        rid = f" #{event.run_id}" if event.run_id else ""
        res = self._snippet(str(event.result or ""))
        tail = f" → {res}" if res else " → done"
        msg = f"{pad}└─ {GLYPHS.ok} d{event.depth}{rid} [{event.model}]{tail}"
        self._write_live(
            self._renderer.highlighter.style(
                self._renderer.fit(msg, self._renderer.term_width() - 2),
                self._renderer.theme.ok,
            )
        )

    def _maybe_log_progress(self, event: StepEvent) -> None:
        if event.kind is EventKind.EXEC_EXIT:
            self._emit_exec_exit(event)
        elif event.kind is EventKind.INVOKE_ENTER and event.depth > 0:
            self._emit_child_enter(event)
        elif event.kind is EventKind.INVOKE_EXIT and event.depth > 0:
            self._emit_child_exit(event)

    def on_event(self, event: StepEvent) -> Effect:
        """Update live telemetry, flight-panel status, and zoomable hierarchical progress."""
        with self._lock:
            self._record_metrics(event)
            self._icon, self._label = self._describe_event(event)
            self._maybe_log_progress(event)
        if self._panel is not None and self._panel.active and event.kind is EventKind.MODEL_EXIT:
            self._tick()
        return Effect.ok()
