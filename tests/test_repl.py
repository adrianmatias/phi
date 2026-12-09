"""Behaviour tests for the isolated subprocess Python REPL and in-process WorkerSession."""

import io
import json

import pytest

from phi.core.errors import ReplError
from phi.repl.protocol import (
    CallbackRequest,
    CallbackResponse,
    EvalRequest,
    FrameKind,
    WireFrame,
)
from phi.repl.subprocess import SubprocessRepl
from phi.repl.worker import WorkerSession


def test_subprocess_repl_persists_state_captures_errors_and_handles_callbacks() -> None:
    """Real child worker persists variables, captures tracebacks/stderr, and routes callbacks."""
    seen: list[CallbackRequest] = []

    def handle(cb: CallbackRequest) -> int:
        seen.append(cb)
        val = cb.inputs["n"]
        assert isinstance(val, int)
        return val * 10

    with SubprocessRepl(timeout_seconds=10.0) as repl:
        first = repl.evaluate(
            EvalRequest(code="import sys\nval = 3\nprint('hi')\nprint('err', file=sys.stderr)")
        )
        assert first.stdout == "hi\n"
        assert first.stderr == "err\n"
        assert first.error == ""
        assert "val" in first.variables

        broken = repl.evaluate(EvalRequest(code="1 / 0"))
        assert "ZeroDivisionError" in broken.error
        assert not broken.done

        incomplete = repl.evaluate(EvalRequest(code="def unfinished():"))
        assert "SyntaxError" in incomplete.error

        rec = repl.evaluate(
            EvalRequest(code="res = invoke('scale', n=val)\ndone(res + 1)"),
            on_callback=handle,
        )
        assert rec.done is True
        assert rec.value == 31
        assert len(seen) == 1 and seen[0].task == "scale"


def test_subprocess_repl_disabled_callback_and_timeout_and_unstarted() -> None:
    """SubprocessRepl reports disabled callbacks cleanly and kills hung workers on timeout."""
    unstarted = SubprocessRepl(timeout_seconds=1.0)
    with pytest.raises(ReplError, match="not started"):
        unstarted.evaluate(EvalRequest(code="x = 1"))

    with SubprocessRepl(timeout_seconds=10.0) as repl:
        res = repl.evaluate(EvalRequest(code="invoke('nope')"))
        assert "disabled" in res.error

        # Regression: writing >64 KiB to OS fd 2 inside a child process must not deadlock the REPL.
        noisy = repl.evaluate(
            EvalRequest(
                code=(
                    "import subprocess, sys\n"
                    "subprocess.run([sys.executable, '-c', \"import os; os.write(2, b'x' * 200000)\"], check=True)\n"
                    "done('no-deadlock')\n"
                )
            )
        )
        assert noisy.done is True and noisy.value == "no-deadlock"

        # Regression: child subprocess reading inherited stdin (e.g. `wc -l`) or writing raw OS fd 1
        # must get immediate EOF and never deadlock or corrupt the JSON-line wire protocol.
        stdio_isolated = repl.evaluate(
            EvalRequest(
                code=(
                    "import os, subprocess, sys\n"
                    "os.write(1, b'raw non-json noise on fd 1\\n')\n"
                    "proc = subprocess.run([sys.executable, '-c', 'import sys; print(len(sys.stdin.read()))'], capture_output=True, text=True, check=True)\n"
                    "done(proc.stdout.strip())\n"
                )
            )
        )
        assert stdio_isolated.done is True and stdio_isolated.value == "0"

    with (
        SubprocessRepl(timeout_seconds=0.3) as slow_repl,
        pytest.raises(ReplError, match="timed out"),
    ):
        slow_repl.evaluate(EvalRequest(code="import time\ntime.sleep(5)"))


def test_worker_session_in_process_protocol_roundtrip() -> None:
    """WorkerSession handles EVAL_REQ, CALLBACK_REQ/RES, failed callbacks, and SHUTDOWN in process."""
    req1 = WireFrame(
        kind=FrameKind.EVAL_REQ,
        payload=EvalRequest(code="x = invoke('child', k=2)\ndone(x + 1)").model_dump(mode="json"),
    )
    cb_ok = WireFrame(
        kind=FrameKind.CALLBACK_RES,
        payload=CallbackResponse(ok=True, value=40).model_dump(mode="json"),
    )
    req2 = WireFrame(
        kind=FrameKind.EVAL_REQ,
        payload=EvalRequest(code="invoke('fail')").model_dump(mode="json"),
    )
    cb_err = WireFrame(
        kind=FrameKind.CALLBACK_RES,
        payload=CallbackResponse(ok=False, error="boom").model_dump(mode="json"),
    )
    stop = WireFrame(kind=FrameKind.SHUTDOWN)

    in_buf = io.StringIO(
        "\n".join(frame.model_dump_json() for frame in (req1, cb_ok, req2, cb_err, stop)) + "\n"
    )
    out_buf = io.StringIO()
    WorkerSession(in_buf, out_buf).serve()

    frames = [WireFrame.model_validate_json(line) for line in out_buf.getvalue().splitlines()]
    assert [f.kind for f in frames] == [
        FrameKind.CALLBACK_REQ,
        FrameKind.EVAL_RES,
        FrameKind.CALLBACK_REQ,
        FrameKind.EVAL_RES,
    ]
    eval1 = json.loads(json.dumps(frames[1].payload))
    assert eval1["done"] is True and eval1["value"] == 41
    eval2 = json.loads(json.dumps(frames[3].payload))
    assert "boom" in eval2["error"]
