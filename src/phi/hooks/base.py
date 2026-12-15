"""Built-in composable Hook protocol (`a | b`), interrupts, and batteries."""

import contextlib
import json
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Callable

from pydantic import JsonValue, TypeAdapter, ValidationError

from phi.core.errors import BudgetExceededError, RecursionLimitError, RunInterruptedError
from phi.core.models import Effect, EffectKind, EventKind, InterruptLevel, Prices, StepEvent, Usage


class Hook(ABC):
    """Composable lifecycle interceptor that observes a StepEvent and returns a typed Effect."""

    @abstractmethod
    def on_event(self, event: StepEvent) -> Effect:
        """React to a lifecycle event and return an Effect steering the runtime loop."""

    def __or__(self, other: Hook) -> CompositeHook:
        """Compose two hooks left-to-right into one CompositeHook."""
        left = self.hooks if isinstance(self, CompositeHook) else (self,)
        right = other.hooks if isinstance(other, CompositeHook) else (other,)
        return CompositeHook((*left, *right))


class CompositeHook(Hook):
    """Algebraic composition of multiple Hooks executed left-to-right as a single Hook."""

    def __init__(self, hooks: tuple[Hook, ...]) -> None:
        flat: list[Hook] = []
        for hook in hooks:
            if isinstance(hook, CompositeHook):
                flat.extend(hook.hooks)
            else:
                flat.append(hook)
        self.hooks: tuple[Hook, ...] = tuple(flat)

    def on_event(self, event: StepEvent) -> Effect:
        """Forward event through every composed hook, aborting immediately or joining injections."""
        messages: list[str] = []
        for hook in self.hooks:
            effect = hook.on_event(event)
            if effect.kind is EffectKind.ABORT:
                return effect
            if effect.kind is EffectKind.INJECT and effect.message:
                messages.append(effect.message)
        return Effect.inject("\n".join(messages)) if messages else Effect.ok()


class RecursionLimit(Hook):
    """Guards recursive invoke depth across nested sub-invokes."""

    def __init__(self, max_depth: int = 3) -> None:
        if max_depth < 0:
            raise ValueError("max_depth must be non-negative")
        self.max_depth = max_depth

    def on_event(self, event: StepEvent) -> Effect:
        """Raise RecursionLimitError when entering a depth beyond max_depth."""
        if event.kind is EventKind.INVOKE_ENTER and event.depth > self.max_depth:
            raise RecursionLimitError(
                f"recursion depth {event.depth} exceeds limit {self.max_depth}"
            )
        return Effect.ok()


class BudgetPool(Hook):
    """Shared turn, token, and USD budget enforced across an invocation tree."""

    def __init__(
        self,
        max_turns: int = 20,
        max_tokens: int = 0,
        max_usd: float = 0.0,
        prices: Prices | None = None,
    ) -> None:
        if max_turns < 1 or max_tokens < 0 or max_usd < 0:
            raise ValueError("max_turns must be >= 1 and max_tokens, max_usd >= 0")
        self.max_turns = max_turns
        self.max_tokens = max_tokens
        self.max_usd = max_usd
        self.prices = prices or Prices()
        self.turns_used = 0
        self.tokens_used = 0
        self.usd_used = 0.0
        self._lock = threading.Lock()

    def on_event(self, event: StepEvent) -> Effect:
        """Account turns, tokens, and USD on MODEL_EXIT and raise when a cap is crossed."""
        if event.kind is not EventKind.MODEL_EXIT:
            return Effect.ok()
        with self._lock:
            self.turns_used += 1
            self.tokens_used += event.usage.total_tokens
            self.usd_used += self.prices.usd(event.usage)
            turns, tokens, usd = self.turns_used, self.tokens_used, self.usd_used
        if turns > self.max_turns:
            raise BudgetExceededError(f"turn budget exceeded: {turns} > {self.max_turns}")
        if self.max_tokens and tokens > self.max_tokens:
            raise BudgetExceededError(f"token budget exceeded: {tokens} > {self.max_tokens}")
        if self.max_usd and usd > self.max_usd:
            raise BudgetExceededError(f"cost budget exceeded: ${usd:.4f} > ${self.max_usd:.2f}")
        return Effect.ok()


