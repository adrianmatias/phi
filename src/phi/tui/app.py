"""Interactive TUI application loop connecting slash commands, FlightPanel, activity, and Runtime."""

import os
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TextIO

from pydantic import JsonValue

from phi.backends.registry import BackendRegistry
from phi.core.errors import PhiError, ReturnValidationError, RunInterruptedError
from phi.core.models import Effort, EventKind, Invocation, StepEvent, Usage
from phi.hooks.base import (
    BudgetPool,
    Hook,
    InterruptController,
    InterruptHook,
    RecursionLimit,
    TraceHook,
)
from phi.runtime.context import WorkspaceContext
from phi.runtime.engine import Runtime
from phi.runtime.scope import Scope, ScopeFrame
from phi.tui.activity import ActivityHook, TraceZoom
from phi.tui.commands import CommandRouter, SelectionHooks
from phi.tui.interrupt import InterruptWatcher, WatcherCallbacks
from phi.tui.panel import FlightPanel
from phi.tui.render import TuiRenderer
from phi.tui.session import (
    MAX_FILES_TRACKED,
    DelegationRecord,
    DelegationStep,
    Exchange,
    SessionRecord,
    SessionStore,
    TurnTelemetry,
    WorkspaceProbe,
)
from phi.tui.terminal import HistoryStore, KeyReader, LineEditor, TerminalPicker
from phi.tui.vocab import TUI_CONST, ModalKind, SlashCommand

CHARS_PER_TOKEN = 4
HISTORY_WINDOW = 6
# Compact only when the raw prefix nears the model's context window: every compaction
# throws away the KV-cache prefix, so it must be rare, not a routine trim.
PREFIX_COMPACT_RATIO = 0.75
DEFAULT_TUI_MAX_TURNS = TUI_CONST.default_max_turns
DEFAULT_TUI_TIMEOUT = TUI_CONST.default_timeout_seconds


@dataclass(frozen=True, slots=True)
class TuiConfig:
    """Startup options for one interactive phi TUI session."""

    backend_spec: str = ""
    effort: Effort | None = None
    session_id: str = ""
    max_turns: int = DEFAULT_TUI_MAX_TURNS
    max_depth: int = 5
    timeout_seconds: float = DEFAULT_TUI_TIMEOUT


@dataclass(frozen=True, slots=True)
class TuiStreams:
    """Explicit text I/O streams bound to one TuiApp instance."""

    in_stream: TextIO
    out_stream: TextIO


