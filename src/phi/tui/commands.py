"""Declarative `/` slash-command router, `@file` completer, and interactive selector for phi TUI."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from phi.backends.registry import BackendRegistry
from phi.core.errors import PhiError
from phi.core.models import EFFORT_LEVELS, Effort
from phi.tui.activity import TraceZoom
from phi.tui.files import FileTreeCompleter
from phi.tui.render import TuiRenderer
from phi.tui.session import (
    DelegationRecord,
    DelegationStep,
    SessionRecord,
    SessionStats,
    SessionStore,
)
from phi.tui.terminal import CompletionItem

CUSTOM_MODEL_LABEL = "(custom model...)"
ZOOM_NOTES: dict[TraceZoom, str] = {
    TraceZoom.COMPACT: "minimal 1-line tree crumbs only",
    TraceZoom.NORMAL: "hierarchical tree + live verification & error signal lines",
    TraceZoom.VERBOSE: "full syntax-highlighted code + stdout + child turns live",
}

EFFORT_NOTES: dict[Effort, str] = {
    Effort.LOW: "fast, minimal reasoning tokens",
    Effort.MEDIUM: "balanced default reasoning",
    Effort.HIGH: "deeper multi-step reasoning",
    Effort.MAX: "maximum reasoning budget",
}


@dataclass(frozen=True, slots=True)
class CommandSpec:
    """One slash command's name, usage syntax, and summary shown in `/help`."""

    name: str
    usage: str
    summary: str


SLASH_COMMANDS: tuple[CommandSpec, ...] = (
    CommandSpec("/help", "/help", "List slash commands, editor shortcuts, and interrupt hotkeys."),
    CommandSpec("/keys", "/keys", "Show terminal editor shortcuts and interrupt hotkeys."),
    CommandSpec("/select", "/select", "Pick provider, model, and reasoning effort interactively."),
    CommandSpec(
        "/nav",
        "/nav [sessions|delegations]",
        "Navigate across active agent, delegated runs, and saved sessions (/agents).",
    ),
    CommandSpec(
        "/model", "/model [provider[:model]]", "Pick or switch active provider/model (open first)."
    ),
    CommandSpec(
        "/effort", "/effort [low|medium|high|max]", "Pick or change reasoning effort (/reasoning)."
    ),
    CommandSpec("/turns", "/turns [N]", "Show or set max REPL turns per prompt (default 120)."),
    CommandSpec(
        "/timeout",
        "/timeout [seconds]",
        "Show or set per-turn REPL timeout in seconds (default 300).",
    ),
    CommandSpec("/delegate", "/delegate <task>", "Delegate one scoped child task and record it."),
    CommandSpec(
        "/swarm", "/swarm <task1> ; <task2>", "Run parallel child tasks separated by `;`."
    ),
    CommandSpec(
        "/delegations",
        "/delegations [id|#]",
        "List or interactively explore delegated/swarm child runs (/tree).",
    ),
    CommandSpec(
        "/trace",
        "/trace [turn#]",
        "Zoomable hierarchical execution trace of turns and delegations (/inspect).",
    ),
    CommandSpec(
        "/zoom",
        "/zoom [compact|normal|verbose]",
        "Set live execution observability level (live hotkey: Ctrl+O).",
    ),
    CommandSpec(
        "/session",
        "/session [last|prev|new|query]",
        "Pick, search (title/dir/branch/id), or resume (`last`, `prev`, `-`, `#`).",
    ),
    CommandSpec("/title", "/title [text]", "Show or set/pin a descriptive title for this session."),
    CommandSpec("/tail", "/tail [N]", "Display the last N exchanges of the current session."),
    CommandSpec("/stats", "/stats", "Show token, context fraction, cache-hit, and latency stats."),
    CommandSpec("/auth", "/auth", "Show exhaustive provider auth status and `<unset>` slots."),
    CommandSpec(
        "/compact",
        "/compact",
        "Reset the cached message prefix (keeps exchanges, refreshes static anchors on next prompt).",
    ),
    CommandSpec("/clear", "/clear", "Reset exchanges, delegations, and stats in current session."),
    CommandSpec("/exit", "/exit", "Save session and exit the TUI (alias: /quit)."),
)


