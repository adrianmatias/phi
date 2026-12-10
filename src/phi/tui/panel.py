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

PANEL_HEIGHT = 2
MIN_PANEL_ROWS = 8
SYNC_BEGIN = "\x1b[?2026h"
SYNC_END = "\x1b[?2026l"
type _SignalHandler = Callable[[int, FrameType | None], object] | int | signal.Handlers | None


class FlightPanel:
    """Pins a live two-row telemetry and action bar to the bottom of a TTY."""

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
        self._resize_pending = False
        self._rows = 24
        self._cols = 100
        self._session: SessionRecord | None = None
        self._live = LiveMetrics()
        self._prev_winch: _SignalHandler = None

    @property
    def active(self) -> bool:
        """True while the bottom rows are pinned via DECSTBM."""
        return self._active

    @staticmethod
    def _measure() -> tuple[int, int]:
        size = shutil.get_terminal_size((100, 24))
        return max(40, size.columns), max(1, size.lines)

    @staticmethod
    def _clear_rows_seq(start: int, end: int) -> str:
        return "".join(f"\x1b[{row};1H\x1b[2K" for row in range(max(1, start), end + 1))

    @classmethod
    def workspace_label(cls, root: Path | None = None) -> str:
        """Format compact `dir (branch)` or `dir` label for the pinned flight-panel."""
        return WorkspaceProbe.label(root)

    def _sync_geometry_locked(self, *, force: bool = False) -> bool:
        if not self._active or (not force and not self._resize_pending):
            return False
        self._resize_pending = False
        cols, rows = self._measure()
        if (cols, rows) == (self._cols, self._rows):
            return False
        old_rows = self._rows
        old_top = old_rows - PANEL_HEIGHT + 1
        wipe = self._clear_rows_seq(old_top, min(rows, old_rows))
        if rows < MIN_PANEL_ROWS:
            self._active = False
            self._out.write(f"{SYNC_BEGIN}\x1b7{wipe}\x1b[r\x1b8{SYNC_END}")
            self._out.flush()
            return True
        self._cols, self._rows = cols, rows
        scroll_end = rows - PANEL_HEIGHT
        # DECSTBM homes cursor to (1,1): restore saved position when growing, clamp when shrinking.
        restore = "\x1b8" if rows >= old_rows else f"\x1b[{scroll_end};1H"
        self._out.write(f"{SYNC_BEGIN}\x1b7{wipe}\x1b[1;{scroll_end}r{restore}{SYNC_END}")
        self._out.flush()
        return True

    def _draw_locked(self) -> None:
        self._sync_geometry_locked(force=True)
        if not self._active or self._session is None:
            return
        metrics = replace(self._live, workspace=self.workspace_label())
        width = max(20, self._cols - 1)
        # Stay 1 column inside the right margin so VT100 auto-wrap never shifts the pinned rows.
        bar = self._renderer.flight_panel(self._session, width, live=metrics)
        actions = self._renderer.action_bar(width, live=metrics)
        top_row = self._rows - PANEL_HEIGHT + 1
        self._out.write(
            f"{SYNC_BEGIN}\x1b7\x1b[{top_row};1H\x1b[2K{bar}"
            f"\x1b[{self._rows};1H\x1b[2K{actions}\x1b8{SYNC_END}"
        )
        self._out.flush()

    def _on_winch(self, _signum: int, _frame: FrameType | None) -> None:
        # Async-signal-safe: defer resize cleanup to the next locked draw or write.
        self._resize_pending = True

    def write(self, text: str) -> None:
        """Write scrolling output serialized with FlightPanel redraws and resize handling."""
        with self._lock:
            resized = self._sync_geometry_locked()
            self._out.write(text)
            self._out.flush()
            if resized:
                self._draw_locked()

    def open(self, session: SessionRecord) -> None:
        """Reserve the bottom two rows with DECSTBM and draw the initial flight-panel."""
        with self._lock:
            self._session = session
            if not self._enabled:
                return
            cols, rows = self._measure()
            if rows < MIN_PANEL_ROWS:
                return
            self._cols, self._rows = cols, rows
            self._active = True
            scroll_end = rows - PANEL_HEIGHT
            self._out.write(f"\n\n\x1b[1;{scroll_end}r\x1b[{scroll_end};1H")
            self._draw_locked()
        if threading.current_thread() is threading.main_thread() and hasattr(signal, "SIGWINCH"):
            with contextlib.suppress(ValueError, OSError):
                self._prev_winch = signal.signal(signal.SIGWINCH, self._on_winch)

    def close(self) -> None:
        """Restore full-screen scrolling margins and clear the pinned flight-panel rows."""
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
            top_row = self._rows - PANEL_HEIGHT + 1
            self._out.write(f"\x1b[r\x1b[{top_row};1H\x1b[2K\x1b[{self._rows};1H\x1b[2K")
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
