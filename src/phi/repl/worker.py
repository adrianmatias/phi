"""Child-process Python REPL worker built on stdlib code.InteractiveInterpreter."""

import code
import contextlib
import io
import warnings
from typing import TextIO

from pydantic import JsonValue, TypeAdapter

from phi.repl.protocol import (
    CallbackKind,
    CallbackRequest,
    CallbackResponse,
    EvalRequest,
    EvalResponse,
    FrameKind,
    WireFrame,
)

JSON_VALUE: TypeAdapter[JsonValue] = TypeAdapter(JsonValue)
RESERVED = frozenset({"__builtins__", "done", "invoke", "delegate", "swarm", "transcript"})


class _DoneSignal(SystemExit):
    """Internal control signal raised by done(value) to exit InteractiveInterpreter cleanly."""


class _BufferedInterpreter(code.InteractiveInterpreter):
    """InteractiveInterpreter that captures syntax and runtime tracebacks into a buffer."""

    def __init__(self, namespace: dict[str, object], error_stream: io.StringIO) -> None:
        super().__init__(locals=namespace)
        self._error_stream = error_stream

    def write(self, data: str) -> None:
        """Route interpreter diagnostics into the captured error buffer instead of stderr."""
        self._error_stream.write(data)


class WorkerSession:
    """Stateful REPL worker serving EvalRequest frames and emitting recursive CallbackRequests."""

    def __init__(self, in_stream: TextIO, out_stream: TextIO) -> None:
        self._in = in_stream
        self._out = out_stream
        self._done = False
        self._done_value: JsonValue = None
        self._transcript: list[dict[str, JsonValue]] = []
        self._namespace: dict[str, object] = {
            "done": self._finish,
            "invoke": self._invoke_callback,
            "delegate": self._delegate_callback,
            "swarm": self._swarm_callback,
        }

    def _finish(self, value: object = None) -> None:
        validated = JSON_VALUE.validate_python(value)
        self._done = True
        self._done_value = validated
        raise _DoneSignal(0)

    def _send_callback(self, req: CallbackRequest) -> JsonValue:
        self._write_frame(FrameKind.CALLBACK_REQ, req.model_dump(mode="json"))
        line = self._in.readline()
        if not line:
            raise RuntimeError("host closed pipe while awaiting recursive invoke response")
        frame = WireFrame.model_validate_json(line)
        response = CallbackResponse.model_validate(frame.payload)
        if not response.ok:
            raise RuntimeError(response.error or "recursive invoke failed")
        return response.value

    def _callback(
        self,
        kind: CallbackKind,
        task: str,
        *,
        model: str = "",
        effort: str = "",
        **inputs: object,
    ) -> JsonValue:
        clean_inputs: dict[str, JsonValue] = {
            key: JSON_VALUE.validate_python(val) for key, val in inputs.items()
        }
        return self._send_callback(
            CallbackRequest(kind=kind, task=task, inputs=clean_inputs, model=model, effort=effort)
        )

    def _invoke_callback(
        self,
        task: str,
        *,
        model: str = "",
        effort: str = "",
        **inputs: object,
    ) -> JsonValue:
        return self._callback(CallbackKind.INVOKE, task, model=model, effort=effort, **inputs)

    def _delegate_callback(
        self,
        task: str,
        *,
        model: str = "",
        effort: str = "",
        **inputs: object,
    ) -> JsonValue:
        return self._callback(CallbackKind.DELEGATE, task, model=model, effort=effort, **inputs)

    def _swarm_callback(
        self,
        tasks: list[str] | tuple[str, ...],
        *,
        model: str = "",
        effort: str = "",
        max_workers: int = 4,
        **inputs: object,
    ) -> JsonValue:
        clean_inputs: dict[str, JsonValue] = {
            key: JSON_VALUE.validate_python(val) for key, val in inputs.items()
        }
        req = CallbackRequest(
            kind=CallbackKind.SWARM,
            tasks=[str(item) for item in tasks],
            max_workers=max(1, max_workers),
            inputs=clean_inputs,
            model=model,
            effort=effort,
        )
        return self._send_callback(req)

    def _write_frame(self, kind: FrameKind, payload: JsonValue) -> None:
        frame = WireFrame(kind=kind, payload=payload)
        self._out.write(frame.model_dump_json() + "\n")
        self._out.flush()

    def evaluate(self, request: EvalRequest) -> EvalResponse:
        """Execute one Python code block inside the persistent namespace and capture all output."""
        self._done = False
        self._done_value = None
        if request.inputs:
            self._namespace.update(request.inputs)
        if request.transcript is not None:
            self._transcript = list(request.transcript)
        self._namespace["transcript"] = list(self._transcript)
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        error_buf = io.StringIO()
        interpreter = _BufferedInterpreter(self._namespace, error_buf)
        with (
            contextlib.redirect_stdout(stdout_buf),
            contextlib.redirect_stderr(stderr_buf),
            warnings.catch_warnings(),
        ):
            warnings.filterwarnings("ignore", category=SyntaxWarning)
            try:
                incomplete = interpreter.runsource(request.code, filename="<phi>", symbol="exec")
                if incomplete:
                    error_buf.write("SyntaxError: incomplete Python block\n")
            except _DoneSignal:
                pass
        stdout = stdout_buf.getvalue()
        stderr = stderr_buf.getvalue()
        error = error_buf.getvalue()
        self._transcript.append(
            {
                "index": len(self._transcript) + 1,
                "code": request.code,
                "stdout": stdout,
                "stderr": stderr,
                "error": error,
                "done": self._done,
            }
        )
        variables = sorted(
            name for name in self._namespace if not name.startswith("_") and name not in RESERVED
        )
        return EvalResponse(
            stdout=stdout,
            stderr=stderr,
            error=error,
            done=self._done,
            value=self._done_value,
            variables=variables,
        )

    def serve(self) -> None:
        """Serve JSON-line frames from in_stream until SHUTDOWN or EOF."""
        for line in self._in:
            stripped = line.strip()
            if not stripped:
                continue
            frame = WireFrame.model_validate_json(stripped)
            if frame.kind is FrameKind.SHUTDOWN:
                return
            if frame.kind is FrameKind.EVAL_REQ:
                req = EvalRequest.model_validate(frame.payload)
                res = self.evaluate(req)
                self._write_frame(FrameKind.EVAL_RES, res.model_dump(mode="json"))