@dataclass(frozen=True, slots=True)
class SelectionHooks:
    """Interactive terminal callbacks used by `/select`, `/model`, `/effort`, and `/delegations`."""

    choose: Callable[[str, tuple[str, ...], int], int | None]
    prompt_text: Callable[[str], str | None]


@dataclass(frozen=True, slots=True)
class CommandOutcome:
    """Result of executing one slash command: updated session, lines, delegation tasks, exit flag."""

    session: SessionRecord
    lines: tuple[str, ...]
    should_exit: bool = False
    delegate_tasks: tuple[str, ...] = ()
    max_turns: int = 0
    timeout_seconds: float = 0.0
    zoom: TraceZoom | None = None


class CommandRouter:
    """Parses, completes, and executes `/` commands against BackendRegistry and SessionStore."""

    def __init__(
        self,
        registry: BackendRegistry,
        store: SessionStore,
        renderer: TuiRenderer,
        selector: SelectionHooks | None = None,
    ) -> None:
        self.registry = registry
        self.store = store
        self.renderer = renderer
        self.selector = selector
        self.files = FileTreeCompleter(Path.cwd())

    @staticmethod
    def completions() -> tuple[str, ...]:
        """All recognized slash command names and aliases."""
        return (
            *(spec.name for spec in SLASH_COMMANDS),
            "/pick",
            "/agents",
            "/browse",
            "/models",
            "/reasoning",
            "/tree",
            "/children",
            "/inspect",
            "/obs",
            "/sessions",
            "/quit",
        )

    def _suggest_args(self, cmd: str, prefix: str) -> tuple[CompletionItem, ...]:
        needle = prefix.lower()
        if cmd in ("/model", "/models"):
            return tuple(
                CompletionItem(f"{cmd} {entry.spec}", entry.spec, entry.note)
                for entry in self.registry.catalog()
                if entry.spec.lower().startswith(needle)
            )
        if cmd in ("/effort", "/reasoning"):
            return tuple(
                CompletionItem(f"{cmd} {level}", str(level), EFFORT_NOTES[level])
                for level in EFFORT_LEVELS
                if str(level).startswith(needle)
            )
        if cmd == "/zoom":
            return tuple(
                CompletionItem(f"/zoom {lvl}", str(lvl), ZOOM_NOTES[lvl])
                for lvl in (TraceZoom.COMPACT, TraceZoom.NORMAL, TraceZoom.VERBOSE)
                if str(lvl).startswith(needle)
            )
        if cmd in ("/session", "/sessions"):
            items = [
                CompletionItem(f"{cmd} last", "last", "Resume the most recent previous session."),
                CompletionItem(f"{cmd} prev", "prev", "Switch to the previous session (alias: -)."),
                CompletionItem(f"{cmd} new", "new", "Start a fresh session."),
            ]
            for rec in self.store.list_sessions():
                loc = rec.location_label()
                desc = " · ".join(part for part in (loc, rec.title or rec.backend_spec) if part)
                items.append(CompletionItem(f"{cmd} {rec.session_id}", rec.session_id, desc))
            return tuple(
                item
                for item in items
                if item.label.lower().startswith(needle) or needle in item.description.lower()
            )
        return ()

    def suggest(self, line: str, cursor: int = -1) -> tuple[CompletionItem, ...]:
        """Return prefix-matching `@folder/file` paths or `/` command/argument completions."""
        pos = len(line) if cursor < 0 else cursor
        if file_matches := self.files.complete(line, pos):
            return file_matches
        if not line.startswith("/"):
            return ()
        if " " not in line:
            needle = line.lower()
            return tuple(
                CompletionItem(spec.name, spec.usage, spec.summary)
                for spec in SLASH_COMMANDS
                if spec.name.startswith(needle)
            )
        head, _, raw_arg = line.partition(" ")
        return self._suggest_args(head.lower(), raw_arg.lstrip())

    def execute(self, line: str, session: SessionRecord) -> CommandOutcome:
        """Dispatch one `/command [arg]` line or display prefix matches when ambiguous."""
        head, _, raw_arg = line.strip().partition(" ")
        cmd = head.lower()
        arg = raw_arg.strip()
        handlers = {
            "/help": self._help,
            "/keys": self._keys,
            "/select": self._select,
            "/pick": self._select,
            "/nav": self._nav,
            "/agents": self._nav,
            "/browse": self._nav,
            "/model": self._model,
            "/models": self._model,
            "/effort": self._effort,
            "/reasoning": self._effort,
            "/turns": self._turns,
            "/timeout": self._timeout,
            "/delegate": self._delegate,
            "/swarm": self._swarm,
            "/delegations": self._delegations,
            "/tree": self._delegations,
            "/children": self._delegations,
            "/trace": self._trace,
            "/inspect": self._trace,
            "/obs": self._trace,
            "/zoom": self._zoom,
            "/session": self._session,
            "/sessions": self._session,
            "/title": self._title,
            "/tail": self._tail,
            "/stats": self._stats,
            "/auth": self._auth,
            "/compact": self._compact,
            "/clear": self._clear,
            "/exit": self._exit,
            "/quit": self._exit,
        }
        handler = handlers.get(cmd)
        if handler is not None:
            return handler(arg, session)
        matches = tuple(spec for spec in SLASH_COMMANDS if spec.name.startswith(cmd))
        if matches:
            pairs = tuple((spec.usage, spec.summary) for spec in matches)
            rows = (f"matching commands for {cmd}:", *self.renderer.suggestions_lines(pairs))
            return CommandOutcome(session=session, lines=rows)
        raise PhiError(f"unknown command `{cmd}` (try /help)")

    def _help(self, _arg: str, session: SessionRecord) -> CommandOutcome:
        pairs = tuple((spec.usage, spec.summary) for spec in SLASH_COMMANDS)
        lines = (
            *self.renderer.suggestions_lines(pairs),
            "",
            *self.renderer.editor_help_lines(),
        )
        return CommandOutcome(session=session, lines=lines)

    def _keys(self, _arg: str, session: SessionRecord) -> CommandOutcome:
        return CommandOutcome(session=session, lines=self.renderer.editor_help_lines())

    def _turns(self, arg: str, session: SessionRecord) -> CommandOutcome:
        if not arg:
            return CommandOutcome(
                session=session,
                lines=("set turn budget with `/turns <N>` (e.g. `/turns 200`)",),
            )
        if not arg.isdigit() or int(arg) < 1:
            raise PhiError(f"invalid turn limit `{arg}`; provide a positive integer")
        value = int(arg)
        return CommandOutcome(
            session=session,
            lines=(f"max turns per prompt set to {value}",),
            max_turns=value,
        )

    def _timeout(self, arg: str, session: SessionRecord) -> CommandOutcome:
        if not arg:
            return CommandOutcome(
                session=session,
                lines=("set per-turn REPL timeout with `/timeout <seconds>` (e.g. `/timeout 600`)",),
            )
        try:
            seconds = float(arg)
        except ValueError as exc:
            raise PhiError(f"invalid timeout `{arg}`; provide positive seconds") from exc
        if seconds <= 0:
            raise PhiError(f"invalid timeout `{arg}`; provide positive seconds")
        return CommandOutcome(
            session=session,
            lines=(f"per-turn REPL timeout set to {seconds:.0f}s",),
            timeout_seconds=seconds,
        )

    def _delegate(self, arg: str, session: SessionRecord) -> CommandOutcome:
        if not arg:
            raise PhiError("usage: /delegate <task>")
        return CommandOutcome(session=session, lines=(), delegate_tasks=(arg,))

    def _swarm(self, arg: str, session: SessionRecord) -> CommandOutcome:
        tasks = tuple(part.strip() for part in arg.split(";") if part.strip())
        if not tasks:
            raise PhiError("usage: /swarm <task1> ; <task2> [; ...]")
        return CommandOutcome(session=session, lines=(), delegate_tasks=tasks)

    @staticmethod
    def _find_delegation(arg: str, delegations: list[DelegationRecord]) -> DelegationRecord:
        if arg.isdigit():
            idx = int(arg) - 1
            if 0 <= idx < len(delegations):
                return delegations[idx]
        matches = [rec for rec in delegations if rec.delegation_id.startswith(arg)]
        if len(matches) == 1:
            return matches[0]
        raise PhiError(f"delegation `{arg}` not found (run /delegations to list)")

    def _zoom(self, arg: str, session: SessionRecord) -> CommandOutcome:
        levels = (TraceZoom.COMPACT, TraceZoom.NORMAL, TraceZoom.VERBOSE)
        if not arg:
            if self.selector is not None:
                labels = tuple(f"  {lvl!s:<8} {ZOOM_NOTES[lvl]}" for lvl in levels)
                chosen = self.selector.choose("Select live observability zoom (Ctrl+O live)", labels, 1)
                if chosen is None:
                    return CommandOutcome(session=session, lines=("selection cancelled",))
                level = levels[chosen]
                return CommandOutcome(session=session, lines=(f"live zoom set to {level}",), zoom=level)
            choices = ", ".join(f"{lvl} ({idx})" for idx, lvl in enumerate(levels))
            return CommandOutcome(
                session=session,
                lines=(f"set live observability zoom with `/zoom <level>` ({choices})",),
            )
        level = TraceZoom.parse(arg)
        return CommandOutcome(session=session, lines=(f"live zoom set to {level}",), zoom=level)

    def _trace_nodes(
        self,
        session: SessionRecord,
    ) -> list[tuple[str, str, DelegationStep | DelegationRecord | None]]:
        latest = session.exchanges[-1]
        nodes: list[tuple[str, str, DelegationStep | DelegationRecord | None]] = [
            ("overview", f"▼ overview ({len(latest.steps)} turns, {len(session.delegations)} delegations)", None)
        ]
        for step in latest.steps:
            icon = "✗" if step.error.strip() else "⚙"
            head = next((r.strip() for r in step.code.splitlines() if r.strip()), "python")[:42]
            nodes.append(("step", f"  ├─ {icon} t{step.turn}  {head}", step))
        for rec in session.delegations:
            nodes.append(
                (
                    "delegation",
                    f"  ├─ ↳ d{rec.depth} {rec.delegation_id} [{rec.backend_spec}] {rec.task[:38]}",
                    rec,
                )
            )
        return nodes

    def _open_trace_node(
        self,
        kind: str,
        target: DelegationStep | DelegationRecord | None,
        session: SessionRecord,
    ) -> CommandOutcome:
        if kind == "step" and isinstance(target, DelegationStep):
            return CommandOutcome(session=session, lines=self.renderer.step_detail(target))
        if kind == "delegation" and isinstance(target, DelegationRecord):
            return CommandOutcome(session=session, lines=self.renderer.delegation_detail(target))
        return CommandOutcome(
            session=session,
            lines=self.renderer.trace_tree(session.exchanges[-1], session.delegations),
        )

    def _trace(self, arg: str, session: SessionRecord) -> CommandOutcome:
        if not session.exchanges:
            return CommandOutcome(session=session, lines=("(no execution trace yet)",))
        latest = session.exchanges[-1]
        if arg:
            if not arg.isdigit() or not (1 <= int(arg) <= len(latest.steps)):
                raise PhiError(f"turn `{arg}` not found (1..{len(latest.steps)})")
            return CommandOutcome(
                session=session,
                lines=self.renderer.step_detail(latest.steps[int(arg) - 1]),
            )
        if self.selector is None:
            return CommandOutcome(
                session=session,
                lines=self.renderer.trace_tree(latest, session.delegations),
            )
        nodes = self._trace_nodes(session)
        chosen = self.selector.choose(
            "Execution Trace (select node to zoom in)",
            tuple(label for _, label, _ in nodes),
            0,
        )
        if chosen is None:
            return CommandOutcome(session=session, lines=("selection cancelled",))
        kind, _, target = nodes[chosen]
        return self._open_trace_node(kind, target, session)

    def _delegations(self, arg: str, session: SessionRecord) -> CommandOutcome:
        records = session.delegations
        if not records:
            return CommandOutcome(session=session, lines=self.renderer.delegations_table(records))
        if arg:
            found = self._find_delegation(arg, records)
            return CommandOutcome(session=session, lines=self.renderer.delegation_detail(found))
        if self.selector is not None:
            labels = tuple(
                f"d{rec.depth} {rec.delegation_id} [{rec.backend_spec}] "
                f"{rec.task.splitlines()[0][:44]}"
                for rec in records
            )
            chosen = self.selector.choose("Explore delegated session", labels, len(records) - 1)
            if chosen is None:
                return CommandOutcome(session=session, lines=("selection cancelled",))
            return CommandOutcome(
                session=session,
                lines=self.renderer.delegation_detail(records[chosen]),
            )
        return CommandOutcome(session=session, lines=self.renderer.delegations_table(records))

    def _switch_model(self, spec: str, session: SessionRecord) -> CommandOutcome:
        backend, resolved = self.registry.resolve(spec)
        canonical = f"{backend.provider}:{resolved or 'default'}"
        window = self.registry.context_window(canonical)
        updated = session.model_copy(
            update={
                "backend_spec": canonical,
                "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "stats": session.stats.model_copy(update={"context_window": window}),
            }
        )
        self.store.save(updated)
        return CommandOutcome(
            session=updated,
            lines=(f"switched model to {canonical} (context window: {window:,})",),
        )

    def _pick_provider(self, active_provider: str) -> str | None:
        if self.selector is None:
            return None
        providers = self.registry.providers()
        statuses = {item.provider: item for item in self.registry.statuses()}
        labels = tuple(
            f"{'*' if name == active_provider else ' '} {name:<12} "
            f"[{'ready' if statuses[name].available else 'off':<5}]  {statuses[name].detail}"
            for name in providers
        )
        current = providers.index(active_provider) if active_provider in providers else 0
        chosen = self.selector.choose("Select provider (open-first)", labels, current)
        return None if chosen is None else providers[chosen]

    def _pick_model_for_provider(self, provider: str, active_spec: str) -> str | None:
        if self.selector is None:
            return None
        models = self.registry.models_for(provider)
        labels = [
            f"{'*' if entry.spec == active_spec else ' '} {entry.spec:<38} "
            f"[{'open' if entry.open_weights else 'prop'}] "
            f"ctx={self.renderer.format_tokens(entry.context_window):<6} {entry.note}"
            for entry in models
        ]
        labels.append(f"  {CUSTOM_MODEL_LABEL}")
        specs = [entry.spec for entry in models]
        current = specs.index(active_spec) if active_spec in specs else 0
        chosen = self.selector.choose(f"Select model ({provider})", tuple(labels), current)
        if chosen is None:
            return None
        if chosen == len(models):
            custom = self.selector.prompt_text(f"model slug for {provider}")
            return f"{provider}:{custom}" if custom else None
        return models[chosen].spec

    def _pick_effort(self, current_effort: Effort) -> Effort | None:
        if self.selector is None:
            return None
        labels = tuple(
            f"{'*' if level is current_effort else ' '} {level!s:<8} {EFFORT_NOTES[level]}"
            for level in EFFORT_LEVELS
        )
        current = EFFORT_LEVELS.index(current_effort)
        chosen = self.selector.choose("Select reasoning effort", labels, current)
        return None if chosen is None else EFFORT_LEVELS[chosen]

    def _select(self, _arg: str, session: SessionRecord) -> CommandOutcome:
        if self.selector is None:
            return CommandOutcome(
                session=session,
                lines=(
                    "interactive selector requires a TTY; "
                    "use `/model provider:model` and `/effort low|medium|high|max`",
                ),
            )
        active_provider = session.backend_spec.partition(":")[0]
        provider = self._pick_provider(active_provider)
        if provider is None:
            return CommandOutcome(session=session, lines=("selection cancelled",))
        spec = self._pick_model_for_provider(provider, session.backend_spec)
        if spec is None:
            return CommandOutcome(session=session, lines=("selection cancelled",))
        effort = self._pick_effort(session.effort)
        if effort is None:
            return CommandOutcome(session=session, lines=("selection cancelled",))
        backend, resolved = self.registry.resolve(spec)
        canonical = f"{backend.provider}:{resolved or 'default'}"
        window = self.registry.context_window(canonical)
        updated = session.model_copy(
            update={
                "backend_spec": canonical,
                "effort": effort,
                "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "stats": session.stats.model_copy(update={"context_window": window}),
            }
        )
        self.store.save(updated)
        return CommandOutcome(
            session=updated,
            lines=(f"selected {canonical} (effort: {effort}, context window: {window:,})",),
        )

    def _model(self, arg: str, session: SessionRecord) -> CommandOutcome:
        if arg:
            return self._switch_model(arg, session)
        if self.selector is not None:
            active_provider = session.backend_spec.partition(":")[0]
            provider = self._pick_provider(active_provider)
            spec = (
                None
                if provider is None
                else self._pick_model_for_provider(provider, session.backend_spec)
            )
            if spec is None:
                return CommandOutcome(session=session, lines=("selection cancelled",))
            return self._switch_model(spec, session)
        ready = {s.provider for s in self.registry.statuses() if s.available}
        rows = self.renderer.models_table(self.registry.catalog(), session.backend_spec, ready)
        return CommandOutcome(session=session, lines=rows)

    def _set_effort(self, level: Effort, session: SessionRecord) -> CommandOutcome:
        updated = session.model_copy(
            update={
                "effort": level,
                "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
        )
        self.store.save(updated)
        return CommandOutcome(session=updated, lines=(f"effort set to {level}",))

    def _effort(self, arg: str, session: SessionRecord) -> CommandOutcome:
        choices = ", ".join(str(level) for level in EFFORT_LEVELS)
        if not arg:
            if self.selector is not None:
                picked = self._pick_effort(session.effort)
                if picked is None:
                    return CommandOutcome(session=session, lines=("selection cancelled",))
                return self._set_effort(picked, session)
            return CommandOutcome(
                session=session,
                lines=(f"current effort: {session.effort} (choices: {choices})",),
            )
        try:
            level = Effort(arg.lower())
        except ValueError as exc:
            raise PhiError(f"invalid effort `{arg}`; choose from: {choices}") from exc
        return self._set_effort(level, session)

    def _title(self, arg: str, session: SessionRecord) -> CommandOutcome:
        if not arg:
            loc = session.location_label() or "-"
            return CommandOutcome(
                session=session,
                lines=(
                    f"title: {session.title or '(untitled)'}  "
                    f"workspace: {loc}  status: {session.status}",
                ),
            )
        updated = session.model_copy(
            update={
                "title": arg[:60],
                "title_pinned": True,
                "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
        )
        self.store.save(updated)
        return CommandOutcome(session=updated, lines=(f"session title set to `{updated.title}`",))

    def _tail(self, arg: str, session: SessionRecord) -> CommandOutcome:
        if not arg:
            return CommandOutcome(session=session, lines=self.renderer.session_tail(session))
        if not arg.isdigit() or int(arg) < 1:
            raise PhiError(f"invalid tail count `{arg}`; provide a positive integer")
        return CommandOutcome(
            session=session,
            lines=self.renderer.session_tail(session, count=int(arg)),
        )

    def _resume_outcome(self, loaded: SessionRecord) -> CommandOutcome:
        summary = (
            f"resumed session {loaded.session_id} "
            f"({loaded.stats.turns} exchanges, {loaded.backend_spec})"
        )
        return CommandOutcome(
            session=loaded,
            lines=(summary, *self.renderer.session_tail(loaded)),
        )

    @staticmethod
    def _session_preview(rec: SessionRecord) -> str:
        if rec.title:
            return rec.title[:40]
        if not rec.exchanges:
            return "(empty)"
        return rec.exchanges[-1].prompt.splitlines()[0][:40]

    def _format_session_row(self, rec: SessionRecord, *, marker: str) -> str:
        loc = rec.location_label() or "-"
        age = self.renderer.format_age(rec.updated_at)
        return (
            f"{marker} {rec.session_id}  {loc:<16} {self._session_preview(rec):<32} "
            f"t={rec.stats.turns:<2} d={len(rec.delegations):<2} {rec.status:<6} {age}"
        )

    def _pick_session(self, session: SessionRecord) -> CommandOutcome:
        sessions = self.store.list_sessions()
        if not sessions or self.selector is None:
            return CommandOutcome(
                session=session,
                lines=self.renderer.sessions_table(sessions, session.session_id),
            )
        labels = tuple(
            self._format_session_row(
                rec,
                marker="*" if rec.session_id == session.session_id else " ",
            )
            for rec in sessions
        )
        ids = [rec.session_id for rec in sessions]
        current = ids.index(session.session_id) if session.session_id in ids else 0
        chosen = self.selector.choose("Select session to resume", labels, current)
        if chosen is None:
            return CommandOutcome(session=session, lines=("selection cancelled",))
        return self._resume_outcome(sessions[chosen])

    def _nav_entries(
        self,
        session: SessionRecord,
    ) -> list[tuple[str, str, SessionRecord | DelegationRecord]]:
        loc = session.location_label() or "-"
        entries: list[tuple[str, str, SessionRecord | DelegationRecord]] = [
            (
                "active",
                f"● active   {loc} · {self._session_preview(session)} "
                f"({len(session.exchanges)} exchanges)",
                session,
            )
        ]
        for rec in session.delegations:
            task_preview = rec.task.splitlines()[0][:40]
            entries.append(
                (
                    "delegation",
                    f"  ↳ d{rec.depth} {rec.delegation_id} [{rec.backend_spec}] {task_preview}",
                    rec,
                )
            )
        for other in self.store.list_sessions():
            if other.session_id == session.session_id:
                continue
            entries.append(("session", self._format_session_row(other, marker="◷"), other))
        return entries

    def _open_nav_choice(
        self,
        kind: str,
        target: SessionRecord | DelegationRecord,
        session: SessionRecord,
    ) -> CommandOutcome:
        if kind == "delegation" and isinstance(target, DelegationRecord):
            return CommandOutcome(session=session, lines=self.renderer.delegation_detail(target))
        if kind == "session" and isinstance(target, SessionRecord):
            return self._resume_outcome(target)
        return CommandOutcome(session=session, lines=self.renderer.session_tail(session))

    def _nav(self, arg: str, session: SessionRecord) -> CommandOutcome:
        if arg.lower() == "sessions":
            return self._session("", session)
        if arg.lower() == "delegations":
            return self._delegations("", session)
        entries = self._nav_entries(session)
        if self.selector is None:
            return CommandOutcome(session=session, lines=tuple(label for _, label, _ in entries))
        labels = tuple(label for _, label, _ in entries)
        chosen = self.selector.choose("Agent & Session Navigator", labels, 0)
        if chosen is None:
            return CommandOutcome(session=session, lines=("selection cancelled",))
        kind, _, target = entries[chosen]
        return self._open_nav_choice(kind, target, session)

    def _session(self, arg: str, session: SessionRecord) -> CommandOutcome:
        if not arg:
            return self._pick_session(session)
        if arg == "new":
            window = self.registry.context_window(session.backend_spec)
            fresh = self.store.create(session.backend_spec, session.effort, window)
            return CommandOutcome(session=fresh, lines=(f"started new session {fresh.session_id}",))
        loaded = self.store.load(arg, current_id=session.session_id)
        return self._resume_outcome(loaded)

    def _stats(self, _arg: str, session: SessionRecord) -> CommandOutcome:
        return CommandOutcome(session=session, lines=self.renderer.stats_report(session))

    def _auth(self, _arg: str, session: SessionRecord) -> CommandOutcome:
        return CommandOutcome(
            session=session,
            lines=self.renderer.auth_table(self.registry.auth_statuses()),
        )

    def _compact(self, _arg: str, session: SessionRecord) -> CommandOutcome:
        dropped = len(session.messages)
        compacted = session.model_copy(
            update={
                "messages": [],
                "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
        )
        self.store.save(compacted)
        return CommandOutcome(
            session=compacted,
            lines=(
                f"compacted message prefix ({dropped} raw message(s) cleared; "
                f"{len(compacted.exchanges)} exchange(s) retained as summary context)",
            ),
        )

    def _clear(self, _arg: str, session: SessionRecord) -> CommandOutcome:
        cleared = session.model_copy(
            update={
                "exchanges": [],
                "messages": [],
                "delegations": [],
                "stats": SessionStats(context_window=session.stats.context_window),
                "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
        )
        self.store.save(cleared)
        return CommandOutcome(session=cleared, lines=(f"cleared session {cleared.session_id}",))

    def _exit(self, _arg: str, session: SessionRecord) -> CommandOutcome:
        self.store.save(session)
        return CommandOutcome(session=session, lines=("bye.",), should_exit=True)
