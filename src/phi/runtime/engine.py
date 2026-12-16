"""The core recursive invoke, delegate, and parallel swarm loop over SubprocessRepl and Hooks."""

import contextvars
import json
import os
import re
import secrets
import shutil
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

from pydantic import JsonValue, TypeAdapter

from phi.backends.base import Backend
from phi.backends.registry import BackendRegistry
from phi.core.errors import BackendError, PhiError, ReplError, ReturnValidationError
from phi.core.models import (
    Completion,
    Effect,
    EffectKind,
    Effort,
    EventKind,
    Invocation,
    Message,
    Prices,
    Role,
    StepEvent,
    ToolCall,
    Turn,
    Usage,
)
from phi.hooks.base import CompositeHook, Hook, InterruptController, InterruptHook, ReturnType
from phi.repl.protocol import CallbackRequest, EvalRequest, EvalResponse
from phi.repl.subprocess import SubprocessRepl
from phi.runtime.graph import ChildEdge, ExecutionGraph
from phi.runtime.scope import Scope, ScopeFrame

FENCE_OPEN_RE = re.compile(r"^\s*(`{3,})([a-zA-Z0-9_-]*)\s*$")
FENCE_CLOSE_RE = re.compile(r"^\s*(`{3,})\s*$")
DSML_TAG_RE = re.compile(r"</?[\uff5c|]{1,2}\s*DSML\s*[\uff5c|]{1,2}", re.IGNORECASE)
DSML_PYTHON_RE = re.compile(
    r'invoke\s+name="python"[^>]*>.*?parameter[^>]*>(.*?)</[^\n]*?parameter>',
    re.DOTALL | re.IGNORECASE,
)
PYTHON_FENCE_LANGS: frozenset[str] = frozenset({"python", "py"})
JSON_VALUE: TypeAdapter[JsonValue] = TypeAdapter(JsonValue)
# Hysteresis: trigger pruning above 32K (fits a full 600-line repo module), keep 24K head + 6K tail.
MAX_OBSERVATION_CHARS = 32_000
OBSERVATION_HEAD_CHARS = 24_000
OBSERVATION_TAIL_CHARS = 6_000
MAX_OBSERVATION_VARS = 20
REPEAT_CODE_THRESHOLD = 2
REPEAT_ERROR_THRESHOLD = 3
MAX_CONSECUTIVE_REPL_FAILURES = 3
MAX_CONSECUTIVE_EMPTY_TURNS = 3
CHILD_MAX_TURNS = 40
# A resumed session always starts a new worker: prior turn variables no longer exist.
FRESH_REPL_NOTE = (
    "Note: this run starts a fresh REPL namespace; variables created in earlier turns are gone. "
    "Only the bound input variables listed below exist until you rebind them."
)

_SHARED_CORE_PROMPT = (
    "Call done(value) only after final deliverables are written and every requested symbol, "
    "file path, and behavior is verified against the real inputs.\n"
    "Available builtins in your namespace:\n"
    "- done(value): finish the task and return a clear human-readable Markdown summary (or typed value if requested).\n"
    "- invoke(task, *, model='', effort='', **inputs): recursively spawn a child phi invocation.\n"
    "- delegate(task, *, model='', effort='', **inputs): delegate a scoped sub-task to an inspectable child.\n"
    "- swarm(tasks, *, model='', effort='', max_workers=4, **inputs): run independent sub-tasks in parallel.\n"
    "- transcript: list of prior turns (code, stdout, stderr, error) for self-inspection.\n"
    "For invoke/delegate/swarm, leave model/effort empty to inherit, pass `provider:model` (with `:`, not `/`), or route effort dynamically (e.g. effort='low' for bulk fan-out, effort='high' or a different family from `phi_backends` to audit).\n"
    "When a task splits into 3+ independent web lookups, searches, or analyses, fan them out in parallel with swarm(tasks, max_workers=4) (or concurrent.futures.ThreadPoolExecutor for pure HTTP/file I/O) instead of slow serial loops.\n"
    "Bound metacognitive variables: `phi_task` (exact original prompt contract — verify final symbol names and deliverables against it), `phi_state` (live turn/tokens/usd/effort/depth), `phi_graph` (live AST def-use & recursion DAG), `phi_model`, `phi_backends`, `phi_host_python`.\n"
    "Never call your own model family as a cross-family critic — pick a different family from `phi_backends`, or state explicitly when no alternate family is ready.\n"
    "When `host python` appears under Runtime:, this REPL runs inside phi's isolated Python; use `phi_host_python` for project imports, running test suites, and compiling C/C++ extensions.\n"
    "All provided inputs are already bound as top-level Python variables.\n"
    "Execute the task completely rather than echoing instructions, then pass the full outcome to done(value)."
)

SYSTEM_PROMPT = (
    "You are phi, a minimal Python code-mode agent running inside an isolated REPL.\n"
    "Emit exactly ONE executable ```python ... ``` block per turn, then inspect its concise stdout before the next step; avoid intermediate turn checkpoints—chain related reads, transforms, edits, and verification assertions into one Python stage instead of tiny single-step turns.\n"
    "Never emit XML/DSML tool-call tags; write plain Python directly inside ```python ... ```.\n"
    + _SHARED_CORE_PROMPT
)

