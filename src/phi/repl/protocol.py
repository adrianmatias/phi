"""Wire models for the JSON-lines protocol between the phi host and its REPL worker."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class FrameKind(StrEnum):
    """Discriminator for every JSON-line frame exchanged over the REPL pipe."""

    EVAL_REQ = "eval_req"
    EVAL_RES = "eval_res"
    CALLBACK_REQ = "callback_req"
    CALLBACK_RES = "callback_res"
    SHUTDOWN = "shutdown"


class CallbackKind(StrEnum):
    """Discriminator for recursive callbacks emitted from the REPL worker."""

    INVOKE = "invoke"
    DELEGATE = "delegate"
    SWARM = "swarm"


class WireFrame(BaseModel):
    """Single newline-delimited JSON envelope sent across the host-worker pipe."""

    model_config = ConfigDict(frozen=True)

    kind: FrameKind = Field(description="Message kind determining how payload is decoded.")
    payload: JsonValue = Field(
        default=None,
        description="JSON-serializable body matching the schema for kind.",
    )


class EvalRequest(BaseModel):
    """Code block and transparent state sent by the host to execute in the REPL worker."""

    model_config = ConfigDict(frozen=True)

    code: str = Field(description="Python source block to execute inside the persistent namespace.")
    inputs: dict[str, JsonValue] = Field(
        default_factory=dict,
        description="Variable bindings injected into the REPL namespace before execution.",
    )
    transcript: list[dict[str, JsonValue]] | None = Field(
        default=None,
        description=(
            "Optional full transcript override (sent on restart or explicit calls); "
            "None preserves and appends to the worker's in-memory transcript."
        ),
    )


class EvalResponse(BaseModel):
    """Observed outcome of running one Python block inside the isolated REPL worker."""

    model_config = ConfigDict(frozen=True)

    stdout: str = Field(default="", description="Captured standard output from the block.")
    stderr: str = Field(default="", description="Captured standard error from the block.")
    error: str = Field(default="", description="Syntax or runtime traceback, empty on success.")
    protocol_error: bool = Field(
        default=False,
        description="True when the error is a protocol nudge (DSML markup or empty code) rather than a code failure.",
    )
    done: bool = Field(default=False, description="True if code terminated via done(value).")
    value: JsonValue = Field(default=None, description="JSON-serializable argument passed to done.")
    variables: list[str] = Field(
        default_factory=list,
        description="Sorted user-defined variable names currently live in the REPL namespace.",
    )


class CallbackRequest(BaseModel):
    """Recursive invoke, delegate, or parallel swarm request emitted by the REPL worker."""

    model_config = ConfigDict(frozen=True)

    kind: CallbackKind = Field(
        default=CallbackKind.INVOKE,
        description="Recursive callback kind distinguishing invoke, delegate, and swarm edges.",
    )
    task: str = Field(
        default="",
        description="Sub-task instruction passed to recursive invoke() or delegate().",
    )
    tasks: list[str] = Field(
        default_factory=list,
        description="Ordered list of parallel sub-tasks when invoked via swarm().",
    )
    max_workers: int = Field(
        default=4,
        ge=1,
        description="Maximum parallel worker threads when executing a swarm().",
    )
    inputs: dict[str, JsonValue] = Field(
        default_factory=dict,
        description="Keyword bindings forwarded into each child invocation.",
    )
    model: str = Field(
        default="",
        description="Optional backend:model override for the child invocation(s).",
    )
    effort: str = Field(
        default="",
        description="Optional reasoning effort override for the child invocation(s).",
    )


class CallbackResponse(BaseModel):
    """Result of a host-executed recursive invoke sent back into the waiting REPL worker."""

    model_config = ConfigDict(frozen=True)

    ok: bool = Field(description="True when the child invoke succeeded; False on domain failure.")
    value: JsonValue = Field(default=None, description="Returned child value when ok is True.")
    error: str = Field(default="", description="Error description when ok is False.")
