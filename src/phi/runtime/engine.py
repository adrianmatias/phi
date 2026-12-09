"""The core recursive invoke, delegate, and parallel swarm loop over SubprocessRepl and Hooks."""

import contextvars
import re
import secrets
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from pydantic import JsonValue, TypeAdapter

from phi.backends.base import Backend
from phi.backends.registry import BackendRegistry
from phi.core.errors import BackendError, PhiError, ReplError, ReturnValidationError
from phi.core.models import (
    Effect,
    EffectKind,
    EventKind,
    Invocation,
    Message,
    Role,
    StepEvent,
    Turn,
    Usage,
)
from phi.hooks.base import CompositeHook, Hook, InterruptController, InterruptHook, ReturnType
from phi.repl.protocol import CallbackRequest, EvalRequest, EvalResponse
from phi.repl.subprocess import SubprocessRepl
from phi.runtime.scope import Scope, ScopeFrame

FENCED_PYTHON = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL)
JSON_VALUE: TypeAdapter[JsonValue] = TypeAdapter(JsonValue)
MAX_OBSERVATION_CHARS = 12_000
MAX_CONSECUTIVE_REPL_FAILURES = 3
CHILD_MAX_TURNS = 40

SYSTEM_PROMPT = (
    "You are phi, a minimal Python code-mode agent running inside an isolated REPL.\n"
    "Every response must contain executable Python inside a ```python ... ``` block.\n"
    "Never emit XML/DSML tool-call tags; write plain Python directly inside ```python ... ```.\n"
    "Available builtins in your namespace:\n"
    "- done(value): finish the task and return a clear human-readable Markdown summary (or typed value if requested).\n"
    "- invoke(task, *, model='', **inputs): recursively spawn a child phi invocation.\n"
    "- delegate(task, *, model='', **inputs): delegate a scoped sub-task to an inspectable child.\n"
    "- swarm(tasks, *, model='', max_workers=4, **inputs): run independent sub-tasks in parallel.\n"
    "- transcript: list of prior turns (code, stdout, stderr, error) for self-inspection.\n"
    "For invoke/delegate/swarm, leave model='' to inherit the active backend, or pass `provider:model`.\n"
    "All provided inputs are already bound as top-level Python variables.\n"
    "Execute the task completely rather than echoing instructions, then pass the full outcome to done(value)."
)


class CodeExtractor:
    """Extracts executable Python source from a model completion."""

    @staticmethod
    def extract(text: str) -> str:
        """Return joined fenced code blocks when present, otherwise stripped raw text."""
        blocks = [block.strip() for block in FENCED_PYTHON.findall(text) if block.strip()]
        return "\n\n".join(blocks) if blocks else text.strip()

    @staticmethod
    def is_dsml_markup(source: str) -> bool:
        """Return True when the model emitted raw DSML tool-call markup instead of Python."""
        stripped = source.lstrip()
        return stripped.startswith("<") and "DSML" in stripped[:40]


