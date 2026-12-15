"""Abstract Backend contract, model metadata value, and availability status wire model."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict, Field

from phi.backends.auth import AuthStatus
from phi.core.models import Completion, Effort, Message, Prices


class BackendStatus(BaseModel):
    """Availability snapshot for one registered backend provider on this machine."""

    model_config = ConfigDict(frozen=True)

    provider: str = Field(description="Registry key such as deepseek, gemini-api, or agy-cli.")
    kind: str = Field(description="Transport family: http or cli.")
    available: bool = Field(description="True when the binary or required env var is present.")
    detail: str = Field(description="Human-readable path, env var name, or endpoint URL.")


@dataclass(frozen=True, slots=True)
class ModelInfo:
    """Known or discovered model preset, context window, openness, and effort capabilities."""

    spec: str
    context_window: int
    note: str = ""
    open_weights: bool = False
    supported_efforts: tuple[Effort, ...] = ()
    default_effort: Effort | None = None
    prices: Prices = field(default_factory=Prices)


class Backend(ABC):
    """Uniform completion interface shared by direct HTTP APIs and official CLI plan bridges."""

    provider: str
    default_model: str
    supports_python_tool: bool = False

    @abstractmethod
    def complete(
        self,
        messages: tuple[Message, ...],
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> Completion:
        """Send messages to the provider and return one decoded Completion."""

    @abstractmethod
    def status(self) -> BackendStatus:
        """Inspect whether this backend is configured and reachable locally."""

    @abstractmethod
    def auth_status(self) -> AuthStatus:
        """Inspect secret-free authentication source and rotation metadata."""

    def discover_models(self, timeout: float = 4.0) -> tuple[ModelInfo, ...]:
        """Discover live models and per-model effort capabilities; empty by default."""
        _ = timeout
        return ()

    def cancel(self, thread_id: int | None = None) -> None:
        """Abort in-flight backend work for thread_id (or all threads when None); no-op by default."""
        _ = thread_id
        return None