class TuiApp:
    """Near-native interactive TUI over stdin/stdout with pinned FlightPanel and persistence."""

    def __init__(
        self,
        config: TuiConfig,
        registry: BackendRegistry | None = None,
        store: SessionStore | None = None,
        streams: TuiStreams | None = None,
    ) -> None:
        self.config = config
        self.max_turns = config.max_turns
        self.timeout_seconds = config.timeout_seconds
        self.zoom = TraceZoom.NORMAL
        self.registry = registry or BackendRegistry()
        self.store = store or SessionStore()
        self.history_store = self._resolve_history_store(store)
        self.history: list[str] = self.history_store.load()
        io_streams = streams or TuiStreams(sys.stdin, sys.stdout)
        self.in_stream = io_streams.in_stream
        self.out_stream = io_streams.out_stream
        use_color = self.out_stream.isatty() and not os.environ.get("NO_COLOR")
        self.renderer = TuiRenderer(color=use_color)
        self.panel = FlightPanel(self.out_stream, self.renderer)
        self._reader = KeyReader(self.in_stream)
        self._picker = TerminalPicker(self.renderer, on_clear=self.panel.refresh)
        selector = self._build_selector() if self.in_stream.isatty() else None
        self.router = CommandRouter(self.registry, self.store, self.renderer, selector=selector)
        self._editor = LineEditor(
            self.renderer,
            completer=self.router.suggest,
            valid_commands=self.router.completions(),
        )
        self.runtime = Runtime(registry=self.registry)
        self._static_prefix = WorkspaceContext(self.router.files.root).render_prefix()
        self.session = self._open_session()
        self.router.active_spec = self.session.backend_spec

    @staticmethod
    def _resolve_history_store(explicit_store: SessionStore | None) -> HistoryStore:
        if os.environ.get("PHI_HISTORY_FILE", "").strip():
            return HistoryStore()
        if explicit_store is not None:
            return HistoryStore(explicit_store.directory.parent / "history")
        return HistoryStore()

    def _build_selector(self) -> SelectionHooks:
        return SelectionHooks(
            choose=lambda title, options, current: self._picker.choose(
                title, options, current, self._reader, self.out_stream
            ),
            prompt_text=lambda label: self._picker.prompt_text(
                label, self._reader, self.out_stream
            ),
        )

    def _open_session(self) -> SessionRecord:
        if self.config.session_id:
            return self.store.load(self.config.session_id)
        spec = self.config.backend_spec or self.registry.default_spec()
        backend, model = self.registry.resolve(spec)
        canonical = BackendRegistry.canonical_spec(backend, model)
        window = self.registry.context_window(canonical)
        effort = self.registry.validate_effort(canonical, self.config.effort)
        return self.store.create(canonical, effort, window)

    def _write(self, text: str) -> None:
        self.panel.write(text + "\n")

    def _sync_status(self) -> None:
        if self.panel.active:
            self.panel.set_session(self.session)
            return
        self._write(self.renderer.status_bar(self.session))

    def _record_history(self, line: str) -> None:
        if not self.history or self.history[-1] != line:
            self.history.append(line)
            self.history_store.save(self.history)

    @staticmethod
    def _contextual_task(prompt: str, exchanges: list[Exchange]) -> str:
        if not exchanges:
            return prompt
        recent = exchanges[-HISTORY_WINDOW:]
        prior = "\n".join(f"User: {ex.prompt}\nPhi: {ex.answer}" for ex in recent)
        return f"Conversation so far:\n{prior}\n\nCurrent request:\n{prompt}"

    @staticmethod
    def _collect_usage(
        trace: TraceHook,
        prompt_text: str,
        duration_ms: int,
        status: str = "ok",
    ) -> TurnTelemetry:
        model_events = [ev for ev in trace.events if ev.kind is EventKind.MODEL_EXIT]
        usage = Usage.sum(ev.usage for ev in model_events)
        last_ev = model_events[-1] if model_events else None
        last_in = last_ev.usage.input_tokens if last_ev is not None else 0
        last_cached = last_ev.usage.cached_tokens if last_ev is not None else 0
        if last_in > 0:
            return TurnTelemetry(
                usage=usage,
                last_prompt_tokens=last_in,
                last_cached_tokens=last_cached,
                duration_ms=duration_ms,
                estimated=False,
                status=status,
            )
        return TurnTelemetry(
            usage=usage,
            last_prompt_tokens=max(1, len(prompt_text) // CHARS_PER_TOKEN),
            duration_ms=duration_ms,
            estimated=True,
            status=status,
        )

    @staticmethod
    def _root_stdout(trace: TraceHook) -> str:
        chunks = [
            ev.stdout.rstrip()
            for ev in trace.events
            if ev.depth == 0 and ev.kind is EventKind.EXEC_EXIT and ev.stdout.strip()
        ]
        return "\n".join(chunks)

    @staticmethod
    def _build_steps(events: list[StepEvent]) -> list[DelegationStep]:
        usage_by_turn: dict[int, Usage] = {
            ev.turn: ev.usage for ev in events if ev.kind is EventKind.MODEL_EXIT
        }
        steps: list[DelegationStep] = []
        for ev in events:
            if ev.kind is not EventKind.EXEC_EXIT:
                continue
            turn_usage = usage_by_turn.get(ev.turn, Usage())
            steps.append(
                DelegationStep(
                    turn=ev.turn,
                    code=ev.code,
                    stdout=ev.stdout,
                    error=ev.error,
                    output=ev.output,
                    tokens=turn_usage.total_tokens,
                    cached_tokens=turn_usage.cached_tokens,
                )
            )
        return steps

    @classmethod
    def _build_delegation(cls, run_id: str, events: list[StepEvent], now: str) -> DelegationRecord:
        first = events[0]
        usage = Usage.sum(ev.usage for ev in events if ev.kind is EventKind.MODEL_EXIT)
        steps = cls._build_steps(events)
        exit_ev = next((ev for ev in reversed(events) if ev.kind is EventKind.INVOKE_EXIT), None)
        result_text = (
            ""
            if exit_ev is None or exit_ev.result is None
            else TuiRenderer.format_value(exit_ev.result)
        )
        return DelegationRecord(
            delegation_id=run_id,
            timestamp=now,
            depth=first.depth,
            task=first.task,
            backend_spec=first.model or "default",
            result=result_text,
            usage=usage,
            steps=steps,
        )

    @classmethod
    def _extract_delegations(cls, trace: TraceHook, now: str) -> list[DelegationRecord]:
        return [rec for rec, _ in cls._live_delegations(trace, now)]

    @classmethod
    def _live_delegations(
        cls,
        trace: TraceHook,
        now: str = "",
    ) -> list[tuple[DelegationRecord, bool]]:
        stamp = now or datetime.now(UTC).isoformat(timespec="seconds")
        grouped: dict[str, list[StepEvent]] = {}
        for ev in trace.snapshot():
            if ev.depth > 0 and ev.run_id:
                grouped.setdefault(ev.run_id, []).append(ev)
        results: list[tuple[DelegationRecord, bool]] = []
        for rid, evs in grouped.items():
            running = not any(ev.kind is EventKind.INVOKE_EXIT for ev in evs)
            rec = cls._build_delegation(rid, evs, stamp)
            if running and not rec.result:
                rec = rec.model_copy(update={"result": "(running…)"})
            results.append((rec, running))
        return results

    def _composed_hooks(
        self,
        trace: TraceHook,
        activity: ActivityHook,
        controller: InterruptController,
    ) -> tuple[Hook, ...]:
        combined = (
            RecursionLimit(self.config.max_depth)
            | BudgetPool(max_turns=self.max_turns * 8)
            | InterruptHook(controller)
            | trace
            | activity
        )
        return (combined,)

    def _merge_files(self, prompt: str) -> list[str]:
        existing = list(self.session.files_touched)
        for ref in self.router.files.referenced_files(prompt):
            if ref in existing:
                existing.remove(ref)
            existing.append(ref)
        return existing[-MAX_FILES_TRACKED:]

    def _record_exchange(
        self,
        prompt: str,
        answer_text: str,
        trace: TraceHook,
        telemetry: TurnTelemetry,
    ) -> list[DelegationRecord]:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        pwd, branch = WorkspaceProbe.snapshot()
        delegations = self._extract_delegations(trace, now)
        root_steps = self._build_steps([ev for ev in trace.events if ev.depth == 0])
        exchange = Exchange(
            timestamp=now,
            prompt=prompt,
            answer=answer_text,
            backend_spec=self.session.backend_spec,
            effort=self.session.effort,
            usage=telemetry.usage,
            duration_ms=telemetry.duration_ms,
            steps=root_steps,
        )
        updated_messages = (
            list(self.runtime.last_messages)
            if self.runtime.last_messages
            else self.session.messages
        )
        keep_title = self.session.title_pinned or (
            telemetry.status == "interrupted" and bool(self.session.title)
        )
        title = (
            self.session.title
            if keep_title
            else (WorkspaceProbe.derive_title(prompt, answer_text) or self.session.title)
        )
        self.session = self.session.model_copy(
            update={
                "updated_at": now,
                "title": title,
                "pwd": pwd,
                "branch": branch,
                "status": telemetry.status,
                "files_touched": self._merge_files(prompt),
                "exchanges": [*self.session.exchanges, exchange],
                "messages": updated_messages,
                "delegations": [*self.session.delegations, *delegations],
                "stats": self.session.stats.with_exchange(telemetry),
            }
        )
        self.store.save(self.session)
        return delegations

    def _render_completion(
        self,
        answer_text: str,
        root_stdout: str,
        delegations: list[DelegationRecord],
    ) -> None:
        if root_stdout and root_stdout.strip() != answer_text.strip():
            self._write(self.renderer.repl_output(root_stdout))
        self._write(self.renderer.answer(answer_text))
        if delegations:
            for line in self.renderer.delegations_summary(delegations):
                self._write(line)
        self._sync_status()

    def _ask_continue(
        self,
        current_limit: int,
        activity: ActivityHook,
        watcher: InterruptWatcher,
    ) -> int:
        if not self.in_stream.isatty():
            return 0
        watcher.stop()
        activity.stop()
        choice = self._picker.choose(
            f"Reached {current_limit} turns without done() — continue same REPL?",
            (f"Continue (+{self.max_turns} turns)", "Pause and keep progress"),
            0,
            self._reader,
            self.out_stream,
        )
        if choice == 0:
            activity.start()
            watcher.start()
            return self.max_turns
        return 0

    def _build_invocation(self, prompt: str) -> Invocation:
        if not self.session.messages:
            self._static_prefix = WorkspaceContext(self.router.files.root).render_prefix()
        task_text = (
            prompt
            if self.session.messages
            else self._contextual_task(prompt, self.session.exchanges)
        )
        history_data: list[JsonValue] = [
            {"prompt": ex.prompt, "answer": ex.answer} for ex in self.session.exchanges
        ]
        inputs: dict[str, JsonValue] = {"history": history_data}
        if refs := self.router.files.referenced_files(prompt):
            inputs["files"] = list(refs)
        return Invocation(
            task=task_text,
            inputs=inputs,
            model=self.session.backend_spec,
            effort=self.session.effort,
            max_turns=self.max_turns,
            timeout_seconds=self.timeout_seconds,
            system_prefix=self._static_prefix,
            prefix_messages=tuple(self.session.messages),
        )

    def _record_interrupted(
        self,
        prompt: str,
        trace: TraceHook,
        duration_ms: int,
        exc: PhiError,
    ) -> None:
        if not trace.events:
            return
        telemetry = self._collect_usage(trace, prompt, duration_ms, status="interrupted")
        detail = " ".join(str(exc).split())[:400]
        self._record_exchange(prompt, f"(interrupted: {detail})", trace, telemetry)

    def _cycle_live_zoom(self, activity: ActivityHook) -> str:
        self.zoom = activity.cycle_zoom()
        return f"🔍 live zoom: {self.zoom}"

    def _prompt_steer(self, activity: ActivityHook) -> str | None:
        activity.set_modal(ModalKind.STEER)
        try:
            editor = LineEditor(self.renderer, prompt="steer> ")
            return editor.read_line(self._reader, self.out_stream, [], on_clear=self.panel.refresh)
        finally:
            activity.set_modal(ModalKind.NONE)

    def _live_entry_label(self, rec: DelegationRecord, running: bool) -> str:
        badge = "● running" if running else "✓ done   "
        tok = self.renderer.format_tokens(rec.usage.total_tokens)
        head = rec.task.splitlines()[0][:40] if rec.task.strip() else ""
        return f"{badge}  d{rec.depth} #{rec.delegation_id} [{rec.backend_spec}] {len(rec.steps)}t {tok}  {head}"

    def _render_live_choice(
        self,
        chosen: int,
        items: list[tuple[DelegationRecord, bool]],
        root_steps: list[DelegationStep],
    ) -> None:
        if chosen < len(items):
            rec, running = items[chosen]
            status = "running" if running else "done"
            for line in self.renderer.delegation_detail(rec, status=status):
                self._write(line)
            return
        for step in root_steps[-6:]:
            for line in self.renderer.step_detail(step):
                self._write(line)

    def inspect_live(self, trace: TraceHook, activity: ActivityHook) -> str:
        """Open the inline live inspector over running/completed delegations and recent root turns."""
        items = self._live_delegations(trace)
        root_steps = self._build_steps([ev for ev in trace.snapshot() if ev.depth == 0])
        if not items and not root_steps:
            return "↳ no live delegations or turns to inspect yet"
        labels = [self._live_entry_label(rec, running) for rec, running in items]
        if root_steps:
            labels.append(
                f"▼ root       d0          [{self.session.backend_spec}] {len(root_steps)}t  recent root turns"
            )
        activity.set_modal(ModalKind.INSPECT)
        try:
            chosen = self._picker.choose(
                "Live Delegations & Trace (Enter inspect · Esc back)",
                tuple(labels),
                0,
                self._reader,
                self.out_stream,
            )
            if chosen is not None:
                self._render_live_choice(chosen, items, root_steps)
        finally:
            activity.set_modal(ModalKind.NONE)
        return ""

    def _start_monitors(
        self,
        trace: TraceHook,
    ) -> tuple[ActivityHook, InterruptWatcher, ScopeFrame]:
        controller = InterruptController()
        activity = ActivityHook(
            self.out_stream,
            self.renderer,
            panel=self.panel,
            controller=controller,
        )
        activity.zoom = self.zoom
        watcher = InterruptWatcher(
            self.in_stream,
            controller,
            WatcherCallbacks(
                on_notice=self._write,
                on_zoom=lambda: self._cycle_live_zoom(activity),
                on_steer=lambda: self._prompt_steer(activity),
                on_inspect=lambda: self.inspect_live(trace, activity),
            ),
        )
        hooks = self._composed_hooks(trace, activity, controller)
        frame = ScopeFrame(registry=self.registry, hooks=hooks, system_prefix=self._static_prefix)
        activity.start()
        watcher.start()
        return activity, watcher, frame

    def _emit_prompt_verification(self, prompt: str) -> None:
        previews = self.router.files.preview_references(prompt)
        for line in self.renderer.prompt_verification(
            prompt,
            self.session.backend_spec,
            str(self.session.effort),
            previews,
        ):
            self._write(line)

    def _run_prompt(self, prompt: str) -> None:
        trace = TraceHook()
        invocation = self._build_invocation(prompt)
        self._emit_prompt_verification(prompt)
        started = time.monotonic()
        paused_msg = ""
        outcome_status = "ok"
        result: object = None
        self.runtime.last_messages = ()
        activity, watcher, run_frame = self._start_monitors(trace)
        try:
            with Scope.merged(run_frame):
                result = self.runtime.run(
                    invocation,
                    on_turn_limit=lambda limit: self._ask_continue(limit, activity, watcher),
                )
        except ReturnValidationError as exc:
            outcome_status = "paused"
            paused_msg = f"paused ({exc}); use `/turns <N>` or send a follow-up prompt to continue."
        except RunInterruptedError as exc:
            outcome_status = "interrupted"
            paused_msg = f"interrupted ({exc.level}): {exc}"
        except PhiError as exc:
            duration_ms = int((time.monotonic() - started) * 1000)
            self._record_interrupted(prompt, trace, duration_ms, exc)
            raise
        finally:
            watcher.stop()
            activity.stop()
        duration_ms = int((time.monotonic() - started) * 1000)
        root_stdout = self._root_stdout(trace)
        answer_text = (
            paused_msg or TuiRenderer.format_value(result).strip() or root_stdout or "(completed)"
        )
        telemetry = self._collect_usage(trace, prompt, duration_ms, status=outcome_status)
        delegations = self._record_exchange(prompt, answer_text, trace, telemetry)
        self._render_completion(answer_text, root_stdout, delegations)
        self._auto_compact_prefix()

    def _auto_compact_prefix(self) -> None:
        """Drop the raw prefix only once it nears the active model's context window."""
        budget = int(self.session.stats.context_window * CHARS_PER_TOKEN * PREFIX_COMPACT_RATIO)
        chars = sum(len(m.text_for_plain_transport()) for m in self.session.messages)
        if chars <= budget:
            return
        self.session = self.session.model_copy(update={"messages": []})
        self.store.save(self.session)
        self._write(
            f"auto-compacted message prefix ({chars:,} chars over {budget:,} budget; "
            f"{len(self.session.exchanges)} exchange(s) retained as summary context)"
        )

    def _run_delegations(self, tasks: tuple[str, ...]) -> None:
        trace = TraceHook()
        started = time.monotonic()
        self.runtime.last_messages = ()
        activity, watcher, run_frame = self._start_monitors(trace)
        try:
            with Scope.merged(run_frame):
                results = self.runtime.run_swarm(
                    tasks,
                    model=self.session.backend_spec,
                    max_workers=min(4, len(tasks)),
                )
        except RunInterruptedError as exc:
            duration_ms = int((time.monotonic() - started) * 1000)
            self._record_interrupted(str(SlashCommand.SWARM), trace, duration_ms, exc)
            self._write(f"interrupted ({exc.level}): {exc}")
            self._sync_status()
            return
        finally:
            watcher.stop()
            activity.stop()
        duration_ms = int((time.monotonic() - started) * 1000)
        summary = "\n".join(
            f"[{idx}] {task}: {TuiRenderer.format_value(res)}"
            for idx, (task, res) in enumerate(zip(tasks, results, strict=True), start=1)
        )
        label = (
            f"{SlashCommand.SWARM} ({len(tasks)})"
            if len(tasks) > 1
            else f"{SlashCommand.DELEGATE} {tasks[0]}"
        )
        telemetry = self._collect_usage(trace, label, duration_ms)
        delegations = self._record_exchange(label, summary, trace, telemetry)
        self._render_completion(summary, "", delegations)

    def _apply_limits(
        self,
        max_turns: int,
        timeout_seconds: float,
        zoom: TraceZoom | None = None,
    ) -> None:
        if max_turns > 0:
            self.max_turns = max_turns
        if timeout_seconds > 0:
            self.timeout_seconds = timeout_seconds
        if zoom is not None:
            self.zoom = zoom

    def _handle_command(self, line: str) -> bool:
        outcome = self.router.execute(line, self.session)
        self.session = outcome.session
        self.router.active_spec = self.session.backend_spec
        self._apply_limits(outcome.max_turns, outcome.timeout_seconds, outcome.zoom)
        if outcome.delegate_tasks:
            self._run_delegations(outcome.delegate_tasks)
            return True
        for text in outcome.lines:
            self._write(text)
        if not outcome.should_exit:
            self._sync_status()
        return not outcome.should_exit

    def handle_line(self, raw_line: str) -> bool:
        """Process one input line; return False when the session should exit."""
        line = raw_line.strip()
        if not line:
            return True
        self._record_history(line)
        try:
            if line.startswith("/"):
                return self._handle_command(line)
            self._run_prompt(line)
        except PhiError as exc:
            self._write(self.renderer.error(str(exc)))
            self._sync_status()
        return True

    def _read_line(self) -> str | None:
        if self.in_stream.isatty():
            return self._editor.read_line(
                self._reader,
                self.out_stream,
                self.history,
                on_clear=self.panel.refresh,
            )
        raw = self.in_stream.readline()
        return None if raw == "" else raw

    def run(self) -> int:
        """Run the interactive TUI loop until `/exit` or EOF."""
        self.panel.open(self.session)
        try:
            self._write(self.renderer.banner(self.session, show_status=not self.panel.active))
            if self.config.session_id and self.session.exchanges:
                for line in self.renderer.session_tail(self.session):
                    self._write(line)
            self.panel.refresh()
            while True:
                line = self._read_line()
                if line is None:
                    self.store.save(self.session)
                    return 0
                if not self.handle_line(line):
                    return 0
        finally:
            self.panel.close()