class PromptBuilder:
    """Constructs initial prompts and formatted REPL turn observations."""

    @staticmethod
    def initial_messages(
        invocation: Invocation,
        inputs: dict[str, JsonValue],
        system_prefix: str = "",
    ) -> list[Message]:
        """Build or extend the append-only message list preserving the exact KV-cache prefix."""
        names = ", ".join(sorted(inputs)) or "(none)"
        user_text = f"Task:\n{invocation.task}\n\nBound input variables: {names}"
        if invocation.prefix_messages:
            messages = list(invocation.prefix_messages)
            if messages[-1].role is Role.USER:
                messages.append(Message(role=Role.ASSISTANT, content="Paused before completion."))
            messages.append(Message(role=Role.USER, content=user_text))
            return messages
        static_prefix = invocation.system_prefix or system_prefix
        system_text = f"{SYSTEM_PROMPT}\n\n{static_prefix}" if static_prefix else SYSTEM_PROMPT
        return [
            Message(role=Role.SYSTEM, content=system_text),
            Message(role=Role.USER, content=user_text),
        ]

    @staticmethod
    def _clip(text: str) -> str:
        if len(text) <= MAX_OBSERVATION_CHARS:
            return text
        half = MAX_OBSERVATION_CHARS // 2
        omitted = len(text) - MAX_OBSERVATION_CHARS
        return f"{text[:half]}\n...[truncated {omitted} chars]...\n{text[-half:]}"

    @staticmethod
    def observation(
        response: EvalResponse,
        turn_index: int = 0,
        max_turns: int = 0,
    ) -> str:
        """Render captured stdout, stderr, error, live variables, and turn progress."""
        labeled = (
            ("stdout", PromptBuilder._clip(response.stdout.rstrip())),
            ("stderr", PromptBuilder._clip(response.stderr.rstrip())),
            ("error", PromptBuilder._clip(response.error.rstrip())),
        )
        parts = [f"{name}:\n{text}" for name, text in labeled if text] or ["(no output)"]
        vars_line = ", ".join(response.variables) or "(none)"
        progress = f" (turn {turn_index}/{max_turns})" if max_turns > 0 else ""
        warning = (
            "\nLast turn before pause: finish up and call done(value) with your results."
            if max_turns > 1 and turn_index == max_turns - 1
            else ""
        )
        parts.append(
            f"variables: {vars_line}{progress}\nContinue in Python or call done(value).{warning}"
        )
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
    repl_failures: int = 0


