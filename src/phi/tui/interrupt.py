"""Live TTY hotkey watcher driving multi-level pause, child cancel, stop, and emergency kill."""

import contextlib
import os
import select
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TextIO

from phi.core.models import InterruptLevel
from phi.hooks.base import InterruptController
from phi.tui.terminal import KeyReader

POLL_SECONDS = 0.05
ESCAPE_DRAIN_SECONDS = 0.03
DOUBLE_CTRL_C_WINDOW = 1.5


@dataclass(frozen=True, slots=True)
class WatcherCallbacks:
    """Optional live UI callbacks invoked by InterruptWatcher on zoom, steer, inspect, and notice."""

    on_notice: Callable[[str], None] | None = None
    on_zoom: Callable[[], str] | None = None
    on_steer: Callable[[], str | None] | None = None
    on_inspect: Callable[[], str] | None = None


class InterruptWatcher:
    """Watches a TTY non-blockingly during invoke() and dispatches escalating interrupt hotkeys."""

    def __init__(
        self,
        in_stream: TextIO,
        controller: InterruptController,
        callbacks: WatcherCallbacks | None = None,
    ) -> None:
        self._in = in_stream
        self.controller = controller
        self._callbacks = callbacks or WatcherCallbacks()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_ctrl_c = 0.0

    def _toggle_pause(self) -> str:
        lvl = self.controller.level
        if lvl in (InterruptLevel.STOP_TURN, InterruptLevel.EMERGENCY_KILL):
            return ""
        if lvl is InterruptLevel.PAUSE:
            self.controller.resume()
            return "▶ resumed"
        self.controller.pause()
        return (
            "⏸ paused (r/Esc resume · s/Ctrl+S steer · d/Ctrl+T inspect · "
            "Ctrl+X kids · Ctrl+C stop · Ctrl+\\ kill)"
        )

    def _cancel_children(self) -> str:
        self.controller.cancel_children()
        return "⚡ cancelled delegated sessions (root continues)"

    def _emergency_kill(self) -> str:
        self.controller.emergency_kill()
        return "☠ emergency kill"

    def _cycle_zoom(self) -> str:
        return self._callbacks.on_zoom() if self._callbacks.on_zoom is not None else ""

    def _trigger_steer(self) -> str:
        lvl = self.controller.level
        if self._callbacks.on_steer is None or lvl in (
            InterruptLevel.STOP_TURN,
            InterruptLevel.EMERGENCY_KILL,
        ):
            return ""
        was_paused = lvl is InterruptLevel.PAUSE
        self.controller.pause()
        cleaned = (self._callbacks.on_steer() or "").strip()
        if cleaned:
            self.controller.steer(cleaned)
            self.controller.resume()
            return f"↪ steering queued: {cleaned}"
        if not was_paused:
            self.controller.resume()
        return "↪ steer cancelled"

    def _trigger_inspect(self) -> str:
        lvl = self.controller.level
        if self._callbacks.on_inspect is None or lvl in (
            InterruptLevel.STOP_TURN,
            InterruptLevel.EMERGENCY_KILL,
        ):
            return ""
        return self._callbacks.on_inspect()

    def _paused_hotkey(self, ch: str) -> str:
        if ch in ("r", "R", "\r", "\n"):
            self.controller.resume()
            return "▶ resumed"
        if ch in ("s", "S"):
            return self._trigger_steer()
        return self._trigger_inspect() if ch in ("d", "D") else ""

    def handle_byte(self, ch: str) -> str:
        """Apply one live hotkey byte to InterruptController, steering, inspector, or zoom."""
        if self.controller.level is InterruptLevel.PAUSE and (paused := self._paused_hotkey(ch)):
            return paused
        actions = {
            "\x0f": self._cycle_zoom,
            "\x10": self._toggle_pause,
            "\x13": self._trigger_steer,
            "\x14": self._trigger_inspect,
            "\x1b": self._toggle_pause,
            "\x18": self._cancel_children,
            "\x1c": self._emergency_kill,
            "\x03": self._handle_ctrl_c,
        }
        handler = actions.get(ch)
        return handler() if handler is not None else ""

    def _handle_ctrl_c(self) -> str:
        now = time.monotonic()
        if (
            self.controller.level is InterruptLevel.STOP_TURN
            or (now - self._last_ctrl_c) <= DOUBLE_CTRL_C_WINDOW
        ):
            self.controller.emergency_kill()
            return "☠ emergency kill"
        self._last_ctrl_c = now
        self.controller.stop_turn()
        return "■ stopping turn (press Ctrl+C again to emergency kill)"

    @staticmethod
    def _is_escape_sequence(fd: int) -> bool:
        """Drain ANSI focus/mouse/arrow escape sequences so they never trigger bare-Esc pause."""
        ready, _, _ = select.select([fd], [], [], ESCAPE_DRAIN_SECONDS)
        if not ready:
            return False
        for _ in range(32):
            with contextlib.suppress(OSError):
                chunk = os.read(fd, 1)
                if not chunk:
                    break
            more, _, _ = select.select([fd], [], [], 0.005)
            if not more:
                break
        return True

    def _read_hotkey(self, fd: int) -> str | None:
        try:
            raw = os.read(fd, 1)
        except OSError:
            return None
        if not raw:
            return None
        if raw == b"\x1b" and self._is_escape_sequence(fd):
            return ""
        return raw.decode("latin1")

    def _watch_loop(self, fd: int) -> None:
        with KeyReader(self._in):
            while not self._stop.is_set():
                ready, _, _ = select.select([fd], [], [], POLL_SECONDS)
                if not ready:
                    continue
                ch = self._read_hotkey(fd)
                if ch is None:
                    return
                if not ch:
                    continue
                notice = self.handle_byte(ch)
                if notice and self._callbacks.on_notice is not None:
                    with contextlib.suppress(Exception):
                        self._callbacks.on_notice(notice)

    def start(self) -> None:
        """Begin watching TTY hotkeys in a daemon thread when in_stream is a real TTY."""
        fd = KeyReader.tty_fd(self._in)
        if fd is None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._watch_loop, args=(fd,), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop watching TTY hotkeys and restore terminal settings cleanly."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.5)
            self._thread = None
