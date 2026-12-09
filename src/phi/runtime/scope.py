"""Contextvars-backed dynamic scoping propagated across recursive invoke calls."""

from contextvars import ContextVar, Token
from dataclasses import dataclass
from types import TracebackType

from pydantic import JsonValue

from phi.backends.base import Backend
from phi.backends.registry import BackendRegistry
from phi.hooks.base import Hook


@dataclass(frozen=True, slots=True)
class ScopeFrame:
    """Immutable snapshot of active backend, registry, hooks, bindings, prefix, and depth."""

    backend: Backend | None = None
    model: str = ""
    registry: BackendRegistry | None = None
    hooks: tuple[Hook, ...] = ()
    bindings: tuple[tuple[str, JsonValue], ...] = ()
    system_prefix: str = ""
    depth: int = 0

    def binding_map(self) -> dict[str, JsonValue]:
        """Materialise scoped bindings as a fresh dictionary for one invocation."""
        return dict(self.bindings)


ACTIVE_SCOPE: ContextVar[ScopeFrame | None] = ContextVar("phi_active_scope", default=None)


class Scope:
    """Context manager merging dynamic bindings, hooks, and backend into ACTIVE_SCOPE."""

    def __init__(self, frame: ScopeFrame) -> None:
        self._frame = frame
        self._token: Token[ScopeFrame | None] | None = None

    @staticmethod
    def current() -> ScopeFrame:
        """Return the currently active ScopeFrame."""
        return ACTIVE_SCOPE.get() or ScopeFrame()

    @classmethod
    def merged(cls, overlay: ScopeFrame, *, depth: int | None = None) -> Scope:
        """Build a child Scope inheriting unset fields from the currently active frame."""
        parent = cls.current()
        merged_bindings = {**parent.binding_map(), **overlay.binding_map()}
        frame = ScopeFrame(
            backend=overlay.backend if overlay.backend is not None else parent.backend,
            model=overlay.model or ("" if overlay.backend is not None else parent.model),
            registry=overlay.registry if overlay.registry is not None else parent.registry,
            hooks=(*parent.hooks, *overlay.hooks),
            bindings=tuple(merged_bindings.items()),
            system_prefix=overlay.system_prefix or parent.system_prefix,
            depth=parent.depth if depth is None else depth,
        )
        return cls(frame)

    def __enter__(self) -> ScopeFrame:
        self._token = ACTIVE_SCOPE.set(self._frame)
        return self._frame

    def __exit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _tb: TracebackType | None,
    ) -> None:
        if self._token is not None:
            ACTIVE_SCOPE.reset(self._token)
            self._token = None
