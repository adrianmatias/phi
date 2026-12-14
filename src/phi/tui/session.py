"""Persistent JSON sessions, enriched workspace metadata, search, and telemetry."""

import os
import secrets
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from phi.core.errors import PhiError
from phi.core.models import Effort, Message, Usage

HEAD_REF_PREFIX = "ref: refs/heads/"
MAX_TITLE_LEN = 60
MAX_FILES_TRACKED = 8
GENERIC_PROMPTS = ("take the latest prompt", "read the latest prompt", "latest prompt")
GENERIC_HEADINGS: frozenset[str] = frozenset(
    {"done", "ok", "completed", "summary", "result", "results", "answer", "output", "response"}
)


@dataclass(frozen=True, slots=True)
class TurnTelemetry:
    """Measured token, cache, status, and wall-clock telemetry from one completed exchange."""

    usage: Usage = field(default_factory=Usage)
    last_prompt_tokens: int = 0
    last_cached_tokens: int = 0
    duration_ms: int = 0
    estimated: bool = False
    status: str = "ok"


class SessionStats(BaseModel):
    """Cumulative token, context-window, and prompt-cache telemetry for one session."""

    model_config = ConfigDict(frozen=True)

    turns: int = Field(default=0, ge=0, description="Completed user exchanges in this session.")
    input_tokens: int = Field(default=0, ge=0, description="Cumulative prompt tokens counted.")
    output_tokens: int = Field(default=0, ge=0, description="Cumulative completion tokens counted.")
    cached_tokens: int = Field(default=0, ge=0, description="Cumulative prompt cache-hit tokens.")
    last_prompt_tokens: int = Field(
        default=0,
        ge=0,
        description="Prompt tokens observed (or estimated) on the most recent turn.",
    )
    last_cached_tokens: int = Field(
        default=0,
        ge=0,
        description="Cached prompt tokens observed on the most recent model completion.",
    )
    context_window: int = Field(
        default=128_000,
        ge=1,
        description="Context window capacity in tokens for the active model.",
    )
    estimated_context: bool = Field(
        default=False,
        description="True when last_prompt_tokens was estimated from character length.",
    )
    total_duration_ms: int = Field(
        default=0,
        ge=0,
        description="Cumulative wall-clock duration across exchanges in milliseconds.",
    )

    @property
    def total_tokens(self) -> int:
        """Combined input and output tokens across the session."""
        return self.input_tokens + self.output_tokens

    @property
    def context_fraction(self) -> float:
        """Share of the active model context window occupied on the latest turn, in [0.0, 1.0]."""
        return min(1.0, self.last_prompt_tokens / self.context_window)

    @property
    def cache_hit_rate(self) -> float:
        """Share of cumulative input tokens served from prompt cache, in [0.0, 1.0]."""
        if self.input_tokens <= 0:
            return 0.0
        return min(1.0, self.cached_tokens / self.input_tokens)

    @property
    def last_cache_hit_rate(self) -> float:
        """Share of the most recent turn's prompt tokens served from KV cache, in [0.0, 1.0]."""
        if self.last_prompt_tokens <= 0 or self.estimated_context:
            return 0.0
        return min(1.0, self.last_cached_tokens / self.last_prompt_tokens)

    def with_exchange(self, telemetry: TurnTelemetry) -> SessionStats:
        """Return updated stats after recording one completed exchange."""
        return SessionStats(
            turns=self.turns + 1,
            input_tokens=self.input_tokens + telemetry.usage.input_tokens,
            output_tokens=self.output_tokens + telemetry.usage.output_tokens,
            cached_tokens=self.cached_tokens + telemetry.usage.cached_tokens,
            last_prompt_tokens=telemetry.last_prompt_tokens,
            last_cached_tokens=telemetry.last_cached_tokens,
            context_window=self.context_window,
            estimated_context=telemetry.estimated,
            total_duration_ms=self.total_duration_ms + max(0, telemetry.duration_ms),
        )


