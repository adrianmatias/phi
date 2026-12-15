"""Core wire models and internal values shared across backends, REPL, hooks, and runtime."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class Role(StrEnum):
    """Speaker role in a model conversation."""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class Effort(StrEnum):
    """Reasoning effort level forwarded to backends that support configurable thinking depth."""

    NONE = "none"
    MINIMAL = "minimal"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"
    MAX = "max"

    @classmethod
    def parse_many(cls, levels: Iterable[str]) -> tuple[Effort, ...]:
        """Parse and deduplicate provider effort strings in canonical ascending order."""
        valid: set[Effort] = set()
        for raw in levels:
            try:
                valid.add(cls(raw.strip().lower()))
            except ValueError:
                continue
        return tuple(level for level in EFFORT_LEVELS if level in valid)

    @classmethod
    def parse_optional(cls, raw: str) -> Effort | None:
        """Parse one optional provider effort string, returning None when blank or unknown."""
        try:
            return cls(raw.strip().lower())
        except ValueError:
            return None


EFFORT_LEVELS: tuple[Effort, ...] = (
    Effort.NONE,
    Effort.MINIMAL,
    Effort.LOW,
    Effort.MEDIUM,
    Effort.HIGH,
    Effort.XHIGH,
    Effort.MAX,
)
DEFAULT_EFFORT_LEVELS: tuple[Effort, ...] = (
    Effort.LOW,
    Effort.MEDIUM,
    Effort.HIGH,
    Effort.MAX,
)


class Message(BaseModel):
    """One message sent to a model backend."""

    model_config = ConfigDict(frozen=True)

    role: Role = Field(description="Who authored this message: system, user, or assistant.")
    content: str = Field(description="Plain-text content of the message.")


class Usage(BaseModel):
    """Token counts reported by a backend for a single completion."""

    model_config = ConfigDict(frozen=True)

    input_tokens: int = Field(default=0, ge=0, description="Prompt tokens billed or counted.")
    output_tokens: int = Field(default=0, ge=0, description="Completion tokens billed or counted.")
    cached_tokens: int = Field(
        default=0,
        ge=0,
        description="Prompt tokens served from provider prompt cache, if reported.",
    )

    @property
    def total_tokens(self) -> int:
        """Combined input and output token count."""
        return self.input_tokens + self.output_tokens

    @classmethod
    def sum(cls, usages: Iterable[Usage]) -> Usage:
        """Aggregate input, output, and cached token counts across an iterable of Usages."""
        items = tuple(usages)
        return cls(
            input_tokens=sum(u.input_tokens for u in items),
            output_tokens=sum(u.output_tokens for u in items),
            cached_tokens=sum(u.cached_tokens for u in items),
        )


@dataclass(frozen=True, slots=True)
class Prices:
    """Vendor list prices in USD per 1M tokens: uncached input, cached input, and output."""

    uncached_in: float = 0.0
    cached_in: float = 0.0
    out: float = 0.0

    def usd(self, usage: Usage) -> float:
        """Estimate the USD cost of one Usage at these prices, cached input priced separately."""
        uncached = max(0, usage.input_tokens - usage.cached_tokens)
        return (
            uncached * self.uncached_in
            + usage.cached_tokens * self.cached_in
            + usage.output_tokens * self.out
        ) / 1_000_000


class Completion(BaseModel):
    """Single model turn returned by a Backend."""

    model_config = ConfigDict(frozen=True)

    text: str = Field(description="Raw text produced by the model.")
    model: str = Field(description="Resolved model identifier that generated this completion.")
    usage: Usage = Field(
        default_factory=Usage,
        description="Token accounting reported by the backend, if available.",
    )


class Turn(BaseModel):
    """One REPL step recorded in the transparent transcript exposed to the model."""

    model_config = ConfigDict(frozen=True)

    index: int = Field(ge=1, description="One-based turn number within this invocation.")
    code: str = Field(description="Python code extracted from the model completion and executed.")
    stdout: str = Field(default="", description="Captured standard output from the REPL turn.")
    stderr: str = Field(default="", description="Captured standard error from the REPL turn.")
    error: str = Field(default="", description="Traceback or protocol error, empty on success.")
    done: bool = Field(default=False, description="Whether this turn completed via done(value).")


class Invocation(BaseModel):
    """Parameters describing a single invoke call."""

    model_config = ConfigDict(frozen=True)

    task: str = Field(description="Natural-language instruction the agent must solve in Python.")
    inputs: dict[str, JsonValue] = Field(
        default_factory=dict,
        description="JSON-serializable bindings exposed as top-level variables in the REPL.",
    )
    model: str = Field(
        default="",
        description="Optional backend:model override; empty inherits the active scope backend.",
    )
    effort: Effort = Field(
        default=Effort.MEDIUM,
        description="Reasoning effort forwarded to backends that support it.",
    )
    max_turns: int = Field(
        default=120,
        ge=1,
        description="Maximum REPL iterations before pausing or failing the invocation.",
    )
    timeout_seconds: float = Field(
        default=300.0,
        gt=0.0,
        description="Per-turn wall-clock timeout for subprocess REPL execution.",
    )
    system_prefix: str = Field(
        default="",
        description="Optional byte-invariant static context appended to the system prompt for KV caching.",
    )
    prefix_messages: tuple[Message, ...] = Field(
        default=(),
        description="Optional append-only prior conversation messages preserved verbatim for KV cache hits.",
    )


class EventKind(StrEnum):
    """Lifecycle point at which composable hooks observe or steer execution."""

    INVOKE_ENTER = "invoke_enter"
    MODEL_ENTER = "model_enter"
    MODEL_EXIT = "model_exit"
    EXEC_ENTER = "exec_enter"
    EXEC_EXIT = "exec_exit"
    INVOKE_EXIT = "invoke_exit"


class EffectKind(StrEnum):
    """Action a hook returns to steer the runtime loop."""

    CONTINUE = "continue"
    ABORT = "abort"
    INJECT = "inject"


class InterruptLevel(StrEnum):
    """Escalating interruption severity across current and delegated invocations."""

    NONE = "none"
    PAUSE = "pause"
    CANCEL_CHILDREN = "cancel_children"
    STOP_TURN = "stop_turn"
    EMERGENCY_KILL = "emergency_kill"


@dataclass(frozen=True, slots=True)
class Effect:
    """Typed instruction returned by a Hook after inspecting a StepEvent."""

    kind: EffectKind = EffectKind.CONTINUE
    message: str = ""
    value: JsonValue = None

    @classmethod
    def ok(cls) -> Effect:
        """Allow execution to proceed unchanged."""
        return cls(kind=EffectKind.CONTINUE)

    @classmethod
    def inject(cls, feedback: str) -> Effect:
        """Feed a steering message back to the model and continue the REPL loop."""
        return cls(kind=EffectKind.INJECT, message=feedback)


@dataclass(frozen=True, slots=True)
class StepEvent:
    """Snapshot of one lifecycle moment passed to every active Hook."""

    kind: EventKind
    depth: int
    turn: int
    task: str
    usage: Usage = field(default_factory=Usage)
    code: str = ""
    output: str = ""
    stdout: str = ""
    error: str = ""
    protocol_error: bool = False
    result: JsonValue = None
    run_id: str = ""
    model: str = ""
