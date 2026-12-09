"""Host-side subprocess manager for isolated Python REPL sessions with recursive callbacks."""

import contextlib
import os
import selectors
import subprocess
import sys
import time
from collections.abc import Callable
from types import TracebackType

from pydantic import JsonValue

from phi.core.errors import (
    BudgetExceededError,
    RecursionLimitError,
    ReplError,
    RunInterruptedError,
)
from phi.core.models import InterruptLevel
from phi.repl.protocol import (
    CallbackRequest,
    CallbackResponse,
    EvalRequest,
    EvalResponse,
    FrameKind,
    WireFrame,
)

type CallbackHandler = Callable[[CallbackRequest], JsonValue]


class _PipeReader:
    """Deadline-aware non-buffering line reader over an OS pipe file descriptor."""

    def __init__(self, fd: int) -> None:
        self._fd = fd
        self._buf = bytearray()
        self._selector = selectors.DefaultSelector()
        self._selector.register(fd, selectors.EVENT_READ)

    def readline(self, deadline: float) -> str:
        """Read one UTF-8 line before deadline or raise ReplError on timeout/EOF."""
        while True:
            newline = self._buf.find(b"\n")
            if newline != -1:
                raw = bytes(self._buf[: newline + 1])
                del self._buf[: newline + 1]
                return raw.decode("utf-8")
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not self._selector.select(timeout=remaining):
                raise ReplError("REPL turn timed out")
            chunk = os.read(self._fd, 4096)
            if not chunk:
                raise ReplError("REPL worker exited unexpectedly")
            self._buf.extend(chunk)

    def close(self) -> None:
        """Unregister descriptor and close the selector."""
        self._selector.close()


class SubprocessRepl:
    """Context manager running one isolated `phi.cli.worker` child process per invocation."""

    def __init__(self, timeout_seconds: float = 300.0) -> None:
        self._timeout = timeout_seconds
        self._proc: subprocess.Popen[bytes] | None = None
        self._reader: _PipeReader | None = None

    def _start(self) -> None:
        # Worker redirects Python sys.stderr in-process; DEVNULL on OS fd 2 avoids 64 KiB pipe deadlocks
        # when user/LLM code spawns noisy subprocesses without capturing stderr.
        self._proc = subprocess.Popen(
            [sys.executable, "-m", "phi.cli.worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
        if self._proc.stdout is None or self._proc.stdin is None:
            raise ReplError("failed to open REPL worker pipes")
        self._reader = _PipeReader(self._proc.stdout.fileno())

    def __enter__(self) -> SubprocessRepl:
        self._start()
        return self

    def restart(self) -> None:
        """Terminate any hung/crashed worker and spawn a clean replacement REPL process."""
        self.close()
        self._start()

    def __exit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _tb: TracebackType | None,
    ) -> None:
        self.close()

    def force_kill(self) -> None:
        """Immediately SIGKILL the worker process (safe to call from an interrupt thread)."""
        proc = self._proc
        if proc is not None and proc.poll() is None:
            with contextlib.suppress(OSError):
                proc.kill()

    def close(self) -> None:
        """Gracefully shut down the worker process, killing it if it does not exit promptly."""
        if self._reader is not None:
            self._reader.close()
            self._reader = None
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        if proc.poll() is None:
            self._send_quietly(proc, WireFrame(kind=FrameKind.SHUTDOWN))
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    @staticmethod
    def _send_quietly(proc: subprocess.Popen[bytes], frame: WireFrame) -> None:
        if proc.stdin is None:
            return
        try:
            proc.stdin.write((frame.model_dump_json() + "\n").encode("utf-8"))
            proc.stdin.flush()
            proc.stdin.close()
        except OSError:
            pass

    def _send(self, frame: WireFrame) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise ReplError("REPL worker is not running")
        try:
            self._proc.stdin.write((frame.model_dump_json() + "\n").encode("utf-8"))
            self._proc.stdin.flush()
        except OSError as exc:
            raise ReplError(f"failed writing to REPL worker: {exc}") from exc

    def _dispatch_callback(
        self,
        payload: JsonValue,
        on_callback: CallbackHandler | None,
    ) -> None:
        if on_callback is None:
            res = CallbackResponse(ok=False, error="recursive invoke is disabled in this REPL")
        else:
            req = CallbackRequest.model_validate(payload)
            try:
                res = CallbackResponse(ok=True, value=on_callback(req))
            except BudgetExceededError, RecursionLimitError:
                raise
            except RunInterruptedError as exc:
                if exc.level != str(InterruptLevel.CANCEL_CHILDREN):
                    raise
                res = CallbackResponse(ok=False, error=str(exc))
            except Exception as exc:
                res = CallbackResponse(ok=False, error=str(exc))
        self._send(WireFrame(kind=FrameKind.CALLBACK_RES, payload=res.model_dump(mode="json")))

    def evaluate(
        self,
        request: EvalRequest,
        on_callback: CallbackHandler | None = None,
    ) -> EvalResponse:
        """Send one EvalRequest, serve any nested recursive callbacks, and return EvalResponse."""
        if self._reader is None:
            raise ReplError("REPL worker is not started")
        self._send(WireFrame(kind=FrameKind.EVAL_REQ, payload=request.model_dump(mode="json")))
        deadline = time.monotonic() + self._timeout
        while True:
            try:
                line = self._reader.readline(deadline)
            except ReplError:
                self.close()
                raise
            frame = WireFrame.model_validate_json(line)
            if frame.kind is FrameKind.EVAL_RES:
                return EvalResponse.model_validate(frame.payload)
            if frame.kind is FrameKind.CALLBACK_REQ:
                self._dispatch_callback(frame.payload, on_callback)
                deadline = time.monotonic() + self._timeout
                continue
            raise ReplError(f"unexpected REPL frame kind: {frame.kind}")