class ProgressHook(Hook):
    """Streams one compact JSON line per completed model turn so a live run is observable."""

    def __init__(
        self,
        prices: Prices | None = None,
        sink: Callable[[str], None] | None = None,
        path: str = "",
    ) -> None:
        self.prices = prices or Prices()
        self.sink = sink
        self.path = path
        self.turns = 0
        self.usd = 0.0
        self.started = time.monotonic()
        self._lock = threading.Lock()

    def _record(self, event: StepEvent) -> dict[str, object]:
        self.turns += 1
        self.usd += self.prices.usd(event.usage)
        cache_pct = (
            round(100.0 * event.usage.cached_tokens / event.usage.input_tokens, 1)
            if event.usage.input_tokens
            else 0.0
        )
        return {
            "run_id": event.run_id,
            "depth": event.depth,
            "turn": event.turn,
            "input_tokens": event.usage.input_tokens,
            "cached_tokens": event.usage.cached_tokens,
            "cache_pct": cache_pct,
            "output_tokens": event.usage.output_tokens,
            "reasoning_tokens": event.usage.reasoning_tokens,
            "usd": round(self.usd, 6),
            "elapsed_s": round(time.monotonic() - self.started, 1),
        }

    def on_event(self, event: StepEvent) -> Effect:
        """Emit a JSON progress line on every MODEL_EXIT to the sink and/or append-only file."""
        if event.kind is not EventKind.MODEL_EXIT:
            return Effect.ok()
        with self._lock:
            line = json.dumps(self._record(event))
            if self.path:
                with open(self.path, "a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
        if self.sink is not None:
            self.sink(line)
        return Effect.ok()


class ReturnType(Hook):
    """Validates the value passed to done(value) against a Pydantic-compatible type."""

    def __init__(self, expected: type[object]) -> None:
        self.expected = expected
        self.adapter: TypeAdapter[object] = TypeAdapter(expected)
        self.validated: object = None

    def on_event(self, event: StepEvent) -> Effect:
        """Validate INVOKE_EXIT result; inject a repair prompt back into the REPL on failure."""
        if event.kind is not EventKind.INVOKE_EXIT:
            return Effect.ok()
        try:
            self.validated = self.adapter.validate_python(event.result)
        except ValidationError as exc:
            return Effect.inject(
                f"Return value failed validation for {self.expected}: {exc}. "
                "Fix the value and call done(value) again."
            )
        return Effect.ok()


class TraceHook(Hook):
    """Records every lifecycle StepEvent in memory for inspection and replay."""

    def __init__(self) -> None:
        self.events: list[StepEvent] = []
        self._lock = threading.Lock()

    def on_event(self, event: StepEvent) -> Effect:
        """Append the event and continue without modifying execution."""
        with self._lock:
            self.events.append(event)
        return Effect.ok()

    def snapshot(self) -> tuple[StepEvent, ...]:
        """Return a thread-safe immutable snapshot of recorded lifecycle events so far."""
        with self._lock:
            return tuple(self.events)

    def usage(self) -> Usage:
        """Aggregate token usage recorded across every MODEL_EXIT event so far."""
        with self._lock:
            return Usage.sum(ev.usage for ev in self.events if ev.kind is EventKind.MODEL_EXIT)

    def summary(self) -> list[dict[str, JsonValue]]:
        """Compact JSON-serializable trace of recorded lifecycle events."""
        return [
            {
                "kind": str(ev.kind),
                "depth": ev.depth,
                "turn": ev.turn,
                "tokens": ev.usage.total_tokens,
                "input_tokens": ev.usage.input_tokens,
                "output_tokens": ev.usage.output_tokens,
                "cached_tokens": ev.usage.cached_tokens,
                "reasoning_tokens": ev.usage.reasoning_tokens,
                "code": ev.code[:400],
                "error": ev.error[:200],
                "output": ev.output[:200],
            }
            for ev in self.events
        ]


class InterruptController:
    """Thread-safe multi-level interruption coordinator across root and delegated sessions."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._level = InterruptLevel.NONE
        self._resume = threading.Event()
        self._resume.set()
        self._killers: dict[int, tuple[int, Callable[[], None]]] = {}
        self._steering: list[str] = []
        self._next_token = 1

    @property
    def level(self) -> InterruptLevel:
        """Current interruption severity level."""
        with self._lock:
            return self._level

    def register_killer(self, depth: int, killer: Callable[[], None]) -> int:
        """Register an OS-level process killer for an active REPL at depth."""
        with self._lock:
            token = self._next_token
            self._next_token += 1
            self._killers[token] = (depth, killer)
            return token

    def unregister_killer(self, token: int) -> None:
        """Remove a previously registered REPL killer once its turn or run completes."""
        with self._lock:
            self._killers.pop(token, None)

    def _fire_killers(self, *, min_depth: int) -> None:
        with self._lock:
            targets = [fn for depth, fn in self._killers.values() if depth >= min_depth]
        for fn in targets:
            with contextlib.suppress(Exception):
                fn()

    def pause(self) -> None:
        """Pause execution cleanly at the next lifecycle checkpoint until resumed or escalated."""
        with self._lock:
            if self._level is InterruptLevel.NONE:
                self._level = InterruptLevel.PAUSE
                self._resume.clear()

    def resume(self) -> None:
        """Resume a paused run (or clear child-only cancellation back to normal)."""
        with self._lock:
            if self._level in (InterruptLevel.PAUSE, InterruptLevel.CANCEL_CHILDREN):
                self._level = InterruptLevel.NONE
                self._resume.set()

    def steer(self, message: str) -> None:
        """Queue a live steering instruction for injection into the root invocation."""
        cleaned = message.strip()
        if not cleaned:
            return
        with self._lock:
            self._steering.append(cleaned)

    def drain_steering(self, depth: int) -> list[str]:
        """Consume queued steering instructions when executing at root depth."""
        if depth > 0:
            return []
        with self._lock:
            notes = list(self._steering)
            self._steering.clear()
            return notes

    def pending_steering(self) -> int:
        """Return count of queued live steering instructions waiting for injection."""
        with self._lock:
            return len(self._steering)

    def cancel_children(self) -> None:
        """Cancel and kill all active delegated/swarm children (`depth > 0`) while keeping root."""
        with self._lock:
            if self._level not in (InterruptLevel.STOP_TURN, InterruptLevel.EMERGENCY_KILL):
                self._level = InterruptLevel.CANCEL_CHILDREN
                self._resume.set()
        self._fire_killers(min_depth=1)

    def stop_turn(self) -> None:
        """Gracefully stop the active invocation tree and kill running REPL workers."""
        with self._lock:
            if self._level is not InterruptLevel.EMERGENCY_KILL:
                self._level = InterruptLevel.STOP_TURN
                self._resume.set()
        self._fire_killers(min_depth=0)

    def emergency_kill(self) -> None:
        """Immediately hard-kill every active REPL process across root and delegated sessions."""
        with self._lock:
            self._level = InterruptLevel.EMERGENCY_KILL
            self._resume.set()
        self._fire_killers(min_depth=0)

    @staticmethod
    def _raise_if_stopped(lvl: InterruptLevel, depth: int) -> None:
        if lvl is InterruptLevel.EMERGENCY_KILL:
            raise RunInterruptedError("emergency kill triggered", level=str(lvl))
        if lvl is InterruptLevel.STOP_TURN:
            raise RunInterruptedError("stopped by user interrupt", level=str(lvl))
        if lvl is InterruptLevel.CANCEL_CHILDREN and depth > 0:
            raise RunInterruptedError("delegated session cancelled", level=str(lvl))

    def check(self, depth: int) -> None:
        """Enforce pause/cancel/stop/kill semantics for a lifecycle checkpoint at depth."""
        while True:
            with self._lock:
                lvl = self._level
            self._raise_if_stopped(lvl, depth)
            if lvl is InterruptLevel.PAUSE:
                self._resume.wait(0.05)
                continue
            return


class InterruptHook(Hook):
    """Composable Hook binding an InterruptController into every Runtime lifecycle checkpoint."""

    def __init__(self, controller: InterruptController) -> None:
        self.controller = controller

    def on_event(self, event: StepEvent) -> Effect:
        """Pause, abort, or inject queued live steering according to InterruptController."""
        self.controller.check(event.depth)
        if event.kind in (EventKind.MODEL_ENTER, EventKind.INVOKE_EXIT) and (
            notes := self.controller.drain_steering(event.depth)
        ):
            return Effect.inject("\n\n".join(f"[User steering]: {note}" for note in notes))
        return Effect.ok()