TOOL_SYSTEM_PROMPT = (
    "You are phi, a minimal Python code-mode agent inside a persistent isolated REPL.\n"
    "Call the `python` tool to inspect files, compute, verify, or edit. You may issue multiple "
    "`python` calls in parallel for independent reads/checks, or chain dependent steps into one "
    "Python stage to avoid unnecessary turn checkpoints.\n"
    "When finished, reply directly with your final answer without calling a tool (or call "
    "`done(value)` inside `python` when returning a typed Python value). Before finishing, verify "
    "every requested constraint (symbol names, line numbers, word limits, computed totals) in Python.\n"
    "Namespace builtins: `done(value)`, `invoke`/`delegate`/`swarm` (optional `model='provider:model'`, "
    "`effort=`), `transcript` (unclipped prior turn outputs), `phi_task`, `phi_state`, `phi_graph`, "
    "`phi_host_python`, `phi_model`, `phi_backends`.\n"
    "If `host python` appears under Runtime:, use `phi_host_python` for project imports, tests, "
    "and native C/C++ builds."
)


class CodeExtractor:
    """Extracts executable Python source from a model completion."""

    @staticmethod
    def _compile_status(source: str) -> str:
        """Return 'ok', 'unterminated', or 'error' after checking Python syntax."""
        if not source.strip():
            return "error"
        try:
            compile(source, "<phi>", "exec")
        except SyntaxError as exc:
            msg = (exc.msg or "").lower()
            return "unterminated" if "unterminated" in msg or "eof" in msg else "error"
        return "ok"

    @staticmethod
    def _close_candidates(lines: list[str], start: int, min_ticks: int) -> list[int]:
        return [
            idx
            for idx in range(start, len(lines))
            if (match := FENCE_CLOSE_RE.match(lines[idx])) and len(match.group(1)) >= min_ticks
        ]

    @classmethod
    def _pick_python_close(cls, lines: list[str], start: int, closes: list[int]) -> int:
        if not closes:
            return len(lines)
        fallback = closes[-1]
        for idx in closes:
            status = cls._compile_status("\n".join(lines[start:idx]))
            if status == "ok":
                return idx
            if status != "unterminated" and fallback == closes[-1]:
                fallback = idx
        return fallback

    @staticmethod
    def _skip_duplicate_openers(lines: list[str], start: int) -> int:
        idx = start
        while idx < len(lines):
            opener = FENCE_OPEN_RE.match(lines[idx])
            if opener and opener.group(2).lower() in PYTHON_FENCE_LANGS:
                idx += 1
                continue
            break
        return idx

    @classmethod
    def _consume_fence(
        cls,
        lines: list[str],
        idx: int,
        ticks: int,
        lang: str,
    ) -> tuple[str, int]:
        body_start = (
            cls._skip_duplicate_openers(lines, idx + 1) if lang in PYTHON_FENCE_LANGS else idx + 1
        )
        closes = cls._close_candidates(lines, body_start, ticks)
        end = (
            cls._pick_python_close(lines, body_start, closes)
            if lang in PYTHON_FENCE_LANGS
            else (closes[0] if closes else len(lines))
        )
        body = "\n".join(lines[body_start:end]).strip()
        next_idx = end + 1 if end < len(lines) else len(lines)
        return body, next_idx

    @classmethod
    def _scan_fences(cls, text: str) -> tuple[list[str], list[str]]:
        lines = text.splitlines()
        py_blocks: list[str] = []
        bare_blocks: list[str] = []
        idx = 0
        while idx < len(lines):
            opener = FENCE_OPEN_RE.match(lines[idx])
            if not opener:
                idx += 1
                continue
            lang = opener.group(2).lower()
            body, idx = cls._consume_fence(lines, idx, len(opener.group(1)), lang)
            if not body:
                continue
            if lang in PYTHON_FENCE_LANGS:
                py_blocks.append(body)
            elif not lang:
                bare_blocks.append(body)
        return py_blocks, bare_blocks

    @classmethod
    def _recover_dsml_python(cls, text: str) -> str:
        match = DSML_PYTHON_RE.search(text)
        if not match:
            return ""
        candidate = match.group(1).strip()
        if candidate.endswith("```"):
            candidate = candidate[:-3].rstrip()
        return candidate if cls._compile_status(candidate) == "ok" else ""

    @classmethod
    def extract(cls, text: str) -> str:
        """Return joined Python code blocks, guarding inner backticks, prose, and DSML."""
        py_blocks, bare_blocks = cls._scan_fences(text)
        if py_blocks:
            return "\n\n".join(py_blocks)
        valid_bare = [block for block in bare_blocks if cls._compile_status(block) == "ok"]
        if valid_bare:
            return "\n\n".join(valid_bare)
        if cls.is_dsml_markup(text):
            return cls._recover_dsml_python(text) or text.strip()
        raw = text.strip()
        return raw if cls._compile_status(raw) == "ok" else ""

    @staticmethod
    def is_dsml_markup(source: str) -> bool:
        """Return True when text contains DSML tool-call tags anywhere in the completion."""
        return bool(DSML_TAG_RE.search(source))

    @classmethod
    def is_rejected_markup(cls, source: str) -> bool:
        """Return True only for DSML markup that is not valid Python (quoted markers are legal)."""
        return cls.is_dsml_markup(source) and cls._compile_status(source) != "ok"

    @classmethod
    def sanitize_history(cls, raw: str, extracted: str) -> str:
        """Strip DSML wrappers before appending to history so prior turns never reinforce DSML."""
        if not cls.is_dsml_markup(raw):
            return raw
        if extracted.strip() and not cls.is_dsml_markup(extracted):
            return f"```python\n{extracted}\n```"
        return "(rejected DSML tool-call markup)"

    @staticmethod
    def _decode_done_call(raw_args: str) -> tuple[str, str]:
        try:
            parsed = json.loads(raw_args) if raw_args.strip() else {}
            value = parsed["value"] if isinstance(parsed, dict) and "value" in parsed else parsed
            encoded = json.dumps(value, allow_nan=False)
        except (json.JSONDecodeError, ValueError) as exc:
            return "", f"Invalid JSON arguments for `done` tool: {exc}."
        return f"import json as _phi_json\ndone(_phi_json.loads({encoded!r}))", ""

    @staticmethod
    def _parse_python_args(raw_args: str) -> tuple[str, str]:
        try:
            parsed = json.loads(raw_args)
        except json.JSONDecodeError as exc:
            return "", f"Malformed JSON arguments for `python` tool: {exc}."
        code = parsed.get("code") if isinstance(parsed, dict) else None
        if not isinstance(code, str) or not code.strip():
            return "", "Missing non-empty `code` string in `python` tool arguments."
        return code, ""

    @staticmethod
    def decode_tool_call(call: ToolCall) -> tuple[str, str]:
        """Extract Python source from a native `python` (or `done`) tool call."""
        if call.name == "done":
            return CodeExtractor._decode_done_call(call.arguments)
        if call.name != "python":
            return (
                "",
                f'Unknown tool `{call.name}`; call the `python` tool with `{{"code": "..."}}`.',
            )
        return CodeExtractor._parse_python_args(call.arguments)


