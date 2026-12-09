"""Pinned bottom live flight-panel anchored via VT100 DECSTBM scroll margins."""

import contextlib
import shutil
import signal
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import FrameType
from typing import TextIO

from phi.tui.render import LiveMetrics, TuiRenderer
from phi.tui.session import SessionRecord, WorkspaceProbe

MIN_PANEL_ROWS = 6
type _SignalHandler = Callable[[int, FrameType | None], object] | int | signal.Handlers | None


class FlightPanel:
    """Pins a live single-line telemetry and activity bar to the bottom row of a TTY."""

    def __init__(
        self,
        out_stream: TextIO,
        renderer: TuiRenderer,
        *,
        enabled: bool = True,
    ) -> None:
        self._out = out_stream
        self._renderer = renderer
        self._enabled = enabled and out_stream.isatty()
        self._lock = threading.Lock()
        self._active = False
        self._rows = 24
        self._cols = 100
        self._session: SessionRecord | None = None
        self._live = LiveMetrics()
        self._prev_winch: _SignalHandler = None

    @property
    def active(self) -> bool:
        """True while the bottom row is pinned via DECSTBM."""
        return self._active

    @staticmethod
    def _measure() -> tuple[int, int]:
        size = shutil.get_terminal_size((100, 24))
        return max(40, size.columns), max(1, size.lines)

    @classmethod
    def workspace_label(cls, root: Path | None = None) -> str:
        """Format compact `dir (branch)` or `dir` label for the pinned flight-panel."""
        return WorkspaceProbe.label(root)

    def _draw_locked(self) -> None:
        if not self._active or self._session is None:
            return
        metrics = replace(self._live, workspace=self.workspace_label())
        # Stay 1 column inside the right margin so VT100 auto-wrap never shifts the bottom row.
        bar = self._renderer.flight_panel(self._session, max(20, self._cols - 1), live=metrics)
        self._out.write(f"\x1b7\x1b[{self._rows};1H\x1b[2K{bar}\x1b8")
        self._out.flush()

    def _on_winch(self, _signum: int, _frame: FrameType | None) -> None:
        with self._lock:
            if not self._active:
                return
            cols, rows = self._measure()
            self._cols, self._rows = cols, rows
            if rows < MIN_PANEL_ROWS:
                self._active = False
                return
            self._out.write(f"\x1b[1;{rows - 1}r")
            self._draw_locked()

    def open(self, session: SessionRecord) -> None:
        """Reserve the bottom row with DECSTBM and draw the initial flight-panel."""
        with self._lock:
            self._session = session
            if not self._enabled:
                return
            cols, rows = self._measure()
            if rows < MIN_PANEL_ROWS:
                return
            self._cols, self._rows = cols, rows
            self._active = True
            self._out.write(f"\n\x1b[1;{rows - 1}r\x1b[{rows - 1};1H")
            self._draw_locked()
        if threading.current_thread() is threading.main_thread() and hasattr(signal, "SIGWINCH"):
            with contextlib.suppress(ValueError, OSError):
                self._prev_winch = signal.signal(signal.SIGWINCH, self._on_winch)

    def close(self) -> None:
        """Restore full-screen scrolling margins and clear the pinned flight-panel row."""
        if (
            self._prev_winch is not None
            and threading.current_thread() is threading.main_thread()
            and hasattr(signal, "SIGWINCH")
        ):
            with contextlib.suppress(ValueError, OSError):
                signal.signal(signal.SIGWINCH, self._prev_winch)
            self._prev_winch = None
        with self._lock:
            if not self._active:
                return
            self._active = False
            self._out.write(f"\x1b[r\x1b[{self._rows};1H\x1b[2K")
            self._out.flush()

    def set_session(self, session: SessionRecord) -> None:
        """Update the displayed SessionRecord and clear any in-flight turn delta."""
        with self._lock:
            self._session = session
            self._live = LiveMetrics()
            self._draw_locked()

    def set_live(self, metrics: LiveMetrics) -> None:
        """Update live spinner text and mid-turn token/context telemetry on the pinned row."""
        with self._lock:
            self._live = metrics
            self._draw_locked()

    def refresh(self) -> None:
        """Redraw the pinned bottom row after an ED-0 (`\\x1b[J`) screen clear."""
        with self._lock:
            self._draw_locked()