class Runtime:
    """Executes an Invocation inside an isolated SubprocessRepl with composable Hooks."""

    def __init__(self, registry: BackendRegistry | None = None) -> None:
        self._registry = registry or BackendRegistry()
        self.last_messages: tuple[Message, ...] = ()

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

    def _run_one_child(
        self,
        task: str,
        request: CallbackRequest,
        parent: Invocation,
        depth: int,
    ) -> JsonValue:
        child = Invocation(
            task=task,
            inputs=request.inputs,
            model=request.model or parent.model,
            effort=parent.effort,
            max_turns=min(parent.max_turns, CHILD_MAX_TURNS),
            timeout_seconds=parent.timeout_seconds,
            system_prefix=parent.system_prefix,
        )
        with Scope.merged(ScopeFrame(), depth=depth):
            result = self.run(child)
        return JSON_VALUE.validate_python(result)

    def _run_child(self, request: CallbackRequest, parent: Invocation, depth: int) -> JsonValue:
        if request.tasks:
            workers = min(max(1, request.max_workers), len(request.tasks))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [
                    pool.submit(
                        contextvars.copy_context().run,
                        self._run_one_child,
                        sub_task,
                        request,
                        parent,
                        depth,
                    )
                    for sub_task in request.tasks
                ]
                return [fut.result() for fut in futures]
        return self._run_one_child(request.task, request, parent, depth)

    def _finalize(
        self,
        state: _RunState,
        turn_index: int,
        response: EvalResponse,
        obs: str,
    ) -> tuple[bool, object]:
        event = StepEvent(
            EventKind.INVOKE_EXIT,
            state.depth,
            turn_index,
            state.invocation.task,
            usage=Usage(),
            output=obs,
            stdout=response.stdout,
            result=response.value,
            run_id=state.run_id,
            model=state.model_spec,
        )
        feedback = self._dispatch_hooks(state.hooks, event)
        if not feedback:
            return True, self._validated_result(state.hooks, response.value)
        state.messages.append(Message(role=Role.USER, content="\n".join(feedback)))
        return False, None

    @staticmethod
    def _interrupt_controller(hooks: tuple[Hook, ...]) -> InterruptController | None:
        for hook in Runtime._flatten_hooks(hooks):
            if isinstance(hook, InterruptHook):
                return hook.controller
        return None

    def _eval_turn(self, state: _RunState, request: EvalRequest) -> EvalResponse:
        if CodeExtractor.is_dsml_markup(request.code):
            return EvalResponse(
                error=(
                    "DSML/XML tool-call markup is not supported in phi. "
                    "Write plain Python inside a ```python ... ``` block "
                    "(use stdlib, delegate(), swarm(), or done(value))."
                )
            )
        controller = self._interrupt_controller(state.hooks)
        try:
            response = state.repl.evaluate(
                request,
                on_callback=lambda cb: self._run_child(cb, state.invocation, state.depth + 1),
            )
            state.repl_failures = 0
            return response
        except ReplError as exc:
            if controller is not None:
                controller.check(state.depth)
            state.repl_failures += 1
            if state.repl_failures >= MAX_CONSECUTIVE_REPL_FAILURES:
                raise
            state.repl.restart()
            secs = state.invocation.timeout_seconds
            return EvalResponse(
                error=(
                    f"{exc} (limit {secs:.0f}s); REPL worker restarted with a clean namespace. "
                    "Split slow work into smaller commands or pass explicit subprocess timeouts."
                )
            )

    def _step(self, state: _RunState, turn_index: int) -> tuple[bool, object]:
        task = state.invocation.task
        self._dispatch_hooks(
            state.hooks,
            StepEvent(
                EventKind.MODEL_ENTER,
                state.depth,
                turn_index,
                task,
                run_id=state.run_id,
                model=state.model_spec,
            ),
        )
        completion = state.backend.complete(
            tuple(state.messages),
            model=state.model,
            effort=state.invocation.effort,
        )
        self._dispatch_hooks(
            state.hooks,
            StepEvent(
                EventKind.MODEL_EXIT,
                state.depth,
                turn_index,
                task,
                usage=completion.usage,
                run_id=state.run_id,
                model=state.model_spec,
            ),
        )
        source = CodeExtractor.extract(completion.text)
        self._dispatch_hooks(
            state.hooks,
            StepEvent(
                EventKind.EXEC_ENTER,
                state.depth,
                turn_index,
                task,
                code=source,
                run_id=state.run_id,
                model=state.model_spec,
            ),
        )
        request = EvalRequest(
            code=source,
            inputs=state.inputs,
            transcript=[t.model_dump(mode="json") for t in state.transcript],
        )
        response = self._eval_turn(state, request)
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
        obs = PromptBuilder.observation(response, turn_index, state.turn_limit)
        exec_feedback = self._dispatch_hooks(
            state.hooks,
            StepEvent(
                EventKind.EXEC_EXIT,
                state.depth,
                turn_index,
                task,
                code=source,
                output=obs,
                stdout=response.stdout,
                error=response.error or response.stderr,
                run_id=state.run_id,
                model=state.model_spec,
            ),
        )
        state.messages.append(Message(role=Role.ASSISTANT, content=completion.text))
        if response.done:
            return self._finalize(state, turn_index, response, obs)
        extra = ("\n\n" + "\n".join(exec_feedback)) if exec_feedback else ""
        state.messages.append(Message(role=Role.USER, content=obs + extra))
        return False, None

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
                raise ReturnValidationError(
                    f"invocation exceeded max_turns={state.turn_limit} without calling done(value)"
                )
            state.turn_limit += extra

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
        model_spec = f"{backend.provider}:{model or 'default'}"
        run_id = secrets.token_hex(3)
        merged_inputs = {**frame.binding_map(), **invocation.inputs}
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
        )
        controller = self._interrupt_controller(all_hooks)
        with SubprocessRepl(timeout_seconds=invocation.timeout_seconds) as repl:
            token = (
                controller.register_killer(frame.depth, repl.force_kill)
                if controller is not None
                else 0
            )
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
            )
            try:
                return self._drive_turns(state, on_turn_limit)
            finally:
                if frame.depth == 0:
                    self.last_messages = tuple(state.messages)
                if controller is not None and token:
                    controller.unregister_killer(token)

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
        workers = min(max(1, max_workers), len(tasks))

        def run_one(sub_task: str) -> object:
            inv = Invocation(task=sub_task, inputs=inputs or {}, model=model)
            with Scope.merged(ScopeFrame(), depth=frame.depth + 1):
                return self.run(inv)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(contextvars.copy_context().run, run_one, item) for item in tasks]
            return [fut.result() for fut in futures]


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
