"""Typed error hierarchy for phi: every refusal the caller must tell apart has its own class."""


class PhiError(Exception):
    """Base error for every domain refusal raised by phi."""


class BackendError(PhiError):
    """A model backend could not be resolved, reached, or decoded."""


class AuthError(PhiError):
    """A provider credential could not be read, validated, rotated, or authenticated."""


class ReplError(PhiError):
    """The subprocess Python REPL failed to start, timed out, or broke its wire protocol."""


class BudgetExceededError(PhiError):
    """A shared BudgetPool ran out of allowed turns or tokens."""


class RecursionLimitError(PhiError):
    """A recursive invoke exceeded the active RecursionLimit depth."""


class ReturnValidationError(PhiError):
    """The model exhausted its turns without returning a value matching the requested schema."""


class RunInterruptedError(PhiError):
    """Execution was cancelled, stopped, or emergency-killed by a user interrupt hotkey."""

    def __init__(self, message: str, level: str = "stop_turn") -> None:
        super().__init__(message)
        self.level = level
