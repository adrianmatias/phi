"""Behaviour tests for the recursive invoke loop, dynamic scope, and composable hooks."""

import threading
import time

import pytest
from pydantic import BaseModel, Field

from phi import (
    AuthSource,
    AuthStatus,
    Backend,
    BackendError,
    BackendRegistry,
    BackendStatus,
    BudgetExceededError,
    BudgetPool,
    Completion,
    Effect,
    EffectKind,
    Effort,
    EventKind,
    Hook,
    InterruptController,
    InterruptHook,
    InterruptLevel,
    Invocation,
    Message,
    PhiError,
    RecursionLimit,
    RecursionLimitError,
    ReplError,
    ReturnType,
    ReturnValidationError,
    RunInterruptedError,
    Runtime,
    StepEvent,
    TraceHook,
    Usage,
    delegate,
    invoke,
    scope,
    swarm,
)


class ScriptedBackend(Backend):
    """Deterministic in-memory backend replaying a sequence of scripted completions."""

    def __init__(self, provider: str, replies: list[str], tokens: int = 10) -> None:
        self.provider = provider
        self.default_model = "scripted"
        self._replies = list(replies)
        self._tokens = tokens
        self.seen_messages: list[tuple[Message, ...]] = []

    def complete(
        self,
        messages: tuple[Message, ...],
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> Completion:
        """Return the next scripted completion and record the messages received."""
        _ = effort
        self.seen_messages.append(messages)
        if not self._replies:
            raise AssertionError(f"ScriptedBackend `{self.provider}` ran out of replies")
        return Completion(
            text=self._replies.pop(0),
            model=model or self.default_model,
            usage=Usage(input_tokens=self._tokens, output_tokens=self._tokens),
        )

    def status(self) -> BackendStatus:
        """Report always available."""
        return BackendStatus(provider=self.provider, kind="test", available=True, detail="scripted")

    def auth_status(self) -> AuthStatus:
        """Report local test auth."""
        return AuthStatus(provider=self.provider, source=AuthSource.LOCAL, available=True)


class _Answer(BaseModel):
    total: int = Field(description="Computed integer sum.")


class _AbortOnExec(Hook):
    def on_event(self, event: StepEvent) -> Effect:
        if event.kind is EventKind.EXEC_ENTER:
            return Effect(EffectKind.ABORT, "blocked by policy")
        return Effect.ok()


class _InjectAfterExec(Hook):
    def __init__(self) -> None:
        self.injected = False

    def on_event(self, event: StepEvent) -> Effect:
        if event.kind is EventKind.EXEC_EXIT and not self.injected:
            self.injected = True
            return Effect.inject("Remember to double the value before done().")
        return Effect.ok()


def test_multiturn_invoke_exposes_inputs_and_transcript() -> None:
    """Multi-turn invoke persists REPL state, exposes inputs, and passes transcript to turn 2."""
    backend = ScriptedBackend(
        "test",
        [
            "```python\nintermediate = base * 3\nprint(intermediate)\n```",
            "```python\nassert len(transcript) == 1\ndone(intermediate + len(transcript))\n```",
        ],
    )
    trace = TraceHook()
    with scope(backend=backend, hooks=(trace,), bindings={"base": 7}):
        result = invoke("Triple base and add transcript length.")

    assert result == 22
    assert any(item["kind"] == "invoke_exit" for item in trace.summary())
    assert "21" in backend.seen_messages[1][-1].content


def test_recursive_invoke_across_heterogeneous_backends() -> None:
    """Parent REPL code calls invoke() recursively on a second backend and returns typed output."""
    parent = ScriptedBackend(
        "parent",
        [
            "```python\nsub = invoke('double x', model='worker:fast', x=offset)\ndone({'total': sub + 2})\n```",
        ],
    )
    worker = ScriptedBackend(
        "worker",
        [
            "```python\ndone(x * 2)\n```",
        ],
    )
    registry = BackendRegistry()
    registry.register(parent)
    registry.register(worker)

    with scope(
        backend=parent,
        registry=registry,
        hooks=(RecursionLimit(2), BudgetPool(max_turns=6)),
        bindings={"offset": 10},
    ):
        answer = invoke("Delegate doubling to worker", hooks=(ReturnType(_Answer),))

    assert isinstance(answer, _Answer)
    assert answer.total == 22


def test_return_type_retries_on_validation_failure() -> None:
    """ReturnType injects a repair prompt when done() receives an invalid type, then accepts fix."""
    backend = ScriptedBackend(
        "test",
        [
            "```python\ndone('not-an-int')\n```",
            "```python\ndone(42)\n```",
        ],
    )
    with scope(backend=backend):
        result = invoke("Return an integer", hooks=(ReturnType(int),))

    assert result == 42
    assert "failed validation" in backend.seen_messages[1][-1].content


def test_recursion_limit_blocks_deep_sub_invokes() -> None:
    """RecursionLimit stops a recursive invoke that exceeds max_depth even inside try/except."""
    backend = ScriptedBackend(
        "loop",
        [
            "```python\ntry:\n    invoke('deeper')\nexcept Exception:\n    done('swallowed')\n```",
            "```python\ninvoke('too deep')\n```",
        ],
    )
    with (
        scope(backend=backend, hooks=(RecursionLimit(0),)),
        pytest.raises(RecursionLimitError, match="exceeds limit 0"),
    ):
        invoke("Recurse once")


def test_budget_pool_enforces_turns_and_tokens() -> None:
    """BudgetPool raises BudgetExceededError when either turn cap or token cap is crossed."""
    backend = ScriptedBackend("test", ["```python\nx = 1\n```", "```python\nx = 2\n```"], tokens=25)
    with (
        scope(backend=backend, hooks=(BudgetPool(max_turns=1),)),
        pytest.raises(BudgetExceededError, match="turn budget exceeded"),
    ):
        invoke("Keep looping")

    token_backend = ScriptedBackend("test", ["```python\ndone(1)\n```"], tokens=60)
    with (
        scope(backend=token_backend, hooks=(BudgetPool(max_turns=5, max_tokens=100),)),
        pytest.raises(BudgetExceededError, match="token budget exceeded"),
    ):
        invoke("Spend too many tokens")


def test_hook_abort_inject_and_missing_backend_and_max_turns() -> None:
    """Hooks can abort or inject feedback; missing backend and exhausted turns raise domain errors."""
    with pytest.raises(BackendError, match="no backend configured"):
        invoke("No backend set")

    abort_backend = ScriptedBackend("test", ["```python\ndone(1)\n```"])
    with (
        scope(backend=abort_backend, hooks=(_AbortOnExec(),)),
        pytest.raises(PhiError, match="blocked by policy"),
    ):
        invoke("Blocked")

    inject_backend = ScriptedBackend(
        "test",
        ["```python\nv = 5\n```", "```python\ndone(v * 2)\n```"],
    )
    with scope(backend=inject_backend, hooks=(_InjectAfterExec(),)):
        assert invoke("Compute v") == 10
    assert "double the value" in inject_backend.seen_messages[1][-1].content

    endless = ScriptedBackend("test", ["x = 1", "x = 2"])
    with scope(backend=endless), pytest.raises(ReturnValidationError, match="max_turns=2"):
        Runtime().run(Invocation(task="Never finishes", max_turns=2))

    extended = ScriptedBackend(
        "test",
        ["```python\nacc = 10\n```", "```python\nacc += 5\n```", "```python\ndone(acc * 2)\n```"],
    )
    limits_hit: list[int] = []
    with scope(backend=extended):
        ans = Runtime().run(
            Invocation(task="Extend seamlessly", max_turns=2),
            on_turn_limit=lambda limit: (limits_hit.append(limit), 2)[1],
        )
    assert ans == 30
    assert limits_hit == [2]
    assert "turn 1/2" in extended.seen_messages[1][-1].content
    assert "Last turn before pause" in extended.seen_messages[1][-1].content


def test_hook_validation_rejects_negative_limits() -> None:
    """Invalid hook limits raise ValueError immediately at construction."""
    with pytest.raises(ValueError, match="non-negative"):
        RecursionLimit(-1)
    with pytest.raises(ValueError, match="max_turns"):
        BudgetPool(max_turns=0)


class _EchoTaskBackend(Backend):
    """Thread-safe backend executing one code block derived directly from the task."""

    provider = "echo"
    default_model = "v1"

    def complete(
        self,
        messages: tuple[Message, ...],
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> Completion:
        _ = effort
        user = messages[-1].content
        if "SWARM_PARENT" in user:
            code = (
                "```python\n"
                "parts = swarm(['alpha', 'beta'], max_workers=2)\n"
                "single = delegate('gamma')\n"
                "done({'parts': parts, 'single': single})\n"
                "```"
            )
        else:
            first_line = user.splitlines()[1] if len(user.splitlines()) > 1 else user
            code = f"```python\nprint('ran:' + {first_line!r})\ndone({first_line!r})\n```"
        return Completion(
            text=code,
            model=model or self.default_model,
            usage=Usage(input_tokens=5, output_tokens=5),
        )

    def status(self) -> BackendStatus:
        return BackendStatus(provider=self.provider, kind="test", available=True, detail="echo")

    def auth_status(self) -> AuthStatus:
        return AuthStatus(provider=self.provider, source=AuthSource.LOCAL, available=True)


def test_hook_composition_delegate_and_parallel_swarm() -> None:
    """Hooks compose via `|`, and delegate()/swarm() run both in Python and inside the REPL."""
    backend = _EchoTaskBackend()
    trace = TraceHook()
    composed = RecursionLimit(2) | BudgetPool(max_turns=10) | trace | _InjectAfterExec()

    with scope(backend=backend, hooks=(composed,)):
        out = invoke("SWARM_PARENT")
    assert out == {"parts": ["alpha", "beta"], "single": "gamma"}
    assert any(ev.depth == 1 and ev.stdout.strip() == "ran:alpha" for ev in trace.events)

    with scope(backend=backend, hooks=(RecursionLimit(2) | trace,)):
        assert delegate("solo") == "solo"
        assert swarm(["one", "two"], max_workers=2) == ["one", "two"]
        assert swarm([]) == []

    abort_composed = TraceHook() | _AbortOnExec()
    with (
        scope(backend=backend, hooks=(abort_composed,)),
        pytest.raises(PhiError, match="blocked by policy"),
    ):
        invoke("blocked")

    clipped = ScriptedBackend(
        "clip", ["```python\nprint('a' * 15000)\n```", "```python\ndone('ok')\n```"]
    )
    with scope(backend=clipped):
        assert invoke("Print big stdout") == "ok"
    assert "truncated" in clipped.seen_messages[1][-1].content

    healed = ScriptedBackend(
        "heal",
        [
            "```python\nimport time\ntime.sleep(5)\n```",
            "```python\ndone('recovered')\n```",
        ],
    )
    with scope(backend=healed):
        assert Runtime().run(Invocation(task="Recover from timeout", timeout_seconds=0.25)) == (
            "recovered"
        )
    assert "worker restarted" in healed.seen_messages[1][-1].content

    always_hangs = ScriptedBackend(
        "hang",
        ["```python\nimport time\ntime.sleep(5)\n```"] * 3,
    )
    with (
        scope(backend=always_hangs),
        pytest.raises(ReplError, match="timed out"),
    ):
        Runtime().run(Invocation(task="Always hangs", timeout_seconds=0.2))

    dsml = ScriptedBackend(
        "dsml",
        [
            "<\uff5c\uff5cDSML\uff5c\uff5c calls>\n</\uff5cDSML\uff5c>",
            "```python\ndone('python-ok')\n```",
        ],
    )
    with scope(backend=dsml):
        assert invoke("Avoid DSML") == "python-ok"
    assert "DSML/XML tool-call markup is not supported" in dsml.seen_messages[1][-1].content


def test_interrupt_controller_pause_cancel_children_stop_and_emergency_kill() -> None:
    """InterruptHook enforces pause/resume, child-only cancel, stop turn, and emergency kill."""
    # 1) Pause then resume completes normally
    ctrl = InterruptController()
    ctrl.pause()
    assert ctrl.level is InterruptLevel.PAUSE
    threading.Timer(0.08, ctrl.resume).start()
    backend = ScriptedBackend("p", ["```python\ndone('resumed-ok')\n```"])
    with scope(backend=backend, hooks=(InterruptHook(ctrl),)):
        assert invoke("Wait for resume") == "resumed-ok"
    assert ctrl.level is InterruptLevel.NONE

    # 2) Cancel children stops depth>0 while root stays alive and handles the error
    child_ctrl = InterruptController()
    parent_b = ScriptedBackend(
        "parent",
        [
            "```python\n"
            "try:\n"
            "    delegate('slow child')\n"
            "except RuntimeError as exc:\n"
            "    done(f'root-survived:{exc}')\n"
            "```"
        ],
    )
    child_b = ScriptedBackend("child", ["```python\ndone('never')\n```"])

    class _CancelOnChild(Hook):
        def on_event(self, event: StepEvent) -> Effect:
            if event.kind is EventKind.INVOKE_ENTER and event.depth > 0:
                child_ctrl.cancel_children()
            return Effect.ok()

    reg = BackendRegistry()
    reg.register(parent_b)
    reg.register(child_b)
    with scope(
        backend=parent_b,
        registry=reg,
        hooks=(_CancelOnChild() | InterruptHook(child_ctrl),),
    ):
        assert invoke("Cancel child only") == "root-survived:delegated session cancelled"

    # 3) Stop turn kills a blocking REPL worker promptly
    stop_ctrl = InterruptController()
    slow = ScriptedBackend("slow", ["```python\nimport time\ntime.sleep(10)\n```"])
    threading.Timer(0.15, stop_ctrl.stop_turn).start()
    started = time.monotonic()
    with (
        scope(backend=slow, hooks=(InterruptHook(stop_ctrl),)),
        pytest.raises(RunInterruptedError) as exc_info,
    ):
        invoke("Stop mid-sleep")
    assert exc_info.value.level == str(InterruptLevel.STOP_TURN)
    assert time.monotonic() - started < 3.0

    # 4) Emergency kill aborts immediately with EMERGENCY_KILL level
    kill_ctrl = InterruptController()
    kill_ctrl.emergency_kill()
    with (
        scope(
            backend=ScriptedBackend("k", ["```python\ndone(1)\n```"]),
            hooks=(InterruptHook(kill_ctrl),),
        ),
        pytest.raises(RunInterruptedError) as kill_exc,
    ):
        invoke("Killed before start")
    assert kill_exc.value.level == str(InterruptLevel.EMERGENCY_KILL)


def test_live_steering_and_runtime_model_awareness() -> None:
    """Queued live steering injects at root without hijacking children; REPL exposes phi_model."""
    ctrl = InterruptController()
    ctrl.steer("   ")
    assert ctrl.pending_steering() == 0
    ctrl.steer("Use swarm for web lookups")
    assert ctrl.pending_steering() == 1
    assert ctrl.drain_steering(1) == []
    assert ctrl.pending_steering() == 1

    # Queue a second steering message right before done() on turn 1 to force a guided turn 2
    class _SteerOnExit(Hook):
        def __init__(self) -> None:
            self.sent = False

        def on_event(self, event: StepEvent) -> Effect:
            if event.kind is EventKind.EXEC_EXIT and not self.sent:
                self.sent = True
                ctrl.steer("Also report phi_model and phi_backends")
            return Effect.ok()

    backend = ScriptedBackend(
        "aware",
        [
            "```python\ndone('premature')\n```",
            "```python\ndone({'model': phi_model, 'has_self': 'aware' in phi_backends})\n```",
        ],
    )
    reg = BackendRegistry()
    reg.register(backend)
    with scope(
        backend=backend,
        registry=reg,
        hooks=(_SteerOnExit() | InterruptHook(ctrl),),
    ):
        result = invoke("Check identity and steering")

    assert result == {"model": "aware:scripted", "has_self": True}
    assert "Runtime: active model = aware:scripted" in backend.seen_messages[0][1].content
    assert "Use swarm for web lookups" in backend.seen_messages[0][1].content
    assert "[User steering]: Also report phi_model and phi_backends" in (
        backend.seen_messages[1][-1].content
    )
    assert ctrl.pending_steering() == 0


def test_empty_model_completions_surface_errors_and_abort_fast() -> None:
    """Empty model outputs never silently spin as no-op REPL turns; abort after 3 consecutive."""
    trace = TraceHook()
    backend = ScriptedBackend("empty", ["", "   ", "\n\t", "```python\ndone('never')\n```"])
    with (
        scope(backend=backend, hooks=(trace,)),
        pytest.raises(ReturnValidationError, match="no executable Python"),
    ):
        invoke("Do something")
    exec_exits = [ev for ev in trace.events if ev.kind is EventKind.EXEC_EXIT]
    assert len(exec_exits) == 2
    assert all("No executable Python" in ev.error for ev in exec_exits)
    assert len(backend.seen_messages) == 3


def test_code_extractor_handles_inner_fences_prose_doubled_fences_and_dsml_hygiene() -> None:
    """CodeExtractor preserves inner Markdown fences, skips prose, and strips DSML from history."""
    bar = "\uff5c"
    # 1) Doubled fence + trailing DSML + inner backticks in triple-quoted string + DSML history hygiene
    backend = ScriptedBackend(
        "hardened",
        [
            # Turn 1: prose with bare copy-paste fences -> rejected cleanly instead of SyntaxError
            "Draft A:\n```\nHey friend!\n```\nDraft B:\n```\nHello!\n```\n",
            # Turn 2: non-python json block + doubled python fence + trailing DSML + inner bash fence
            (
                'Plan:\n```json\n{"k": 1}\n```\n'
                f"<{bar}DSML{bar} calls>\n```python\n```python\n"
                "doc = '''# Guide\n```bash\nuv run pytest\n```\n'''\n"
                "assert 'uv run pytest' in doc\n"
                f"```\n</{bar}DSML{bar} parameter>\n</{bar}DSML{bar} calls>"
            ),
            # Turn 3: DSML invoke name="python" recovery (no backticks) + verify transcript length
            (
                f'<{bar}DSML{bar} calls>\n<{bar}DSML{bar} invoke name="python">\n'
                f'<{bar}DSML{bar} parameter name="code">done({{"doc": doc, "t": len(transcript)}})'
                f"</{bar}DSML{bar} parameter>\n</{bar}DSML{bar} invoke>\n</{bar}DSML{bar} calls>"
            ),
        ],
    )
    with scope(backend=backend):
        result = invoke("Exercise fence and DSML edge cases")

    assert isinstance(result, dict)
    assert "uv run pytest" in str(result["doc"])
    assert result["t"] == 2
    # Turn 2 and Turn 3 stored assistant history must never retain raw DSML tags
    asst_msgs = [m.content for m in backend.seen_messages[-1] if m.role == "assistant"]
    assert all("DSML" not in text for text in asst_msgs)

    # 2) Mid-message non-python DSML rejected; syntax-error fence & unclosed EOF fence handled cleanly
    bad_dsml = ScriptedBackend(
        "bad-dsml",
        [
            f'Checking.\n<{bar}DSML{bar} calls>\n<{bar}DSML{bar} invoke name="done">'
            f'<{bar}DSML{bar} parameter name="value">x</{bar}DSML{bar} parameter></{bar}DSML{bar} calls>',
            "```python\nif True print(1)\n```",
            "```python\ndone('safe')",
        ],
    )
    with scope(backend=bad_dsml):
        assert invoke("Reject fake done DSML") == "safe"
    assert "DSML/XML tool-call markup is not supported" in bad_dsml.seen_messages[1][-1].content
    assert "SyntaxError" in bad_dsml.seen_messages[2][-1].content

    # 3) Valid Python that merely mentions a DSML marker inside a string literal runs untouched
    bar = "\uff5c"
    quoted = ScriptedBackend(
        "quoted-dsml",
        [
            "```python\n"
            f"marker = '<{bar}DSML{bar} calls>'\n"
            "print(len(marker))\n"
            "```",
            "```python\ndone('ran-with-marker')\n```",
        ],
    )
    with scope(backend=quoted):
        assert invoke("Quote a DSML marker in Python") == "ran-with-marker"
    assert "DSML/XML tool-call markup is not supported" not in quoted.seen_messages[1][-1].content


def test_observation_pruning_variable_cap_and_advisory_repeat_guard() -> None:
    """Oversized stdout is pruned head+tail, variable list is capped, and repeat loops get nudged."""
    from phi.repl.protocol import EvalResponse
    from phi.runtime.engine import PromptBuilder

    big = "H" * 5000 + "M" * 5000 + "T" * 5000
    many_vars = [f"v{i:02d}" for i in range(30)]
    obs = PromptBuilder.observation(EvalResponse(stdout=big, variables=many_vars), 1, 20)
    assert len(obs) < 8_000
    assert "truncated" in obs
    assert "(+10 more)" in obs

    # Repeating identical code twice triggers an advisory nudge without blocking execution
    repeat_backend = ScriptedBackend(
        "repeat",
        [
            "```python\nx = 1\nprint(x)\n```",
            "```python\nx = 1\nprint(x)\n```",
            "```python\ndone('recovered')\n```",
        ],
    )
    with scope(backend=repeat_backend):
        assert invoke("Avoid silent repeat loops") == "recovered"
    # Message seen on turn 3 (index 2) carries the advisory repeat hint
    turn3_user = repeat_backend.seen_messages[2][-1].content
    assert "advisory" in turn3_user.lower() and "repeat" in turn3_user.lower()