class PromptBuilder:
    """Constructs initial prompts and formatted REPL turn observations."""

    @staticmethod
    def detect_host_python(cwd: Path | None = None) -> str:
        """Return project/system Python path when it differs from phi's isolated REPL venv."""
        root = cwd or Path.cwd()
        venv = os.environ.get("VIRTUAL_ENV", "").strip()
        which_py = shutil.which("python3") or shutil.which("python") or ""
        candidates = (
            str(Path(venv) / "bin" / "python") if venv else "",
            str(root / ".venv" / "bin" / "python"),
            "/opt/venv/bin/python",
            which_py,
        )
        first = next((p for p in candidates if p and os.access(p, os.X_OK)), "")
        if not first or Path(first).is_relative_to(Path(sys.prefix)):
            return ""
        return first

    @staticmethod
    def runtime_header(
        model_spec: str,
        ready_backends: tuple[str, ...],
        host_python: str = "",
    ) -> str:
        """Render the one-line runtime identity header naming model, backends, and host Python."""
        parts: list[str] = []
        if model_spec:
            parts.append(f"active model = {model_spec}")
        if ready_backends:
            parts.append(f"ready backends = {', '.join(ready_backends)}")
        if host_python:
            ver = f"{sys.version_info.major}.{sys.version_info.minor}"
            parts.append(f"host python = {host_python} (REPL is isolated Python {ver})")
        return f"Runtime: {' | '.join(parts)}\n" if parts else ""

    @staticmethod
    def _close_open_tool_calls(messages: list[Message]) -> None:
        answered: set[str] = set()
        idx = len(messages) - 1
        while idx >= 0 and messages[idx].role is Role.TOOL:
            answered.add(messages[idx].tool_call_id)
            idx -= 1
        if idx >= 0 and messages[idx].role is Role.ASSISTANT and messages[idx].tool_calls:
            for tc in messages[idx].tool_calls:
                if tc.id not in answered:
                    messages.append(
                        Message(role=Role.TOOL, content="(interrupted)", tool_call_id=tc.id)
                    )

    @staticmethod
    def initial_messages(
        invocation: Invocation,
        inputs: dict[str, JsonValue],
        system_prefix: str = "",
        *,
        runtime_line: str = "",
        tool_mode: bool = False,
    ) -> list[Message]:
        """Build or extend the append-only message list preserving the exact KV-cache prefix."""
        names = ", ".join(sorted(inputs)) or "(none)"
        user_text = f"Task:\n{invocation.task}\n\n{runtime_line}Bound input variables: {names}"
        if invocation.prefix_messages:
            messages = list(invocation.prefix_messages)
            PromptBuilder._close_open_tool_calls(messages)
            if messages[-1].role is Role.USER:
                messages.append(Message(role=Role.ASSISTANT, content="Paused before completion."))
            elif messages[-1].role is Role.TOOL:
                messages.append(Message(role=Role.ASSISTANT, content="Done."))
            messages.append(Message(role=Role.USER, content=f"{FRESH_REPL_NOTE}\n\n{user_text}"))
            return messages
        base_prompt = TOOL_SYSTEM_PROMPT if tool_mode else SYSTEM_PROMPT
        static_prefix = invocation.system_prefix or system_prefix
        system_text = f"{base_prompt}\n\n{static_prefix}" if static_prefix else base_prompt
        return [
            Message(role=Role.SYSTEM, content=system_text),
            Message(role=Role.USER, content=user_text),
        ]

    @staticmethod
    def _omitted_outline(middle: str, start_line: int) -> str:
        markers = ("def ", "async def ", "class ", "## ", "### ", "=== ")
        anchors = [
            f"L{idx}: {line.strip()[:80]}"
            for idx, line in enumerate(middle.splitlines(), start=start_line)
            if line.lstrip().startswith(markers)
        ]
        if not anchors:
            return ""
        shown = ", ".join(anchors[:10])
        more = f" (+{len(anchors) - 10} more)" if len(anchors) > 10 else ""
        return f"\n...[omitted outline: {shown}{more}]..."

    @classmethod
    def _clip(cls, text: str, label: str = "stdout", transcript_idx: int = -1) -> str:
        if len(text) <= MAX_OBSERVATION_CHARS:
            return text
        head = text[:OBSERVATION_HEAD_CHARS]
        middle = text[OBSERVATION_HEAD_CHARS:-OBSERVATION_TAIL_CHARS]
        tail = text[-OBSERVATION_TAIL_CHARS:]
        total_lines = text.count("\n") + 1
        start_line = head.count("\n") + 1
        omitted_lines = middle.count("\n")
        outline = cls._omitted_outline(middle, start_line)
        return (
            f"{head}\n"
            f"...[truncated {len(middle)} chars ({omitted_lines} lines) of "
            f"{len(text)} chars ({total_lines} lines); full unclipped {label} is in "
            f"transcript[{transcript_idx}][{label!r}] — slice in Python instead of re-reading]..."
            f"{outline}\n"
            f"{tail}"
        )

    @staticmethod
    def _format_vars(variables: list[str]) -> str:
        if not variables:
            return "(none)"
        if len(variables) <= MAX_OBSERVATION_VARS:
            return ", ".join(variables)
        extra = len(variables) - MAX_OBSERVATION_VARS
        return f"{', '.join(variables[:MAX_OBSERVATION_VARS])} (+{extra} more)"

    @staticmethod
    def observation(
        response: EvalResponse,
        turn_index: int = 0,
        max_turns: int = 0,
        transcript_idx: int = -1,
        status_line: str = "",
    ) -> str:
        """Render captured stdout, stderr, error, live variables, and telemetry/graph meter."""
        labeled = (
            ("stdout", PromptBuilder._clip(response.stdout.rstrip(), "stdout", transcript_idx)),
            ("stderr", PromptBuilder._clip(response.stderr.rstrip(), "stderr", transcript_idx)),
            ("error", PromptBuilder._clip(response.error.rstrip(), "error", transcript_idx)),
        )
        parts = [f"{name}:\n{text}" for name, text in labeled if text] or ["(no output)"]
        vars_line = PromptBuilder._format_vars(response.variables)
        progress = f" (turn {turn_index}/{max_turns})" if max_turns > 0 else ""
        warning = (
            "\nLast turn before pause: finish up and return your final answer."
            if max_turns > 1 and turn_index == max_turns - 1
            else ""
        )
        footer = (
            f"variables: {vars_line}\n{status_line}{warning}"
            if status_line
            else f"variables: {vars_line}{progress}\nContinue in Python or call done(value).{warning}"
        )
        parts.append(footer)
        return "\n\n".join(parts)


