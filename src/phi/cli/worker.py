"""Subprocess REPL worker entry point invoked by SubprocessRepl as `python -m phi.cli.worker`."""

import sys

from phi.repl.worker import WorkerSession


def main() -> int:
    """Serve JSON-line REPL frames on stdin/stdout until shutdown or EOF."""
    WorkerSession(sys.stdin, sys.stdout).serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
