"""Pure-stdlib ANSI TUI renderer: layout, flight-panel, telemetry, tables, and trace trees."""

import json
import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as distribution_version

from phi.backends.auth import AuthStatus
from phi.backends.registry import ModelInfo
from phi.core.models import Usage
from phi.tui.markdown import DEFAULT_THEME, Highlighter, MarkdownRenderer, Theme
from phi.tui.session import DelegationRecord, DelegationStep, Exchange, SessionRecord
from phi.tui.spiral import DEFAULT_SPIRAL, GLYPHS, SpiralTone
from phi.tui.vocab import TUI_CONST, Hotkey

METER_WIDTH = 10
BANNER_SPIRAL_MIN_WIDTH = 72
UNKNOWN_VERSION = "dev"
MAX_ERROR_CHARS = 600
MAX_ERROR_LINES = 6
EDITOR_KEYS_HELP: tuple[tuple[str, str], ...] = (
    ("← / →", "Move cursor one character left / right."),
    ("Ctrl+← / Ctrl+→", "Jump cursor one word left / right (Alt+B / Alt+F)."),
    ("Home / End", "Jump to start / end of line (Ctrl+A / Ctrl+E)."),
    ("Ctrl+W / Alt+Bksp", "Delete word left of cursor."),
    ("Ctrl+Del / Alt+D", "Delete word right of cursor."),
    ("Ctrl+U / Ctrl+K", "Clear line before / after cursor."),
    ("↑ / ↓", "Navigate persistent command history."),
    ("Tab", "Complete or cycle `/` commands, arguments, and `@folder/file`."),
    (f"{Hotkey.ZOOM} (run)", "Cycle live execution zoom (`compact` → `normal` → `verbose`)."),
    (
        f"{Hotkey.INSPECT} / d (run)",
        "Inspect live running or completed delegated sessions (`d` paused).",
    ),
    (f"{Hotkey.STEER} / s (run)", "Steer the active run live without aborting (`s` while paused)."),
    (f"{Hotkey.PAUSE} (run)", "Pause or resume the active run cleanly."),
    (
        f"{Hotkey.CANCEL_CHILDREN} (run)",
        "Cancel delegated / swarm children while keeping root alive.",
    ),
    (
        f"{Hotkey.STOP} (run / x2)",
        f"Stop current turn (press twice or {Hotkey.KILL} for emergency kill).",
    ),
    ("Ctrl+C / Ctrl+D", "Cancel current prompt line / exit phi on empty line."),
)


@dataclass(frozen=True, slots=True)
class LiveMetrics:
    """In-flight activity, action bar hints, workspace/branch, and mid-turn tokens for FlightPanel."""

    activity: str = ""
    usage: Usage = field(default_factory=Usage)
    last_prompt_tokens: int = 0
    workspace: str = ""
    action_hint: str = ""
    steering_queued: int = 0


