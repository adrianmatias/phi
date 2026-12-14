"""Abstract Backend contract and availability status wire model."""

from abc import ABC, abstractmethod

from pydantic import BaseModel, ConfigDict, Field

from phi.backends.auth import AuthStatus
from phi.core.models import Completion, Effort, Message


class BackendStatus(BaseModel):
    """Availability snapshot for one registered backend provider on this machine."""

    model_config = ConfigDict(frozen=True)

    provider: str = Field(description="Registry key such as deepseek, gemini-api, or agy-cli.")
    kind: str = Field(description="Transport family: http or cli.")
    available: bool = Field(description="True when the binary or required env var is present.")
    detail: str = Field(description="Human-readable path, env var name, or endpoint URL.")


class Backend(ABC):
    """Uniform completion interface shared by direct HTTP APIs and official CLI plan bridges."""

    provider: str
    default_model: str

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

    def cancel(self, thread_id: int | None = None) -> None:
        """Abort in-flight backend work for thread_id (or all threads when None); no-op by default."""
        _ = thread_id
        return None