class Exchange(BaseModel):
    """Single prompt/answer exchange stored in a session ledger."""

    model_config = ConfigDict(frozen=True)

    timestamp: str = Field(description="UTC ISO-8601 timestamp when the exchange completed.")
    prompt: str = Field(description="User prompt submitted in the TUI.")
    answer: str = Field(description="Final rendered answer returned by invoke.")
    backend_spec: str = Field(description="Resolved provider[:model] used for this exchange.")
    effort: Effort = Field(description="Reasoning effort active during this exchange.")
    usage: Usage = Field(
        default_factory=Usage, description="Aggregated token usage for the exchange."
    )
    duration_ms: int = Field(default=0, ge=0, description="Wall-clock duration in milliseconds.")
    steps: list[DelegationStep] = Field(
        default_factory=list,
        description="Ordered root REPL turns recorded during this exchange for `/trace`.",
    )


class DelegationStep(BaseModel):
    """One REPL step captured inside a root exchange or delegated/swarm child run."""

    model_config = ConfigDict(frozen=True)

    turn: int = Field(ge=1, description="One-based turn number inside this invocation.")
    code: str = Field(default="", description="Python snippet executed during this turn.")
    stdout: str = Field(default="", description="Captured standard output from this turn.")
    error: str = Field(default="", description="Captured error or stderr text from this turn.")
    output: str = Field(default="", description="Formatted REPL observation for this turn.")
    tokens: int = Field(default=0, ge=0, description="Total tokens consumed during this turn.")
    cached_tokens: int = Field(
        default=0, ge=0, description="Cached prompt tokens reported during this turn."
    )


class DelegationRecord(BaseModel):
    """Persisted record of one delegated or swarm child invocation for TUI exploration."""

    model_config = ConfigDict(frozen=True)

    delegation_id: str = Field(description="Unique short identifier for this delegated child run.")
    timestamp: str = Field(description="UTC ISO-8601 timestamp when the delegation completed.")
    depth: int = Field(ge=1, description="Recursion depth at which the child ran.")
    task: str = Field(description="Instruction given to the delegated child invocation.")
    backend_spec: str = Field(description="Resolved provider:model used by the delegated child.")
    result: str = Field(default="", description="Final rendered value returned by the child.")
    usage: Usage = Field(
        default_factory=Usage,
        description="Token usage accumulated across the delegated child's turns.",
    )
    steps: list[DelegationStep] = Field(
        default_factory=list,
        description="Ordered REPL turns recorded inside this delegated child run.",
    )


class SessionRecord(BaseModel):
    """Persistent conversation state, workspace metadata, and telemetry for one phi TUI session."""

    model_config = ConfigDict(frozen=True)

    session_id: str = Field(description="Unique sortable identifier for this session.")
    created_at: str = Field(description="UTC ISO-8601 timestamp when the session was created.")
    updated_at: str = Field(description="UTC ISO-8601 timestamp of the latest update.")
    backend_spec: str = Field(description="Active `provider[:model]` specification.")
    effort: Effort = Field(default=Effort.MEDIUM, description="Active reasoning effort.")
    title: str = Field(
        default="",
        description="Concise descriptive session title, auto-updated unless pinned by `/title`.",
    )
    title_pinned: bool = Field(
        default=False,
        description="True when the user explicitly set the session title via `/title`.",
    )
    pwd: str = Field(
        default="",
        description="Latest working directory where this session ran.",
    )
    branch: str = Field(
        default="",
        description="Latest git branch (or detached short SHA) observed in pwd, if any.",
    )
    status: str = Field(
        default="active",
        description="Compact session outcome status: active, ok, paused, or interrupted.",
    )
    files_touched: list[str] = Field(
        default_factory=list,
        description="Recent deduplicated workspace file paths referenced during this session.",
    )
    exchanges: list[Exchange] = Field(
        default_factory=list,
        description="Chronological list of completed prompt/answer exchanges.",
    )
    messages: list[Message] = Field(
        default_factory=list,
        description="Append-only raw message prefix preserved verbatim across turns for KV caching.",
    )
    delegations: list[DelegationRecord] = Field(
        default_factory=list,
        description="Delegated and swarm child runs recorded under this session for exploration.",
    )
    stats: SessionStats = Field(
        default_factory=SessionStats,
        description="Cumulative token, context, and cache telemetry.",
    )

    def location_label(self) -> str:
        """Compact `dir (branch)` label from stored pwd and branch metadata."""
        return WorkspaceProbe.format_label(self.pwd, self.branch)

    def matches_query(self, needle: str) -> bool:
        """Case-insensitive search across title, pwd, branch, backend, and referenced files."""
        q = needle.lower()
        haystack = " ".join(
            [
                self.session_id,
                self.title,
                self.pwd,
                self.branch,
                self.backend_spec,
                *self.files_touched,
            ]
        ).lower()
        return q in haystack


