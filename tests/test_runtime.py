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
    Role,
    RunInterruptedError,
    Runtime,
    StepEvent,
    ToolCall,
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
        "clip", ["```python\nprint('a' * 35000)\n```", "```python\ndone('ok')\n```"]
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
            f"```python\nmarker = '<{bar}DSML{bar} calls>'\nprint(len(marker))\n```",
            "```python\ndone('ran-with-marker')\n```",
        ],
    )
    with scope(backend=quoted):
        assert invoke("Quote a DSML marker in Python") == "ran-with-marker"
    assert "DSML/XML tool-call markup is not supported" not in quoted.seen_messages[1][-1].content


def test_observation_pruning_variable_cap_and_advisory_repeat_guard() -> None:
    """Oversized stdout is pruned head+tail, variable list is capped, and repeat loops get nudged."""
    from phi.repl.protocol import EvalResponse
    from phi.runtime.engine import MAX_OBSERVATION_CHARS, PromptBuilder

    big = "H" * 25_000 + "M" * 10_000 + "T" * 10_000
    many_vars = [f"v{i:02d}" for i in range(30)]
    obs = PromptBuilder.observation(EvalResponse(stdout=big, variables=many_vars), 1, 20)
    assert len(obs) < MAX_OBSERVATION_CHARS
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


