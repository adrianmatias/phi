"""Subprocess REPL worker entry point invoked by SubprocessRepl as `python -m phi.cli.worker`."""

import io
import os
import sys
from typing import TextIO

from phi.repl.worker import WorkerSession


def _detach_protocol_streams() -> tuple[TextIO, TextIO, bool]:
    try:
        in_fd = sys.stdin.fileno()
        out_fd = sys.stdout.fileno()
    except (AttributeError, OSError, io.UnsupportedOperation):
        return sys.stdin, sys.stdout, False
    proto_in_fd = os.dup(in_fd)
    proto_out_fd = os.dup(out_fd)
    devnull_fd = os.open(os.devnull, os.O_RDWR)
    try:
        os.dup2(devnull_fd, in_fd)
        os.dup2(devnull_fd, out_fd)
    finally:
        os.close(devnull_fd)
    return (
        os.fdopen(proto_in_fd, "r", encoding="utf-8"),
        os.fdopen(proto_out_fd, "w", encoding="utf-8"),
        True,
    )


def main() -> int:
    """Serve JSON-line REPL frames on isolated O_CLOEXEC protocol streams until shutdown or EOF."""
    proto_in, proto_out, detached = _detach_protocol_streams()
    try:
        WorkerSession(proto_in, proto_out).serve()
    finally:
        if detached:
            proto_in.close()
            proto_out.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