@dataclass(slots=True)
class _RunState:
    run_id: str
    invocation: Invocation
    repl: SubprocessRepl
    messages: list[Message]
    transcript: list[Turn]
    inputs: dict[str, JsonValue]
    backend: Backend
    model: str
    model_spec: str
    hooks: tuple[Hook, ...]
    depth: int
    turn_limit: int
    prices: Prices = field(default_factory=Prices)
    usage: Usage = field(default_factory=Usage)
    usd: float = 0.0
    last_context_tokens: int = 0
    started_at: float = field(default_factory=time.monotonic)
    repl_failures: int = 0
    empty_turns: int = 0
    repl_synced: bool = False
    last_code: str = ""
    repeat_code_count: int = 0
    last_error_sig: str = ""
    repeat_error_count: int = 0
    graph: ExecutionGraph = field(default_factory=ExecutionGraph)

    def live_state(self, turn: int) -> dict[str, JsonValue]:
        """Snapshot of live execution telemetry bound into the REPL as `phi_state`."""
        return {
            "turn": turn,
            "max_turns": self.turn_limit,
            "depth": self.depth,
            "effort": str(self.invocation.effort),
            "context_tokens": self.last_context_tokens,
            "input_tokens": self.usage.input_tokens,
            "cached_tokens": self.usage.cached_tokens,
            "output_tokens": self.usage.output_tokens,
            "reasoning_tokens": self.usage.reasoning_tokens,
            "usd": round(self.usd, 6),
            "elapsed_s": round(max(0.0, time.monotonic() - self.started_at), 1),
        }

    def status_line(self, turn: int) -> str:
        """Single-line live telemetry + execution-graph meter appended to tool observations."""
        hit = (
            round(100 * self.usage.cached_tokens / self.usage.input_tokens)
            if self.usage.input_tokens
            else 0
        )
        elapsed = max(0.0, time.monotonic() - self.started_at)
        snap = self.graph.snapshot()
        edges = len(snap["edges"]) if isinstance(snap["edges"], list) else 0
        disc = len(snap["disconnected_turns"]) if isinstance(snap["disconnected_turns"], list) else 0
        errs = len(snap["error_turns"]) if isinstance(snap["error_turns"], list) else 0
        return (
            f"[turn {turn}/{self.turn_limit} | ctx {self.last_context_tokens:,} "
            f"| in {self.usage.input_tokens:,} ({hit}% cache) | out {self.usage.output_tokens:,} "
            f"| ${self.usd:.4f} | {elapsed:.0f}s | graph: {edges} edges, {disc} disc, {errs} err]"
        )

    def event(self, kind: EventKind, turn: int) -> StepEvent:
        return StepEvent(
            kind,
            self.depth,
            turn,
            self.invocation.task,
            run_id=self.run_id,
            model=self.model_spec,
        )