class WorkspaceProbe:
    """Zero-subprocess inspector for working directory, git branch, and descriptive titles."""

    @staticmethod
    def _worktree_head(dot_git: Path, directory: Path) -> Path | None:
        try:
            raw = dot_git.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        if not raw.startswith("gitdir:"):
            return None
        target = Path(raw.removeprefix("gitdir:").strip())
        resolved = target if target.is_absolute() else (directory / target)
        return resolved / "HEAD"

    @classmethod
    def _git_head_path(cls, start: Path) -> Path | None:
        for directory in (start, *start.parents):
            dot_git = directory / ".git"
            if dot_git.is_dir():
                return dot_git / "HEAD"
            if dot_git.is_file():
                return cls._worktree_head(dot_git, directory)
        return None

    @classmethod
    def git_branch(cls, start: Path) -> str:
        """Read the active git branch (or short detached SHA) without spawning a subprocess."""
        head_file = cls._git_head_path(start)
        if head_file is None or not head_file.is_file():
            return ""
        try:
            content = head_file.read_text(encoding="utf-8").strip()
        except OSError:
            return ""
        if content.startswith(HEAD_REF_PREFIX):
            return content.removeprefix(HEAD_REF_PREFIX).strip()
        return content[:7]

    @classmethod
    def snapshot(cls, root: Path | None = None) -> tuple[str, str]:
        """Return resolved `(pwd, branch)` strings for the given directory or cwd."""
        cwd = (root or Path.cwd()).resolve()
        return str(cwd), cls.git_branch(cwd)

    @staticmethod
    def format_label(pwd: str, branch: str) -> str:
        """Format compact `dir (branch)` or `dir` label from explicit pwd and branch strings."""
        if not pwd:
            return f"({branch})" if branch else ""
        path = Path(pwd)
        home = Path.home()
        is_home = path == home or path == home.resolve()
        name = "~" if is_home else (path.name or pwd)
        return f"{name} ({branch})" if branch else name

    @classmethod
    def label(cls, root: Path | None = None) -> str:
        """Format compact `dir (branch)` or `dir` label for live display."""
        pwd, branch = cls.snapshot(root)
        return cls.format_label(pwd, branch)

    @staticmethod
    def _strip_title_prefix(cleaned: str) -> str:
        if "Command '[" in cleaned:
            cleaned = cleaned.split("Command '[", 1)[0].rstrip(": ")
            if cleaned.startswith("(") and not cleaned.endswith(")"):
                cleaned += ")"
        for prefix in ("task:", "summary:", "title:"):
            if cleaned.lower().startswith(prefix):
                return cleaned[len(prefix) :].strip()
        return cleaned

    @classmethod
    def _clean_line(cls, text: str, *, skip_generic: bool = False) -> str:
        fallback = ""
        for raw in text.splitlines():
            cleaned = cls._strip_title_prefix(" ".join(raw.strip().lstrip("#-*>` ").split()))
            if not cleaned:
                continue
            if not fallback:
                fallback = cleaned[:MAX_TITLE_LEN]
            if skip_generic and cleaned.lower().rstrip(".:!") in GENERIC_HEADINGS:
                continue
            return cleaned[:MAX_TITLE_LEN]
        return fallback

    @classmethod
    def derive_title(cls, prompt: str, answer: str = "") -> str:
        """Build a concise descriptive title, preferring substantive answer headings over meta-prompts."""
        prompt_line = cls._clean_line(prompt)
        lower = prompt_line.lower()
        if (
            answer
            and any(phrase in lower for phrase in GENERIC_PROMPTS)
            and (from_answer := cls._clean_line(answer, skip_generic=True))
        ):
            return from_answer
        return prompt_line or cls._clean_line(answer, skip_generic=True)