class _ToolScriptedBackend(Backend):
    """Deterministic tool-calling backend replaying scripted Completion objects."""

    provider = "tooltest"
    default_model = "v1"
    supports_python_tool = True

    def __init__(self, replies: list[Completion]) -> None:
        self._replies = list(replies)
        self.seen_messages: list[tuple[Message, ...]] = []

    def complete(
        self,
        messages: tuple[Message, ...],
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> Completion:
        _ = model, effort
        self.seen_messages.append(messages)
        if not self._replies:
            raise AssertionError("ran out of tool completions")
        return self._replies.pop(0)

    def status(self) -> BackendStatus:
        return BackendStatus(provider=self.provider, kind="test", available=True, detail="tool")

    def auth_status(self) -> AuthStatus:
        return AuthStatus(provider=self.provider, source=AuthSource.LOCAL, available=True)


def test_native_python_tool_loop_preserves_reasoning_and_tool_pairing() -> None:
    """Tool-enabled backends keep one user turn, replay reasoning_content, and pair every tool_call_id."""
    backend = _ToolScriptedBackend(
        [
            # Turn 1: unknown tool + valid python call + malformed JSON all in one turn
            Completion(
                text="",
                model="v1",
                reasoning_content="think-1",
                usage=Usage(input_tokens=100, output_tokens=30, reasoning_tokens=20),
                tool_calls=(
                    ToolCall(id="c1", name="bash", arguments='{"cmd": "ls"}'),
                    ToolCall(id="c2", name="python", arguments='{"code": "acc = 20\\nprint(acc)"}'),
                    ToolCall(id="c3", name="python", arguments="{bad-json"),
                ),
            ),
            # Turn 2: ReturnType failure inside tool mode -> repaired via Role.TOOL, not Role.USER
            Completion(
                text="",
                model="v1",
                reasoning_content="think-2",
                usage=Usage(input_tokens=150, output_tokens=20, reasoning_tokens=5),
                tool_calls=(
                    ToolCall(id="c4", name="python", arguments='{"code": "done(\'bad\')"}'),
                ),
            ),
            # Turn 3: valid done() + second trailing call skipped with matching Role.TOOL reply
            Completion(
                text="",
                model="v1",
                reasoning_content="think-3",
                usage=Usage(input_tokens=180, output_tokens=25, reasoning_tokens=6),
                tool_calls=(
                    ToolCall(id="c5", name="python", arguments='{"code": "done(acc * 2 + 2)"}'),
                    ToolCall(id="c6", name="python", arguments='{"code": "print(999)"}'),
                ),
            ),
        ]
    )
    trace = TraceHook()
    rt = Runtime()
    with scope(backend=backend, hooks=(trace,)):
        ans = rt.run(Invocation(task="Compute 42 via native tool"), hooks=(ReturnType(int),))

    assert ans == 42
    assert "Call the `python` tool" in backend.seen_messages[0][0].content
    # Entire 3-turn invocation keeps exactly ONE Role.USER message so interleaved CoT survives
    turn3_msgs = backend.seen_messages[2]
    assert sum(1 for m in turn3_msgs if m.role is Role.USER) == 1
    asst_msgs = [m for m in turn3_msgs if m.role is Role.ASSISTANT]
    assert [m.reasoning_content for m in asst_msgs] == ["think-1", "think-2"]
    tool_msgs = [m for m in turn3_msgs if m.role is Role.TOOL]
    assert [m.tool_call_id for m in tool_msgs] == ["c1", "c2", "c3", "c4"]
    assert "Unknown tool `bash`" in tool_msgs[0].content
    assert "20" in tool_msgs[1].content
    assert "Malformed JSON" in tool_msgs[2].content
    assert "failed validation" in tool_msgs[3].content

    # Final last_messages pairs c5 and skipped c6 with Role.TOOL, and TUI resume closes cleanly
    final_tools = [m for m in rt.last_messages if m.role is Role.TOOL]
    assert [m.tool_call_id for m in final_tools][-2:] == ["c5", "c6"]
    assert "skipped" in final_tools[-1].content
    assert trace.usage().reasoning_tokens == 31
    assert any(item["code"] and item["kind"] == "exec_exit" for item in trace.summary())

    # Resuming with prefix_messages inserts Assistant("Done.") between trailing Role.TOOL and next USER
    followup = _ToolScriptedBackend(
        [
            Completion(
                text="",
                model="v1",
                tool_calls=(ToolCall(id="c7", name="python", arguments='{"code": "done(99)"}'),),
            )
        ]
    )
    with scope(backend=followup):
        assert Runtime().run(Invocation(task="Follow up", prefix_messages=rt.last_messages)) == 99
    resumed_tail = followup.seen_messages[0][-3:]
    assert [m.role for m in resumed_tail] == [Role.TOOL, Role.ASSISTANT, Role.USER]

    # Truncated prefix ending with partially answered tool_calls gets synthetic replies before USER
    dangling_prefix = (
        Message(role=Role.SYSTEM, content="sys"),
        Message(role=Role.USER, content="start"),
        Message(
            role=Role.ASSISTANT,
            content="",
            tool_calls=(
                ToolCall(id="d1", name="python", arguments='{"code": "x=1"}'),
                ToolCall(id="d2", name="python", arguments='{"code": "y=2"}'),
            ),
        ),
        Message(role=Role.TOOL, content="ok", tool_call_id="d1"),
    )
    repair_backend = _ToolScriptedBackend(
        [
            Completion(
                text="",
                model="v1",
                tool_calls=(ToolCall(id="d3", name="python", arguments='{"code": "done(7)"}'),),
            )
        ]
    )
    with scope(backend=repair_backend):
        assert Runtime().run(Invocation(task="Resume", prefix_messages=dangling_prefix)) == 7
    repaired = repair_backend.seen_messages[0]
    assert [m.role for m in repaired[-4:]] == [Role.TOOL, Role.TOOL, Role.ASSISTANT, Role.USER]
    assert repaired[-3].tool_call_id == "d2" and "interrupted" in repaired[-3].content


def test_host_python_detection_surfaces_isolated_repl_mismatch(
    tmp_path: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When project Python differs from phi's isolated REPL venv, Runtime exposes phi_host_python."""
    from pathlib import Path

    from phi.runtime.engine import PromptBuilder

    proj = Path(str(tmp_path))
    fake_py = proj / ".venv" / "bin" / "python"
    fake_py.parent.mkdir(parents=True)
    fake_py.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_py.chmod(0o755)
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    assert PromptBuilder.detect_host_python(proj) == str(fake_py)

    # When cwd is inside phi's own repo (.venv == sys.prefix), no mismatch is reported
    monkeypatch.chdir(proj)
    backend = _ToolScriptedBackend(
        [
            Completion(
                text="",
                model="v1",
                tool_calls=(
                    ToolCall(id="h1", name="python", arguments='{"code": "done(phi_host_python)"}'),
                ),
            )
        ]
    )
    with scope(backend=backend):
        seen_py = invoke("Inspect host python")
    assert seen_py == str(fake_py)
    assert f"host python = {fake_py}" in backend.seen_messages[0][1].content


def test_metacognitive_repl_state_child_effort_routing_and_done_tool_alias() -> None:
    """REPL exposes phi_task and live phi_state, routes child effort dynamically, and accepts done tool."""
    seen_efforts: list[Effort] = []

    class _EffortRecorderBackend(Backend):
        provider = "meta"
        default_model = "v1"
        supports_python_tool = True

        def __init__(self, replies: list[Completion]) -> None:
            self._replies = list(replies)

        def complete(
            self,
            messages: tuple[Message, ...],
            model: str = "",
            effort: Effort = Effort.MEDIUM,
        ) -> Completion:
            _ = messages, model
            seen_efforts.append(effort)
            return self._replies.pop(0)

        def status(self) -> BackendStatus:
            return BackendStatus(provider=self.provider, kind="test", available=True, detail="m")

        def auth_status(self) -> AuthStatus:
            return AuthStatus(provider=self.provider, source=AuthSource.LOCAL, available=True)

    backend = _EffortRecorderBackend(
        [
            # Parent turn 1 (effort=high): delegates child at effort="low" and inspects phi_task/phi_state
            Completion(
                text="",
                model="v1",
                usage=Usage(input_tokens=100, output_tokens=40, reasoning_tokens=15),
                tool_calls=(
                    ToolCall(
                        id="p1",
                        name="python",
                        arguments=(
                            "{\"code\": \"sub = delegate('audit', effort='low'); "
                            "print(phi_task, phi_state['turn'], phi_state['output_tokens'], sub)\"}"
                        ),
                    ),
                ),
            ),
            # Child turn 1 (effort=low): returns its own phi_state effort via native `done` tool alias
            Completion(
                text="",
                model="v1",
                usage=Usage(input_tokens=50, output_tokens=10, reasoning_tokens=2),
                tool_calls=(
                    ToolCall(
                        id="ch1",
                        name="python",
                        arguments='{"code": "done(phi_state[\'effort\'])"}',
                    ),
                ),
            ),
            # Parent turn 2: calls native `done` tool alias directly with payload
            Completion(
                text="",
                model="v1",
                usage=Usage(input_tokens=150, output_tokens=20, reasoning_tokens=4),
                tool_calls=(ToolCall(id="p2", name="done", arguments='{"value": "verified-ok"}'),),
            ),
        ]
    )
    with scope(backend=backend):
        result = Runtime().run(Invocation(task="Verify contract", effort=Effort.HIGH))

    assert result == "verified-ok"
    assert seen_efforts == [Effort.HIGH, Effort.LOW, Effort.HIGH]


def test_execution_graph_zero_loss_observation_and_honest_anchor_manifest(
    tmp_path: object,
) -> None:
    """phi_graph tracks AST def-use + typed child edges; clipping points to transcript[-1]; anchors show omitted."""
    from pathlib import Path

    from phi.repl.protocol import EvalResponse
    from phi.runtime.context import WorkspaceContext
    from phi.runtime.engine import PromptBuilder

    assert isinstance(tmp_path, Path)
    # 1. Honest WorkspaceContext manifest surfaces both loaded and budget-omitted anchors
    (tmp_path / "AGENTS.md").write_text("short rules", encoding="utf-8")
    (tmp_path / "objective.md").write_text("x" * 500, encoding="utf-8")
    prefix = WorkspaceContext(root=tmp_path, max_chars=80).render_prefix()
    assert "loaded: AGENTS.md" in prefix
    assert "omitted (exceeded budget): objective.md" in prefix
    all_omitted = WorkspaceContext(root=tmp_path, max_chars=5).render_prefix()
    assert "loaded: (none)" in all_omitted and "AGENTS.md" in all_omitted

    # 2. Zero-loss observation clipping includes structural outline and exact transcript[idx] provenance
    head = "line\n" * 5_500
    middle = "\ndef hidden_target():\n    pass\n" + ("mid\n" * 2_500) + "\nclass DeepNode:\n    pass\n"
    tail = "end\n" * 2_000
    obs = PromptBuilder.observation(EvalResponse(stdout=head + middle + tail), 1, 10, 0)
    assert "transcript[0]['stdout']" in obs
    assert "def hidden_target():" in obs
    assert "class DeepNode:" in obs

    # 3. Live phi_graph records AST def-use edges, disconnected turns, errors, and typed child edges
    graph_backend = _ToolScriptedBackend(
        [
            Completion(
                text="",
                model="v1",
                tool_calls=(
                    ToolCall(
                        id="g1",
                        name="python",
                        arguments='{"code": "seed = 21\\nunused = 99\\nprint(seed)"}',
                    ),
                ),
            ),
            # Turn 2: runtime error (recorded in error_turns, NOT disconnected_turns or _defined_by)
            Completion(
                text="",
                model="v1",
                tool_calls=(
                    ToolCall(id="g2", name="python", arguments='{"code": "1 / 0\\nghost = 7"}'),
                ),
            ),
            # Turn 3: successful disconnected turn (no incoming def-use edge)
            Completion(
                text="",
                model="v1",
                tool_calls=(
                    ToolCall(id="g3", name="python", arguments='{"code": "print(\'solo\')"}'),
                ),
            ),
            # Turn 4: AugAssign on `seed`, delegates child, and inspects live phi_graph
            Completion(
                text="",
                model="v1",
                tool_calls=(
                    ToolCall(
                        id="g4",
                        name="python",
                        arguments=(
                            '{"code": "seed += 21; sub = delegate(\'check\'); '
                            'done({\'doubled\': seed, \'sub\': sub, \'graph\': phi_graph})"}'
                        ),
                    ),
                ),
            ),
            # Child turn
            Completion(
                text="",
                model="v1",
                tool_calls=(
                    ToolCall(id="gc1", name="python", arguments='{"code": "done(\'child-ok\')"}'),
                ),
            ),
        ]
    )
    runtime = Runtime()
    with scope(backend=graph_backend):
        out = runtime.run(Invocation(task="Inspect graph"))
    assert isinstance(out, dict)
    assert out["doubled"] == 42
    assert out["sub"] == "child-ok"
    final_graph = runtime.last_graph
    assert final_graph["turns"] == 4
    edges = final_graph["edges"]
    assert isinstance(edges, list) and [1, 1, 4, 4, "seed"] in edges
    assert final_graph["disconnected_turns"] == [3]
    assert final_graph["error_turns"] == [2]
    unconsumed = final_graph["unconsumed_writes"]
    assert isinstance(unconsumed, list) and "unused" in unconsumed and "ghost" not in unconsumed
    children = final_graph["children"]
    assert isinstance(children, list) and len(children) == 1
    first_child = children[0]
    assert isinstance(first_child, dict)
    assert first_child["kind"] == "delegate" and first_child["ok"] is True

    # 4. Native tool mode accepts plain non-tool reply directly (validating ReturnType if attached)
    #    and renders inline live telemetry + graph meter on tool observations.
    native_backend = _ToolScriptedBackend(
        [
            Completion(
                text="",
                model="v1",
                usage=Usage(input_tokens=200, cached_tokens=150, output_tokens=30),
                tool_calls=(ToolCall(id="n1", name="python", arguments='{"code": "x = 7\\nprint(x)"}'),),
            ),
            # Plain text with illustrative python fence — must finish directly, NOT execute fence!
            Completion(
                text="Final plan:\n```python\nthis_is_illustrative_not_executed()\n```",
                model="v1",
                usage=Usage(input_tokens=250, cached_tokens=200, output_tokens=20),
                tool_calls=(),
            ),
        ]
    )
    with scope(backend=native_backend):
        plan_out = Runtime().run(Invocation(task="Write plan"))
    assert isinstance(plan_out, str) and "this_is_illustrative_not_executed" in plan_out
    tool_obs = native_backend.seen_messages[1][-1].content
    assert "[turn 1/" in tool_obs and "ctx 200" in tool_obs and "graph:" in tool_obs

    # Symbolic error-tail guard: plain reply right after a failed python turn is rejected until resolved
    guarded_backend = _ToolScriptedBackend(
        [
            Completion(
                text="",
                model="v1",
                usage=Usage(input_tokens=100, output_tokens=10),
                tool_calls=(ToolCall(id="e1", name="python", arguments='{"code": "1 / 0"}'),),
            ),
            Completion(text="All tests pass!", model="v1", tool_calls=()),
            Completion(
                text="",
                model="v1",
                usage=Usage(input_tokens=150, output_tokens=10),
                tool_calls=(ToolCall(id="e2", name="python", arguments='{"code": "print(\'verified\')"}'),),
            ),
            Completion(text="Actually verified now.", model="v1", tool_calls=()),
        ]
    )
    with scope(backend=guarded_backend):
        assert Runtime().run(Invocation(task="Fix and verify")) == "Actually verified now."
    assert "unhandled error" in guarded_backend.seen_messages[2][-1].content

    # Multi-call parallel turn tracks intra-turn def-use edges, unique turn lists, and stop_reason
    par_backend = _ToolScriptedBackend(
        [
            Completion(
                text="",
                model="v1",
                usage=Usage(input_tokens=100, output_tokens=20),
                tool_calls=(
                    ToolCall(id="p1", name="python", arguments='{"code": "val = 21"}'),
                    ToolCall(id="p2", name="python", arguments='{"code": "print(val * 2)"}'),
                ),
            ),
            Completion(
                text="",
                model="v1",
                usage=Usage(input_tokens=150, output_tokens=20),
                tool_calls=(
                    ToolCall(id="p3", name="python", arguments='{"code": "1 / 0"}'),
                    ToolCall(id="p4", name="python", arguments='{"code": "1 / 0"}'),
                ),
            ),
            Completion(
                text="",
                model="v1",
                usage=Usage(input_tokens=180, output_tokens=15),
                tool_calls=(ToolCall(id="p5", name="python", arguments='{"code": "done(val * 2)"}'),),
            ),
        ]
    )
    rt_par = Runtime()
    with scope(backend=par_backend):
        assert rt_par.run(Invocation(task="Parallel graph test")) == 42
    assert rt_par.last_graph["turns"] == 3
    assert rt_par.last_graph["steps"] == 5
    par_edges = rt_par.last_graph["edges"]
    assert isinstance(par_edges, list) and [1, 1, 1, 2, "val"] in par_edges
    assert rt_par.last_graph["error_turns"] == [2]
    assert rt_par.last_graph["stop_reason"] == "done"

    # ReturnType(int) rejects plain text reply and repairs cleanly via done(int)
    typed_backend = _ToolScriptedBackend(
        [
            Completion(text="forty-two", model="v1", tool_calls=()),
            Completion(
                text="",
                model="v1",
                tool_calls=(ToolCall(id="t1", name="python", arguments='{"code": "done(42)"}'),),
            ),
        ]
    )
    with scope(backend=typed_backend):
        assert Runtime().run(Invocation(task="Return int"), hooks=(ReturnType(int),)) == 42


def test_error_guard_and_graph_invariants() -> None:
    """Error guard persists across repeated plain replies and parallel partial failures; graph is acyclic."""
    from phi.runtime.graph import TurnNode

    # 1. P1-1: repeated plain replies after a failed python turn stay rejected until python succeeds
    repeated_plain = _ToolScriptedBackend(
        [
            Completion(
                text="",
                model="v1",
                tool_calls=(ToolCall(id="r1", name="python", arguments='{"code": "1 / 0"}'),),
            ),
            Completion(text="First false claim", model="v1", tool_calls=()),
            Completion(text="Second false claim", model="v1", tool_calls=()),
            Completion(
                text="",
                model="v1",
                tool_calls=(ToolCall(id="r2", name="python", arguments='{"code": "print(\'ok\')"}'),),
            ),
            Completion(text="Resolved after check", model="v1", tool_calls=()),
        ]
    )
    rt_rep = Runtime()
    with scope(backend=repeated_plain):
        assert rt_rep.run(Invocation(task="Persist guard")) == "Resolved after check"
    assert len(repeated_plain.seen_messages) == 5
    assert "unhandled error" in repeated_plain.seen_messages[2][-1].content
    assert "unhandled error" in repeated_plain.seen_messages[3][-1].content
    assert rt_rep.last_graph["stop_reason"] == "native_reply"

    # 2. P1-2: parallel [fail, success] tool turn still blocks a subsequent plain reply
    par_partial_fail = _ToolScriptedBackend(
        [
            Completion(
                text="",
                model="v1",
                tool_calls=(
                    ToolCall(id="pf1", name="python", arguments='{"code": "1 / 0"}'),
                    ToolCall(id="pf2", name="python", arguments='{"code": "print(\'second ok\')"}'),
                ),
            ),
            Completion(text="Premature finish", model="v1", tool_calls=()),
            Completion(
                text="",
                model="v1",
                tool_calls=(ToolCall(id="pf3", name="python", arguments='{"code": "print(\'fixed\')"}'),),
            ),
            Completion(text="Verified finish", model="v1", tool_calls=()),
        ]
    )
    with scope(backend=par_partial_fail):
        assert Runtime().run(Invocation(task="Parallel partial error")) == "Verified finish"
    assert len(par_partial_fail.seen_messages) == 4
    assert "unhandled error" in par_partial_fail.seen_messages[2][-1].content

    # 3. P1-3: stage-qualified edges [src_turn, src_step, dst_turn, dst_step, sym] form a strict DAG
    dag_backend = _ToolScriptedBackend(
        [
            Completion(
                text="",
                model="v1",
                tool_calls=(
                    ToolCall(id="d1", name="python", arguments='{"code": "val = 7"}'),
                    ToolCall(id="d2", name="python", arguments='{"code": "print(val * 3)"}'),
                ),
            ),
            Completion(
                text="",
                model="v1",
                tool_calls=(ToolCall(id="d3", name="python", arguments='{"code": "done(val)"}'),),
            ),
        ]
    )
    rt_dag = Runtime()
    with scope(backend=dag_backend):
        assert rt_dag.run(Invocation(task="Acyclic stage edges")) == 7
    dag_edges = rt_dag.last_graph["edges"]
    assert isinstance(dag_edges, list)
    assert [1, 1, 1, 2, "val"] in dag_edges
    assert [1, 1, 2, 3, "val"] in dag_edges
    assert all(
        isinstance(e, list)
        and len(e) == 5
        and isinstance(e[0], int)
        and isinstance(e[1], int)
        and isinstance(e[2], int)
        and isinstance(e[3], int)
        and (e[0], e[1]) < (e[2], e[3])
        for e in dag_edges
    )

    # 4. P1-4: exceptional terminal paths record a deterministic non-empty stop_reason
    empty_backend = _ToolScriptedBackend(
        [
            Completion(text="", model="v1", tool_calls=()),
            Completion(text="", model="v1", tool_calls=()),
            Completion(text="", model="v1", tool_calls=()),
        ]
    )
    rt_empty = Runtime()
    with pytest.raises(ReturnValidationError), scope(backend=empty_backend):
        rt_empty.run(Invocation(task="Empty replies"))
    assert rt_empty.last_graph["stop_reason"] == "ReturnValidationError"

    # 5. P1-7: TurnNode requires keyword arguments so positional misbinding is impossible
    node = TurnNode(turn=1, step=1, reads=(), writes=("x",), calls=(), ok=True, disconnected=False)
    assert node.turn == 1 and node.step == 1
    with pytest.raises(TypeError):
        type.__call__(TurnNode, 1, ("x",), ("y",), (), True, False)