class Runtime:
    """Executes an Invocation inside an isolated SubprocessRepl with composable Hooks."""

    def __init__(self, registry: BackendRegistry | None = None) -> None:
        self._registry = registry or BackendRegistry()
        self.last_messages: tuple[Message, ...] = ()
        self.last_graph: dict[str, JsonValue] = {}

    def _resolve_backend(self, invocation: Invocation, frame: ScopeFrame) -> tuple[Backend, str]:
        registry = frame.registry or self._registry
        if invocation.model:
            return registry.resolve(invocation.model)
        if frame.backend is not None:
            return frame.backend, frame.model or frame.backend.default_model
        raise BackendError(
            "no backend configured: pass model='provider:model' or set scope(backend=...)"
        )

    @staticmethod
    def _dispatch_hooks(hooks: tuple[Hook, ...], event: StepEvent) -> list[str]:
        feedback: list[str] = []
        for hook in hooks:
            effect: Effect = hook.on_event(event)
            if effect.kind is EffectKind.ABORT:
                raise PhiError(effect.message or "aborted by hook")
            if effect.kind is EffectKind.INJECT and effect.message:
                feedback.append(effect.message)
        return feedback

    @staticmethod
    def _flatten_hooks(hooks: tuple[Hook, ...]) -> list[Hook]:
        flat: list[Hook] = []
        for hook in hooks:
            if isinstance(hook, CompositeHook):
                flat.extend(hook.hooks)
            else:
                flat.append(hook)
        return flat

    @staticmethod
    def _validated_result(hooks: tuple[Hook, ...], raw: JsonValue) -> object:
        for hook in reversed(Runtime._flatten_hooks(hooks)):
            if isinstance(hook, ReturnType):
                return hook.validated
        return raw

    def _resolve_child_effort(
        self,
        requested: str,
        model_spec: str,
        fallback: Effort,
    ) -> Effort:
        if not requested.strip():
            return fallback
        parsed = Effort.parse_optional(requested)
        if parsed is None:
            raise PhiError(f"invalid effort `{requested}` for child invocation")
        registry = Scope.current().registry or self._registry
        return registry.validate_effort(model_spec, parsed) if model_spec else parsed

    def _run_one_child(
        self,
        task: str,
        request: CallbackRequest,
        state: _RunState,
        turn_index: int,
    ) -> JsonValue:
        parent = state.invocation
        child_model = request.model or parent.model
        target_spec = child_model or state.model_spec
        child_effort = self._resolve_child_effort(request.effort, target_spec, parent.effort)
        child = Invocation(
            task=task,
            inputs=request.inputs,
            model=child_model,
            effort=child_effort,
            max_turns=min(parent.max_turns, CHILD_MAX_TURNS),
            timeout_seconds=parent.timeout_seconds,
            system_prefix=parent.system_prefix,
        )
        ok = False
        try:
            with Scope.merged(ScopeFrame(), depth=state.depth + 1):
                result = self.run(child)
            ok = True
            return JSON_VALUE.validate_python(result)
        finally:
            state.graph.record_child(
                ChildEdge(
                    turn=turn_index,
                    kind=str(request.kind),
                    model=target_spec,
                    effort=str(child_effort),
                    ok=ok,
                )
            )

    @staticmethod
    def _run_parallel[T](
        tasks: list[str] | tuple[str, ...],
        runner: Callable[[str], T],
        max_workers: int,
    ) -> list[T]:
        def _call(ctx: contextvars.Context, item: str) -> T:
            return ctx.run(runner, item)

        workers = min(max(1, max_workers), len(tasks))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_call, contextvars.copy_context(), item) for item in tasks]
            return [fut.result() for fut in futures]

    def _run_child(
        self,
        request: CallbackRequest,
        state: _RunState,
        turn_index: int,
    ) -> JsonValue:
        if request.tasks:
            return self._run_parallel(
                request.tasks,
                lambda sub: self._run_one_child(sub, request, state, turn_index),
                request.max_workers,
            )
        return self._run_one_child(request.task, request, state, turn_index)

    def _finalize_result(
        self,
        state: _RunState,
        turn_index: int,
        response: EvalResponse,
        obs: str,
    ) -> tuple[bool, object, str]:
        event = replace(
            state.event(EventKind.INVOKE_EXIT, turn_index),
            usage=Usage(),
            output=obs,
            stdout=response.stdout,
            result=response.value,
        )
        feedback = self._dispatch_hooks(state.hooks, event)
        if not feedback:
            return True, self._validated_result(state.hooks, response.value), ""
        return False, None, "\n".join(feedback)

    @staticmethod
    def _interrupt_controller(hooks: tuple[Hook, ...]) -> InterruptController | None:
        for hook in Runtime._flatten_hooks(hooks):
            if isinstance(hook, InterruptHook):
                return hook.controller
        return None

    def _check_source(self, state: _RunState, source: str) -> EvalResponse | None:
        if not source.strip():
            state.empty_turns += 1
            if state.empty_turns >= MAX_CONSECUTIVE_EMPTY_TURNS:
                raise ReturnValidationError(
                    f"model returned no executable Python for {state.empty_turns} consecutive turns"
                )
            hint = (
                "Call the `python` tool with executable code (and call done(value) when finished)."
                if state.backend.supports_python_tool
                else "Emit a single ```python ... ``` block (and call done(value) when finished)."
            )
            return EvalResponse(
                protocol_error=True,
                error=f"No executable Python code found in completion. {hint}",
            )
        state.empty_turns = 0
        if CodeExtractor.is_rejected_markup(source):
            return EvalResponse(
                protocol_error=True,
                error=(
                    "DSML/XML tool-call markup is not supported in phi. "
                    "Write plain Python inside a ```python ... ``` block "
                    "(use stdlib, delegate(), swarm(), or done(value))."
                ),
            )
        return None

    def _eval_turn(self, state: _RunState, request: EvalRequest, turn_index: int) -> EvalResponse:
        if rejected := self._check_source(state, request.code):
            state.repl_synced = False
            return rejected
        controller = self._interrupt_controller(state.hooks)
        try:
            response = state.repl.evaluate(
                request,
                on_callback=lambda cb: self._run_child(cb, state, turn_index),
            )
            state.repl_failures = 0
            state.repl_synced = True
            return response
        except ReplError as exc:
            if controller is not None:
                controller.check(state.depth)
            state.repl_failures += 1
            if state.repl_failures >= MAX_CONSECUTIVE_REPL_FAILURES:
                raise
            state.repl.restart()
            state.repl_synced = False
            state.graph.reset_namespace()
            secs = state.invocation.timeout_seconds
            return EvalResponse(
                error=(
                    f"{exc} (limit {secs:.0f}s); REPL worker restarted with a clean namespace. "
                    "Split slow work into smaller commands or pass explicit subprocess timeouts."
                )
            )

    def _ready_providers(self, frame: ScopeFrame) -> tuple[str, ...]:
        registry = frame.registry or self._registry
        return tuple(status.provider for status in registry.statuses() if status.available)

    @staticmethod
    def _append_feedback(messages: list[Message], feedback: list[str]) -> None:
        if not feedback:
            return
        note = "\n".join(feedback)
        if messages and messages[-1].role is Role.USER:
            messages[-1] = Message(role=Role.USER, content=f"{messages[-1].content}\n\n{note}")
        else:
            messages.append(Message(role=Role.USER, content=note))

    @staticmethod
    def _count_streak(prev: str, count: int, current: str) -> tuple[str, int]:
        if current and current == prev:
            return prev, count + 1
        return current, 1 if current else 0

    @classmethod
    def _repeat_advisories(cls, state: _RunState, source: str, error: str) -> list[str]:
        state.last_code, state.repeat_code_count = cls._count_streak(
            state.last_code, state.repeat_code_count, source.strip()
        )
        err_sig = error.strip().splitlines()[-1] if error.strip() else ""
        state.last_error_sig, state.repeat_error_count = cls._count_streak(
            state.last_error_sig, state.repeat_error_count, err_sig
        )
        notes: list[str] = []
        if state.repeat_code_count >= REPEAT_CODE_THRESHOLD:
            notes.append(
                "Advisory: repeated identical Python block without progress. "
                "Inspect the prior output, change approach, or call done(value)."
            )
        if state.repeat_error_count >= REPEAT_ERROR_THRESHOLD:
            notes.append(
                "Advisory: repeated identical error across consecutive turns. "
                "Step back, diagnose the root cause, or change approach."
            )
        return notes

    def _exec_and_record(
        self,
        state: _RunState,
        turn_index: int,
        source: str,
        pre_error: str = "",
    ) -> tuple[EvalResponse, str, list[str]]:
        self._dispatch_hooks(
            state.hooks,
            replace(state.event(EventKind.EXEC_ENTER, turn_index), code=source),
        )
        if pre_error:
            state.repl_synced = False
            response = EvalResponse(protocol_error=True, error=pre_error)
        else:
            meta: dict[str, JsonValue] = {
                "phi_state": state.live_state(turn_index),
                "phi_graph": state.graph.snapshot(),
            }
            request = (
                EvalRequest(code=source, inputs=meta)
                if state.repl_synced
                else EvalRequest(
                    code=source,
                    inputs={**state.inputs, **meta},
                    transcript=[t.model_dump(mode="json") for t in state.transcript],
                )
            )
            response = self._eval_turn(state, request, turn_index)
            if not response.protocol_error:
                state.graph.record_turn(
                    turn_index,
                    source,
                    ok=not bool(response.error),
                    live_vars=frozenset(response.variables) if state.repl_synced else None,
                )
        entry_idx = len(state.transcript)
        state.transcript.append(
            Turn(
                index=turn_index,
                code=source,
                stdout=response.stdout,
                stderr=response.stderr,
                error=response.error,
                done=response.done,
            )
        )
        meter = state.status_line(turn_index) if state.backend.supports_python_tool else ""
        obs = PromptBuilder.observation(response, turn_index, state.turn_limit, entry_idx, meter)
        exec_feedback = self._dispatch_hooks(
            state.hooks,
            replace(
                state.event(EventKind.EXEC_EXIT, turn_index),
                code=source,
                output=obs,
                stdout=response.stdout,
                error=response.error or response.stderr,
                protocol_error=response.protocol_error,
            ),
        )
        return response, obs, exec_feedback

    def _format_turn_obs(
        self,
        state: _RunState,
        source: str,
        response: EvalResponse,
        obs: str,
        exec_feedback: list[str],
    ) -> str:
        notes = [*exec_feedback, *self._repeat_advisories(state, source, response.error)]
        return f"{obs}\n\n" + "\n".join(notes) if notes else obs

    def _run_one_tool_call(
        self,
        state: _RunState,
        turn_index: int,
        call: ToolCall,
    ) -> tuple[bool, object, Message]:
        source, decode_err = CodeExtractor.decode_tool_call(call)
        response, obs, exec_feedback = self._exec_and_record(
            state, turn_index, source, pre_error=decode_err
        )
        if response.done:
            finished, value, repair = self._finalize_result(state, turn_index, response, obs)
            if finished:
                state.graph.record_stop("done")
            body = obs if finished else f"{obs}\n\n{repair}"
            return finished, value, Message(role=Role.TOOL, content=body, tool_call_id=call.id)
        body = self._format_turn_obs(state, source, response, obs, exec_feedback)
        return False, None, Message(role=Role.TOOL, content=body, tool_call_id=call.id)

    def _step_tool_calls(
        self,
        state: _RunState,
        turn_index: int,
        completion: Completion,
    ) -> tuple[bool, object]:
        finished = False
        value: object = None
        tool_replies: list[Message] = []
        for call in completion.tool_calls:
            if finished:
                tool_replies.append(
                    Message(
                        role=Role.TOOL,
                        content="(skipped: done() already completed)",
                        tool_call_id=call.id,
                    )
                )
                continue
            finished, value, reply = self._run_one_tool_call(state, turn_index, call)
            tool_replies.append(reply)
        state.messages.append(
            Message(
                role=Role.ASSISTANT,
                content=completion.text,
                reasoning_content=completion.reasoning_content,
                tool_calls=completion.tool_calls,
            )
        )
        state.messages.extend(tool_replies)
        return finished, value

    def _step_text(
        self,
        state: _RunState,
        turn_index: int,
        completion: Completion,
    ) -> tuple[bool, object]:
        source = CodeExtractor.extract(completion.text)
        response, obs, exec_feedback = self._exec_and_record(state, turn_index, source)
        stored_reply = CodeExtractor.sanitize_history(completion.text, source)
        state.messages.append(Message(role=Role.ASSISTANT, content=stored_reply))
        if response.done:
            finished, value, repair = self._finalize_result(state, turn_index, response, obs)
            if finished:
                state.graph.record_stop("done")
                return True, value
            state.messages.append(Message(role=Role.USER, content=repair))
            return False, None
        body = self._format_turn_obs(state, source, response, obs, exec_feedback)
        state.messages.append(Message(role=Role.USER, content=body))
        return False, None

    @staticmethod
    def _unresolved_error_tail(state: _RunState) -> str:
        if not state.transcript:
            return ""
        last_turn = state.transcript[-1].index
        for entry in reversed(state.transcript):
            if entry.index != last_turn:
                break
            if text := entry.error.strip():
                return text.splitlines()[-1][:200]
        return ""

    def _step_native_reply(
        self,
        state: _RunState,
        turn_index: int,
        completion: Completion,
    ) -> tuple[bool, object]:
        text = completion.text.strip()
        if not text or CodeExtractor.is_rejected_markup(completion.text):
            return self._step_text(state, turn_index, completion)
        state.empty_turns = 0
        state.messages.append(
            Message(
                role=Role.ASSISTANT,
                content=completion.text,
                reasoning_content=completion.reasoning_content,
            )
        )
        if err_tail := self._unresolved_error_tail(state):
            state.messages.append(
                Message(
                    role=Role.USER,
                    content=(
                        f"Your previous `python` turn failed with an unhandled error ({err_tail}). "
                        "Inspect and resolve/verify in `python` before finishing, or call done(value) explicitly."
                    ),
                )
            )
            return False, None
        finished, value, repair = self._finalize_result(
            state, turn_index, EvalResponse(done=True, value=completion.text), completion.text
        )
        if finished:
            state.graph.record_stop("native_reply")
            return True, value
        state.messages.append(Message(role=Role.USER, content=repair))
        return False, None

    def _step(self, state: _RunState, turn_index: int) -> tuple[bool, object]:
        model_feedback = self._dispatch_hooks(
            state.hooks, state.event(EventKind.MODEL_ENTER, turn_index)
        )
        self._append_feedback(state.messages, model_feedback)
        completion = state.backend.complete(
            tuple(state.messages),
            model=state.model,
            effort=state.invocation.effort,
        )
        state.last_context_tokens = completion.usage.input_tokens
        state.usage = Usage.sum((state.usage, completion.usage))
        state.usd += state.prices.usd(completion.usage)
        self._dispatch_hooks(
            state.hooks,
            replace(state.event(EventKind.MODEL_EXIT, turn_index), usage=completion.usage),
        )
        if completion.tool_calls:
            return self._step_tool_calls(state, turn_index, completion)
        if state.backend.supports_python_tool:
            return self._step_native_reply(state, turn_index, completion)
        return self._step_text(state, turn_index, completion)

    def _drive_turns(
        self,
        state: _RunState,
        on_turn_limit: Callable[[int], int] | None,
    ) -> object:
        turn_index = 1
        while True:
            while turn_index <= state.turn_limit:
                finished, value = self._step(state, turn_index)
                if finished:
                    return value
                turn_index += 1
            extra = on_turn_limit(state.turn_limit) if on_turn_limit else 0
            if extra <= 0:
                state.graph.record_stop("turn_limit")
                raise ReturnValidationError(
                    f"invocation exceeded max_turns={state.turn_limit} without calling done(value)"
                )
            state.turn_limit += extra

    def _execute_turns(
        self,
        state: _RunState,
        on_turn_limit: Callable[[int], int] | None,
    ) -> object:
        try:
            return self._drive_turns(state, on_turn_limit)
        except BaseException as exc:
            state.graph.record_stop(type(exc).__name__, if_unset=True)
            raise

    def run(
        self,
        invocation: Invocation,
        hooks: tuple[Hook, ...] = (),
        on_turn_limit: Callable[[int], int] | None = None,
    ) -> object:
        """Execute invocation end-to-end inside an isolated REPL and return its final value."""
        frame = Scope.current()
        all_hooks = (*frame.hooks, *hooks)
        backend, model = self._resolve_backend(invocation, frame)
        model_spec = BackendRegistry.canonical_spec(backend, model)
        ready_backends = self._ready_providers(frame)
        host_python = PromptBuilder.detect_host_python()
        run_id = secrets.token_hex(3)
        merged_inputs: dict[str, JsonValue] = {
            **frame.binding_map(),
            **invocation.inputs,
            "phi_task": invocation.task,
            "phi_model": model_spec,
            "phi_backends": list(ready_backends),
            "phi_host_python": host_python or sys.executable,
        }
        self._dispatch_hooks(
            all_hooks,
            StepEvent(
                EventKind.INVOKE_ENTER,
                frame.depth,
                0,
                invocation.task,
                run_id=run_id,
                model=model_spec,
            ),
        )
        messages = PromptBuilder.initial_messages(
            invocation,
            merged_inputs,
            system_prefix=frame.system_prefix,
            runtime_line=PromptBuilder.runtime_header(model_spec, ready_backends, host_python),
            tool_mode=backend.supports_python_tool,
        )
        controller = self._interrupt_controller(all_hooks)
        with SubprocessRepl(timeout_seconds=invocation.timeout_seconds) as repl:
            repl_token = (
                controller.register_killer(frame.depth, repl.force_kill)
                if controller is not None
                else 0
            )
            caller_tid = threading.get_ident()
            backend_token = (
                controller.register_killer(frame.depth, lambda: backend.cancel(caller_tid))
                if controller is not None
                else 0
            )
            registry = frame.registry or self._registry
            state = _RunState(
                run_id=run_id,
                invocation=invocation,
                repl=repl,
                messages=messages,
                transcript=[],
                inputs=merged_inputs,
                backend=backend,
                model=model,
                model_spec=model_spec,
                hooks=all_hooks,
                depth=frame.depth,
                turn_limit=invocation.max_turns,
                prices=registry.prices_for(model_spec),
            )
            try:
                return self._execute_turns(state, on_turn_limit)
            finally:
                if frame.depth == 0:
                    self.last_messages = tuple(state.messages)
                    self.last_graph = state.graph.snapshot()
                if controller is not None:
                    if repl_token:
                        controller.unregister_killer(repl_token)
                    if backend_token:
                        controller.unregister_killer(backend_token)

    def run_swarm(
        self,
        tasks: list[str] | tuple[str, ...],
        *,
        model: str = "",
        inputs: dict[str, JsonValue] | None = None,
        max_workers: int = 4,
    ) -> list[object]:
        """Fan out independent invocations in parallel under the active Scope and return ordered results."""
        if not tasks:
            return []
        frame = Scope.current()

        def run_one(sub_task: str) -> object:
            inv = Invocation(task=sub_task, inputs=inputs or {}, model=model)
            with Scope.merged(ScopeFrame(), depth=frame.depth + 1):
                return self.run(inv)

        return self._run_parallel(tasks, run_one, max_workers)