@dataclass(frozen=True, slots=True)
class TuiRenderer:
    """Renders headers, status bars, responses, suggestions, pickers, and command tables."""

    color: bool = True
    theme: Theme = DEFAULT_THEME

    @property
    def highlighter(self) -> Highlighter:
        """Return a Highlighter bound to this renderer's color setting and Theme."""
        return Highlighter(color=self.color, theme=self.theme)

    @property
    def markdown(self) -> MarkdownRenderer:
        """Return a MarkdownRenderer bound to this renderer's color setting, Theme, and width."""
        return MarkdownRenderer(color=self.color, theme=self.theme, width=self.term_width())

    def _style(self, text: str, code: str) -> str:
        return f"{code}{text}{self.theme.reset}" if self.color else text

    @staticmethod
    def format_age(iso_timestamp: str) -> str:
        """Render a compact relative age (`just now`, `5m`, `2h`, `3d`) from an ISO timestamp."""
        if not iso_timestamp:
            return "-"
        try:
            then = datetime.fromisoformat(iso_timestamp)
        except ValueError:
            return "-"
        delta = max(0, int((datetime.now(UTC) - then).total_seconds()))
        if delta < 60:
            return "now"
        if delta < 3600:
            return f"{delta // 60}m"
        if delta < 86400:
            return f"{delta // 3600}h"
        return f"{delta // 86400}d"

    @staticmethod
    def phi_version() -> str:
        """Return the installed phi package version, or a dev fallback when running uninstalled."""
        try:
            return distribution_version("phi")
        except PackageNotFoundError:
            return UNKNOWN_VERSION

    @staticmethod
    def format_tokens(count: int) -> str:
        """Format a token count compactly (e.g., 950, 1.4k, 1.0M)."""
        if count >= 1_000_000:
            return f"{count / 1_000_000:.1f}M"
        if count >= 1_000:
            return f"{count / 1_000:.1f}k"
        return str(count)

    @staticmethod
    def meter(fraction: float, width: int = METER_WIDTH) -> str:
        """Render a fixed-width bar representing a fraction in [0.0, 1.0]."""
        clamped = max(0.0, min(1.0, fraction))
        filled = round(clamped * width)
        return "[" + "#" * filled + "-" * (width - filled) + "]"

    def prompt_prefix(self) -> str:
        """Render the styled interactive input prompt marker."""
        return self._style(GLYPHS.prompt, self.theme.gold)

    def _style_spiral_spans(self, spans: tuple[tuple[str, SpiralTone], ...]) -> str:
        tone_styles = {
            SpiralTone.FRAME: self.theme.dim,
            SpiralTone.CUT: self.theme.dim,
            SpiralTone.OUTER: self.theme.arg,
            SpiralTone.INNER: self.theme.gold,
            SpiralTone.EMPTY: "",
        }
        return "".join(
            self._style(text, tone_styles[tone]) if tone_styles[tone] else text
            for text, tone in spans
        )

    def _format_key_pairs(self, pairs: tuple[tuple[Hotkey, str], ...]) -> str:
        sep = self._style(" · ", self.theme.dim)
        return sep.join(f"{self._style(key, self.theme.arg)} {desc}" for key, desc in pairs)

    def _banner_info_rows(self, session: SessionRecord) -> tuple[str, ...]:
        mark = (
            f"{self._style(f'{GLYPHS.phi} phi', self.theme.gold)} "
            f"{self._style(f'v{self.phi_version()}', self.theme.dim)}"
        )
        tagline = self._style("composable recursive AI harness", self.theme.accent)
        ratio = self._style(
            f"{GLYPHS.phi} = 1 + 1/{GLYPHS.phi} · open models first · "
            "isolated REPL · algebraic hooks",
            self.theme.dim,
        )
        cmds = " ".join(self._style(cmd, self.theme.command) for cmd in TUI_CONST.banner_commands)
        nav_keys = self._format_key_pairs(TUI_CONST.banner_nav_keys)
        live_keys = self._format_key_pairs(TUI_CONST.banner_live_keys)
        short_id = session.session_id.rsplit("-", 1)[-1]
        spec_line = (
            f"{self._style('spec', self.theme.dim)}  "
            f"{self._style(session.backend_spec, self.theme.bold)} · "
            f"{self._style(str(session.effort), self.theme.builtin)} · "
            f"{self._style(f'sess:{short_id}', self.theme.dim)}"
        )
        return (
            "",
            f"{mark}  {tagline}",
            ratio,
            "",
            f"{self._style('cmds', self.theme.dim)}  {cmds}",
            f"{self._style('keys', self.theme.dim)}  {nav_keys}",
            f"{self._style('live', self.theme.dim)}  {live_keys}",
            spec_line,
            "",
        )

    def banner(
        self,
        session: SessionRecord,
        *,
        show_status: bool = True,
        width: int | None = None,
    ) -> str:
        """Render the golden-spiral launch intro and optional inline status bar (non-TTY)."""
        cols = self.term_width() if width is None else width
        info = self._banner_info_rows(session)
        if cols >= BANNER_SPIRAL_MIN_WIDTH:
            spiral = DEFAULT_SPIRAL.framed_spans()
            lines = [
                f"{self._style_spiral_spans(spans)}  {text}"
                if text
                else self._style_spiral_spans(spans)
                for spans, text in zip(spiral, info, strict=True)
            ]
        else:
            lines = [info[1], f"  {info[4]}", f"  {info[5]}", f"  {info[6]}"]
        if show_status:
            lines.append(self.status_bar(session))
        return "\n".join(lines)

    def flight_panel(
        self,
        session: SessionRecord,
        width: int,
        live: LiveMetrics | None = None,
    ) -> str:
        """Render a single full-width pinned bottom flight-panel line with live telemetry."""
        stats = session.stats
        metrics = live or LiveMetrics()
        in_tok = stats.input_tokens + metrics.usage.input_tokens
        out_tok = stats.output_tokens + metrics.usage.output_tokens
        cached = stats.cached_tokens + metrics.usage.cached_tokens
        last_in = metrics.last_prompt_tokens or stats.last_prompt_tokens
        ctx_frac = min(1.0, last_in / max(1, stats.context_window))
        cache_rate = min(1.0, cached / in_tok) if in_tok > 0 else 0.0
        ctx_prefix = "~" if (not metrics.last_prompt_tokens and stats.estimated_context) else ""
        parts = [metrics.activity or GLYPHS.ready]
        if metrics.workspace:
            parts.append(metrics.workspace)
        parts.extend(
            [
                session.backend_spec,
                str(session.effort),
                f"tok {self.format_tokens(in_tok + out_tok)}",
                f"ctx {ctx_prefix}{ctx_frac * 100:.1f}% {self.meter(ctx_frac)}",
                f"cache {cache_rate * 100:.0f}%",
            ]
        )
        if metrics.steering_queued > 0:
            parts.append(f"steer:{metrics.steering_queued}")
        if session.delegations:
            parts.append(f"deleg {len(session.delegations)}")
        parts.append(f"sess:{session.session_id.rsplit('-', 1)[-1]}")
        raw = self.fit(" " + " │ ".join(parts) + " ", width)
        # Never pad trailing spaces past raw: terminal zoom/reflow wraps padded bars into ghost rows.
        return self._style(raw, "\x1b[7m")

    def action_bar(self, width: int, live: LiveMetrics | None = None) -> str:
        """Render the bottom action-hint row showing live execution hotkeys or idle commands."""
        metrics = live or LiveMetrics()
        text = metrics.action_hint or TUI_CONST.idle_action_hint()
        raw = self.fit(f" {text}", width)
        return self._style(raw, self.theme.dim)

    def status_bar(self, session: SessionRecord) -> str:
        """Render the compact single-line telemetry bar showing model, effort, tokens, ctx, cache."""
        stats = session.stats
        ctx_prefix = "~" if stats.estimated_context else ""
        ctx_pct = f"{ctx_prefix}{stats.context_fraction * 100:.1f}%"
        cache_pct = f"{stats.cache_hit_rate * 100:.0f}%"
        tok = (
            f"{self.format_tokens(stats.total_tokens)} "
            f"(in {self.format_tokens(stats.input_tokens)} / "
            f"out {self.format_tokens(stats.output_tokens)})"
        )
        parts = [
            f"model: {self._style(session.backend_spec, self.theme.bold)}",
            f"effort: {self._style(str(session.effort), self.theme.builtin)}",
            f"session: {session.session_id}",
            f"tok: {tok}",
            f"ctx: {ctx_pct} {self.meter(stats.context_fraction)}",
            f"cache: {cache_pct}",
        ]
        return self._style(" | ".join(parts), self.theme.dim)

    @staticmethod
    def _maybe_decode_json(value: object) -> object:
        if not isinstance(value, str):
            return value
        stripped = value.strip()
        if not stripped or stripped[0] not in "{[":
            return value
        try:
            decoded: object = json.loads(stripped)
        except json.JSONDecodeError:
            return value
        return decoded if isinstance(decoded, (dict, list)) else value

    @classmethod
    def _format_entry(cls, label: str, val: object, indent: int) -> list[str]:
        pad = " " * indent
        if isinstance(val, (dict, list, tuple)):
            return [f"{pad}{label}:", *cls._format_node(val, indent + 2)]
        if isinstance(val, str) and "\n" in val:
            return [f"{pad}{label}:", *(f"{pad}  {sub}" for sub in val.splitlines())]
        scalar = "" if val is None else str(val)
        return [f"{pad}{label}: {scalar}"]

    @classmethod
    def _format_mapping(cls, mapping: dict[object, object], indent: int) -> list[str]:
        if not mapping:
            return [f"{' ' * indent}(empty)"]
        lines: list[str] = []
        for raw_key, val in mapping.items():
            lines.extend(cls._format_entry(str(raw_key).replace("_", " "), val, indent))
        return lines

    @classmethod
    def _format_sequence(cls, items: list[object] | tuple[object, ...], indent: int) -> list[str]:
        if not items:
            return [f"{' ' * indent}(none)"]
        pad = " " * indent
        lines: list[str] = []
        for item in items:
            if isinstance(item, (dict, list, tuple)):
                nested = cls._format_node(item, indent + 2)
                if nested:
                    lines.append(f"{pad}- {nested[0].lstrip()}")
                    lines.extend(nested[1:])
            else:
                scalar = "" if item is None else str(item)
                lines.append(f"{pad}- {scalar}")
        return lines

    @classmethod
    def _format_node(cls, value: object, indent: int = 0) -> list[str]:
        if isinstance(value, dict):
            return cls._format_mapping(value, indent)
        if isinstance(value, (list, tuple)):
            return cls._format_sequence(value, indent)
        return ["" if value is None else str(value)]

    @classmethod
    def format_value(cls, value: object) -> str:
        """Render a Python/JSON value (dict, list, JSON string, or text) into readable text."""
        decoded = cls._maybe_decode_json(value)
        if isinstance(decoded, (dict, list, tuple)):
            return "\n".join(cls._format_node(decoded))
        return "" if decoded is None else str(decoded)

    def answer(self, text: str) -> str:
        """Format a model answer block through the minimal terminal MarkdownRenderer."""
        prefix = self._style(GLYPHS.answer, f"{self.theme.bold}{self.theme.ok}")
        body = self.markdown.render(text)
        sep = "\n" if "\n" in text else " "
        return f"{prefix}{sep}{body}"

    def prompt_verification(
        self,
        prompt: str,
        backend_spec: str,
        effort: str,
        previews: tuple[tuple[str, str], ...] = (),
    ) -> tuple[str, ...]:
        """Render an immediate start-of-run verification block showing task, backend, and `@file` previews."""
        head = self.fit(prompt.splitlines()[0].strip() if prompt.strip() else "", 88)
        meta = f"[{backend_spec} · {effort}]"
        lines = [
            f"{self._style('▸ task', self.theme.dim)}  {head}  {self._style(meta, self.theme.dim)}"
        ]
        for ref, snippet in previews:
            lines.append(self._style(f"  @{ref}:", self.theme.builtin))
            for row in snippet.splitlines():
                lines.append(self._style(f"  │ {self.fit(row, 96)}", self.theme.dim))
        return tuple(lines)

    def repl_output(self, stdout: str, max_lines: int = 12) -> str:
        """Format bounded intermediate REPL stdout so executed output never drowns the answer."""
        raw_lines = stdout.rstrip().splitlines()
        clipped = (
            raw_lines[-max_lines:] if max_lines > 0 and len(raw_lines) > max_lines else raw_lines
        )
        omitted = len(raw_lines) - len(clipped)
        header = self._style(
            f"{GLYPHS.exec} output ({omitted} earlier line(s) omitted):"
            if omitted
            else f"{GLYPHS.exec} output:",
            self.theme.dim,
        )
        lines = [self._style(f"  │ {line}", self.theme.dim) for line in clipped]
        return "\n".join([header, *lines])

    def editor_help_lines(self) -> tuple[str, ...]:
        """Render terminal line-editor keyboard shortcuts for `/help` and `/keys`."""
        header = self._style("editor shortcuts:", self.theme.accent)
        rows = [
            f"  {self._style(f'{shortcut:<20}', self.theme.arg)} {self._style(desc, self.theme.dim)}"
            for shortcut, desc in EDITOR_KEYS_HELP
        ]
        return (header, *rows)

    def error(self, message: str) -> str:
        """Format a bounded inline domain or command error so huge dumps never flood the TUI."""
        prefix = self._style("error:", self.theme.err)
        lines = message.splitlines() or [message]
        if len(lines) > MAX_ERROR_LINES:
            omitted = len(lines) - MAX_ERROR_LINES
            clipped = "\n".join([*lines[:MAX_ERROR_LINES], f"… (+{omitted} more line(s))"])
        else:
            clipped = message
        if len(clipped) > MAX_ERROR_CHARS:
            clipped = f"{clipped[: MAX_ERROR_CHARS - 14]}… (truncated)"
        return f"{prefix} {clipped}"

    @staticmethod
    def term_width() -> int:
        """Return safe single-line render width in columns for the current terminal."""
        return max(40, shutil.get_terminal_size((100, 24)).columns - 1)

    @staticmethod
    def fit(text: str, width: int) -> str:
        """Clip text with an ellipsis when it exceeds width visible columns."""
        return f"{text[: width - 1]}…" if len(text) > width else text

    @staticmethod
    def code_preview(code: str, fallback: str = "python") -> str:
        """Pick the first substantive Python statement, skipping leading imports and comments."""
        first = ""
        for raw in code.splitlines():
            line = raw.strip()
            if not line:
                continue
            if not first:
                first = line
            if not line.startswith(("#", "import ", "from ")):
                return line
        return first or fallback

    def suggestions_lines(
        self,
        items: tuple[tuple[str, str], ...],
        selected: int = -1,
    ) -> tuple[str, ...]:
        """Render single-row prefix-matching commands/files clipped to terminal width."""
        width = self.term_width()
        label_w = min(28, max(14, width // 3))
        desc_w = max(8, width - label_w - 6)
        rows: list[str] = []
        for idx, (label, desc) in enumerate(items):
            clipped_label = self.fit(label, label_w)
            clipped_desc = self.fit(desc, desc_w)
            if idx == selected:
                line = self.fit(f"  > {clipped_label:<{label_w}} {clipped_desc}", width)
                rows.append(self._style(line, self.theme.selected))
            else:
                styled_label = self._style(f"{clipped_label:<{label_w}}", self.theme.command)
                rows.append(f"    {styled_label} {self._style(clipped_desc, self.theme.dim)}")
        return tuple(rows)

    def picker_lines(
        self,
        title: str,
        options: tuple[str, ...],
        cursor: int,
    ) -> tuple[str, ...]:
        """Render a single-row-safe arrow-key selection menu with active cursor highlight."""
        width = self.term_width()
        header = self._style(self.fit(title, width), self.theme.accent)
        hint = self._style(
            self.fit(
                "  ↑/↓ move · PgUp/PgDn page · Home/End · Enter select · Esc cancel",
                width,
            ),
            self.theme.dim,
        )
        rows = [header]
        for idx, label in enumerate(options):
            text = self.fit(f"  > {label}" if idx == cursor else f"    {label}", width)
            rows.append(self._style(text, self.theme.selected) if idx == cursor else text)
        rows.append(hint)
        return tuple(rows)

    def stats_report(self, session: SessionRecord) -> tuple[str, ...]:
        """Render a detailed multi-line stats table for `/stats`."""
        stats = session.stats
        ctx_prefix = "~" if stats.estimated_context else ""
        lines = [self._style(f"session {session.session_id}", self.theme.bold)]
        if session.title:
            lines.append(f"  title:         {session.title}")
        if session.pwd:
            loc = f"{session.pwd} ({session.branch})" if session.branch else session.pwd
            lines.append(f"  workspace:     {loc}")
        lines.extend(
            [
                f"  status:        {session.status}",
                f"  model:         {session.backend_spec}",
                f"  effort:        {session.effort}",
                f"  exchanges:     {stats.turns}",
                f"  tokens:        {stats.total_tokens:,} total "
                f"({stats.input_tokens:,} in / {stats.output_tokens:,} out)",
                f"  context:       {ctx_prefix}{stats.last_prompt_tokens:,} / "
                f"{stats.context_window:,} ({ctx_prefix}{stats.context_fraction * 100:.2f}%) "
                f"{self.meter(stats.context_fraction)}",
                f"  cache hit:     {stats.cached_tokens:,} / {stats.input_tokens:,} "
                f"({stats.cache_hit_rate * 100:.1f}% overall · "
                f"{stats.last_cache_hit_rate * 100:.1f}% last turn) "
                f"{self.meter(stats.cache_hit_rate)}",
                f"  prefix cache:  {len(session.messages)} append-only message(s)",
                f"  elapsed:       {stats.total_duration_ms / 1000:.2f}s",
            ]
        )
        if session.files_touched:
            lines.append(f"  files:         {', '.join(session.files_touched)}")
        return tuple(lines)

    def models_table(
        self,
        catalog: tuple[ModelInfo, ...],
        active_spec: str,
        ready_providers: set[str],
    ) -> tuple[str, ...]:
        """Render selectable models with open-weights tags, context windows, and readiness."""
        rows: list[str] = []
        for entry in catalog:
            marker = "*" if entry.spec == active_spec else " "
            provider = entry.spec.partition(":")[0]
            state = (
                self._style("ready", self.theme.ok)
                if provider in ready_providers
                else self._style("off", self.theme.warn)
            )
            tag = self._style("open", self.theme.builtin) if entry.open_weights else "prop"
            win = self.format_tokens(entry.context_window)
            rows.append(f"{marker} {entry.spec:<38} [{tag}] ctx={win:<6} [{state}]  {entry.note}")
        return tuple(rows)

    def delegations_summary(self, delegations: list[DelegationRecord]) -> tuple[str, ...]:
        """Render a concise post-run summary of recorded delegations with inspection commands."""
        if not delegations:
            return ()
        header = self._style(
            f"  ↳ {len(delegations)} delegated run(s) recorded — "
            "inspect with `/delegations <id|#>` or `/nav`:",
            self.theme.accent,
        )
        rows = [header]
        for idx, rec in enumerate(delegations, start=1):
            tok = self.format_tokens(rec.usage.total_tokens)
            task_short = self.fit(rec.task.splitlines()[0].strip(), 52) if rec.task.strip() else ""
            rows.append(
                f"    {idx}. #{rec.delegation_id}  d{rec.depth}  [{rec.backend_spec}]  "
                f"{len(rec.steps)}t · {tok} tok  {task_short}"
            )
        return tuple(rows)

    def delegations_table(self, delegations: list[DelegationRecord]) -> tuple[str, ...]:
        """Render delegated and swarm child runs recorded in the active session."""
        if not delegations:
            return ("(no delegated runs in this session — use /delegate, /swarm, or invoke())",)
        rows: list[str] = []
        for idx, rec in enumerate(delegations, start=1):
            indent = "  " * max(0, rec.depth - 1)
            tok = self.format_tokens(rec.usage.total_tokens)
            task_short = rec.task.splitlines()[0][:44]
            rows.append(
                f"  {idx:>2}. {indent}↳ {rec.delegation_id}  d{rec.depth}  "
                f"{rec.backend_spec:<26} turns={len(rec.steps):<2} tok={tok:<6} {task_short}"
            )
        return tuple(rows)

    def delegation_detail(
        self,
        record: DelegationRecord,
        *,
        status: str = "",
    ) -> tuple[str, ...]:
        """Render a full inspectable breakdown of one delegated or swarm child run."""
        badge = f" [{status}]" if status else ""
        lines = [
            self._style(
                f"↳ delegation {record.delegation_id} (depth {record.depth}){badge}",
                self.theme.accent,
            ),
            f"  model:   {record.backend_spec}",
            f"  task:    {record.task}",
            f"  tokens:  {record.usage.total_tokens:,} "
            f"(in {record.usage.input_tokens:,} / out {record.usage.output_tokens:,})",
            f"  result:  {record.result}",
        ]
        for step in record.steps:
            lines.extend(self.step_detail(step))
        return tuple(lines)

    def step_detail(self, step: DelegationStep, heading: str = "") -> tuple[str, ...]:
        """Render a zoomed-in view of one REPL turn: code, stdout, error, and token usage."""
        tok_part = f" · {self.format_tokens(step.tokens)} tok" if step.tokens else ""
        label = heading or f"turn {step.turn}{tok_part}"
        lines = [self._style(f"  ── {label} ──", self.theme.accent)]
        if step.code.strip():
            lines.append(self.highlighter.highlight_python(step.code))
        if step.stdout.strip():
            lines.append(self.repl_output(step.stdout, max_lines=40))
        if step.error.strip():
            lines.append(self.error(step.error.strip()))
        return tuple(lines)

    def trace_tree(
        self,
        exchange: Exchange,
        delegations: list[DelegationRecord],
    ) -> tuple[str, ...]:
        """Render a hierarchical execution tree across root turns and delegated children."""
        prompt_head = self.fit(exchange.prompt.splitlines()[0] if exchange.prompt else "", 54)
        tok = self.format_tokens(exchange.usage.total_tokens)
        lines = [
            self._style(
                f"▼ {prompt_head} ({len(exchange.steps)} turn(s) · {tok} tok · {exchange.backend_spec})",
                self.theme.accent,
            )
        ]
        for step in exchange.steps:
            icon = GLYPHS.err if step.error.strip() else GLYPHS.exec
            code_head = self.code_preview(step.code)
            tok_s = f" · {self.format_tokens(step.tokens)} tok" if step.tokens else ""
            row = f"  ├─ {icon} t{step.turn}  {self.fit(code_head, 42)}{tok_s}"
            style = self.theme.err if step.error.strip() else self.theme.dim
            lines.append(self._style(row, style))
        for rec in delegations:
            pad = "  " * rec.depth
            task_head = self.fit(rec.task.splitlines()[0], 40)
            lines.append(
                self._style(
                    f"{pad}├─ ↳ d{rec.depth} {rec.delegation_id} [{rec.backend_spec}] "
                    f"{task_head} ({len(rec.steps)}t)",
                    self.theme.builtin,
                )
            )
        return tuple(lines)

    def _tail_header(self, session: SessionRecord, shown: int, total: int) -> str:
        loc = session.location_label()
        parts = [f"session {session.session_id}"]
        if loc:
            parts.append(loc)
        if session.title:
            parts.append(session.title)
        suffix = "(no exchanges yet)" if total == 0 else f"(last {shown} of {total} exchanges)"
        style = self.theme.dim if total == 0 else self.theme.accent
        return self._style(f"── {' · '.join(parts)} {suffix} ──", style)

    def session_tail(self, session: SessionRecord, count: int = 3) -> tuple[str, ...]:
        """Render the trailing exchanges and workspace header of a resumed or inspected session."""
        total = len(session.exchanges)
        if total == 0:
            return (self._tail_header(session, 0, 0),)
        shown = session.exchanges[-max(1, count) :]
        start_idx = total - len(shown) + 1
        lines = [self._tail_header(session, len(shown), total)]
        for idx, ex in enumerate(shown, start=start_idx):
            prompt_line = ex.prompt.splitlines()[0] if ex.prompt else ""
            lines.append(
                f"  {self._style(f'[{idx}] >', self.theme.arg)} {self.fit(prompt_line, 90)}"
            )
            answer_lines = ex.answer.splitlines() or [""]
            preview = answer_lines[:6]
            styled = self.markdown.render("\n".join(preview))
            lines.extend(f"      {row}" for row in styled.splitlines())
            if len(answer_lines) > 6:
                omitted = len(answer_lines) - 6
                lines.append(self._style(f"      … (+{omitted} more line(s))", self.theme.dim))
        if session.delegations:
            lines.append(
                self._style(
                    f"  ↳ {len(session.delegations)} delegated run(s) — browse with /nav or /delegations",
                    self.theme.dim,
                )
            )
        return tuple(lines)

    def session_row(self, item: SessionRecord, *, marker: str = " ") -> str:
        """Format one saved session line shared across `/session`, `/nav`, and session tables."""
        loc = item.location_label() or "-"
        fallback = item.exchanges[-1].prompt.splitlines()[0] if item.exchanges else "(empty)"
        title = self.fit(item.title or fallback, 34)
        age = self.format_age(item.updated_at)
        tok = self.format_tokens(item.stats.total_tokens)
        return (
            f"{marker} {item.session_id}  {loc:<18} {title:<34} "
            f"t={item.stats.turns:<2} d={len(item.delegations):<2} "
            f"{item.status:<6} {age:<4} tok={tok}"
        )

    def sessions_table(
        self,
        sessions: list[SessionRecord],
        active_id: str,
    ) -> tuple[str, ...]:
        """Render saved sessions with workspace/branch, title, age, turns, status, and tokens."""
        if not sessions:
            return ("(no saved sessions)",)
        return tuple(
            self.session_row(item, marker="*" if item.session_id == active_id else " ")
            for item in sessions
        )

    def auth_table(self, statuses: list[AuthStatus]) -> tuple[str, ...]:
        """Render exhaustive secret-free auth status lines with `<unset>` placeholders."""
        rows: list[str] = []
        for item in statuses:
            masked = item.masked or (
                self._style("<unset>", self.theme.warn) if not item.available else "-"
            )
            rows.append(f"{item.provider:<12} {item.source:<6} {masked:<11} {item.detail}")
        return tuple(rows)