class SessionStore:
    """Atomic JSON persistence for phi TUI sessions under XDG_STATE_HOME."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or self.default_dir()

    @staticmethod
    def default_dir() -> Path:
        """Resolve PHI_SESSIONS_DIR, else `${XDG_STATE_HOME:-~/.local/state}/phi/sessions`."""
        if override := os.environ.get("PHI_SESSIONS_DIR", "").strip():
            return Path(override).expanduser()
        xdg = os.environ.get("XDG_STATE_HOME", "").strip()
        base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "state"
        return base / "phi" / "sessions"

    @staticmethod
    def new_id() -> str:
        """Generate a short, sortable, human-friendly session identifier."""
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        return f"{stamp}-{secrets.token_hex(2)}"

    def create(
        self,
        backend_spec: str,
        effort: Effort = Effort.MEDIUM,
        context_window: int = 128_000,
    ) -> SessionRecord:
        """Create and persist a fresh SessionRecord tagged with current pwd and branch."""
        now = datetime.now(UTC).isoformat(timespec="seconds")
        pwd, branch = WorkspaceProbe.snapshot()
        record = SessionRecord(
            session_id=self.new_id(),
            created_at=now,
            updated_at=now,
            backend_spec=backend_spec,
            effort=effort,
            pwd=pwd,
            branch=branch,
            stats=SessionStats(context_window=context_window),
        )
        self.save(record)
        return record

    def save(self, record: SessionRecord) -> Path:
        """Persist a SessionRecord atomically to `<session_id>.json`."""
        self.directory.mkdir(parents=True, exist_ok=True)
        target = self.directory / f"{record.session_id}.json"
        payload = record.model_dump_json(indent=2) + "\n"
        fd, tmp_name = tempfile.mkstemp(prefix=".session.", dir=self.directory)
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp_path, target)
        except OSError as exc:
            tmp_path.unlink(missing_ok=True)
            raise PhiError(f"could not save session `{record.session_id}`: {exc}") from exc
        return target

    def _read_path(self, path: Path) -> SessionRecord:
        try:
            return SessionRecord.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValidationError) as exc:
            raise PhiError(f"could not read session `{path.name}`: {exc}") from exc

    def list_sessions(self) -> list[SessionRecord]:
        """Return saved sessions ordered newest-updated first."""
        if not self.directory.is_dir():
            return []
        records = [self._read_path(path) for path in sorted(self.directory.glob("*.json"))]
        return sorted(records, key=lambda rec: rec.updated_at, reverse=True)

    def _resolve_alias(self, needle: str, current_id: str) -> SessionRecord | None:
        lower = needle.lower()
        if lower in ("last", "latest", "prev", "-"):
            sessions = self.list_sessions()
            candidates = [rec for rec in sessions if rec.session_id != current_id] or sessions
            if not candidates:
                raise PhiError("no saved sessions found")
            return candidates[0]
        if needle.isdigit():
            sessions = self.list_sessions()
            idx = int(needle) - 1
            if 0 <= idx < len(sessions):
                return sessions[idx]
        return None

    def _match_metadata(self, needle: str) -> SessionRecord:
        matches = [rec for rec in self.list_sessions() if rec.matches_query(needle)]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            names = ", ".join(rec.session_id for rec in matches[:5])
            raise PhiError(f"ambiguous session query `{needle}`: {names}")
        raise PhiError(f"session `{needle}` not found")

    def load(self, prefix: str, *, current_id: str = "") -> SessionRecord:
        """Load one session by alias (`last`, `prev`, `-`, `#`), ID/prefix, or title/dir/branch."""
        needle = prefix.strip()
        if not needle:
            raise PhiError("session id cannot be empty")
        if aliased := self._resolve_alias(needle, current_id):
            return aliased
        exact = self.directory / f"{needle}.json"
        if exact.is_file():
            return self._read_path(exact)
        id_matches = [
            path
            for path in sorted(self.directory.glob("*.json"))
            if path.stem.startswith(needle) or path.stem.endswith(needle)
        ]
        if len(id_matches) == 1:
            return self._read_path(id_matches[0])
        if len(id_matches) > 1:
            names = ", ".join(p.stem for p in id_matches[:5])
            raise PhiError(f"ambiguous session prefix `{needle}`: {names}")
        return self._match_metadata(needle)