def scope(
    *,
    backend: Backend | None = None,
    model: str = "",
    registry: BackendRegistry | None = None,
    hooks: tuple[Hook, ...] = (),
    bindings: dict[str, JsonValue] | None = None,
) -> Scope:
    """Create a dynamic Scope propagating backend, hooks, and bindings to recursive invokes."""
    overlay = ScopeFrame(
        backend=backend,
        model=model,
        registry=registry,
        hooks=hooks,
        bindings=tuple((bindings or {}).items()),
    )
    return Scope.merged(overlay)


def invoke(
    task: str,
    *,
    hooks: tuple[Hook, ...] = (),
    inputs: dict[str, JsonValue] | None = None,
    model: str = "",
) -> object:
    """Run one recursive code-mode invocation under the active Scope and return its result."""
    invocation = Invocation(task=task, inputs=inputs or {}, model=model)
    return Runtime().run(invocation, hooks=hooks)


def delegate(
    task: str,
    *,
    hooks: tuple[Hook, ...] = (),
    inputs: dict[str, JsonValue] | None = None,
    model: str = "",
) -> object:
    """Delegate a scoped child invocation one depth deeper under the active Scope."""
    frame = Scope.current()
    with Scope.merged(ScopeFrame(), depth=frame.depth + 1):
        return invoke(task, hooks=hooks, inputs=inputs, model=model)


def swarm(
    tasks: list[str] | tuple[str, ...],
    *,
    hooks: tuple[Hook, ...] = (),
    inputs: dict[str, JsonValue] | None = None,
    model: str = "",
    max_workers: int = 4,
) -> list[object]:
    """Run independent child invocations in parallel under the active Scope."""
    with Scope.merged(ScopeFrame(hooks=hooks)):
        return Runtime().run_swarm(tasks, model=model, inputs=inputs, max_workers=max_workers)
