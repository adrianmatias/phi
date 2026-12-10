"""Pure-stdlib raw-TTY key decoder, history store, live line editor, and arrow-key picker."""

import contextlib
import io
import os
import select
import termios
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import TracebackType
from typing import TextIO

from phi.tui.render import TuiRenderer

MAX_HISTORY = 500
MAX_SUGGESTIONS = 8
ESCAPE_TIMEOUT_S = 0.03
PROMPT_WIDTH = 2


class KeyKind(StrEnum):
    """Decoded terminal keystroke event kind."""

    CHAR = "char"
    ENTER = "enter"
    TAB = "tab"
    BACKSPACE = "backspace"
    DELETE = "delete"
    UP = "up"
    DOWN = "down"
    LEFT = "left"
    RIGHT = "right"
    CTRL_LEFT = "ctrl_left"
    CTRL_RIGHT = "ctrl_right"
    CTRL_DELETE = "ctrl_delete"
    HOME = "home"
    END = "end"
    ESC = "esc"
    CTRL_C = "ctrl_c"
    CTRL_D = "ctrl_d"
    CTRL_K = "ctrl_k"
    CTRL_U = "ctrl_u"
    CTRL_W = "ctrl_w"
    EOF = "eof"


SINGLE_KEYS: dict[str, KeyKind] = {
    "\r": KeyKind.ENTER,
    "\n": KeyKind.ENTER,
    "\t": KeyKind.TAB,
    "\x7f": KeyKind.BACKSPACE,
    "\x08": KeyKind.BACKSPACE,
    "\x01": KeyKind.HOME,
    "\x03": KeyKind.CTRL_C,
    "\x04": KeyKind.CTRL_D,
    "\x05": KeyKind.END,
    "\x0b": KeyKind.CTRL_K,
    "\x15": KeyKind.CTRL_U,
    "\x17": KeyKind.CTRL_W,
}

ESCAPE_FINAL_KEYS: dict[str, KeyKind] = {
    "A": KeyKind.UP,
    "B": KeyKind.DOWN,
    "C": KeyKind.RIGHT,
    "D": KeyKind.LEFT,
    "H": KeyKind.HOME,
    "F": KeyKind.END,
}

ALT_KEYS: dict[str, KeyKind] = {
    "b": KeyKind.CTRL_LEFT,
    "B": KeyKind.CTRL_LEFT,
    "f": KeyKind.CTRL_RIGHT,
    "F": KeyKind.CTRL_RIGHT,
    "d": KeyKind.CTRL_DELETE,
    "D": KeyKind.CTRL_DELETE,
    "\x7f": KeyKind.CTRL_W,
    "\x08": KeyKind.CTRL_W,
}

CSI_SEQUENCES: dict[str, KeyKind] = {
    "3~": KeyKind.DELETE,
    "3;5~": KeyKind.CTRL_DELETE,
    "3;3~": KeyKind.CTRL_DELETE,
    "1;5C": KeyKind.CTRL_RIGHT,
    "1;5D": KeyKind.CTRL_LEFT,
    "5C": KeyKind.CTRL_RIGHT,
    "5D": KeyKind.CTRL_LEFT,
    "1;3C": KeyKind.CTRL_RIGHT,
    "1;3D": KeyKind.CTRL_LEFT,
}


@dataclass(frozen=True, slots=True)
class KeyEvent:
    """Single decoded keystroke from the interactive terminal."""

    kind: KeyKind
    text: str = ""


@dataclass(frozen=True, slots=True)
class CompletionItem:
    """One prefix-matching command, argument, or `@file` candidate for autocomplete display."""

    insert: str
    label: str
    description: str
    cursor_pos: int = -1


class HistoryStore:
    """Persistent line history for arrow-up/down navigation under XDG_STATE_HOME."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or self.default_path()

    @staticmethod
    def default_path() -> Path:
        """Resolve PHI_HISTORY_FILE, else `${XDG_STATE_HOME:-~/.local/state}/phi/history`."""
        if override := os.environ.get("PHI_HISTORY_FILE", "").strip():
            return Path(override).expanduser()
        xdg = os.environ.get("XDG_STATE_HOME", "").strip()
        base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "state"
        return base / "phi" / "history"

    def load(self) -> list[str]:
        """Load recent non-empty history entries up to MAX_HISTORY."""
        if not self.path.is_file():
            return []
        try:
            lines = [
                line
                for line in self.path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        except OSError:
            return []
        return lines[-MAX_HISTORY:]

    def save(self, entries: list[str]) -> None:
        """Persist the latest MAX_HISTORY entries to disk."""
        trimmed = [line for line in entries if line.strip()][-MAX_HISTORY:]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text("\n".join(trimmed) + ("\n" if trimmed else ""), encoding="utf-8")
        except OSError:
            return


class KeyReader:
    """Context manager putting a TTY into cbreak/no-echo mode and decoding ANSI key events."""

    def __init__(self, in_stream: TextIO) -> None:
        self.in_stream = in_stream
        self._fd: int | None = None
        self._saved: list[int | list[bytes | int]] | None = None

    def __enter__(self) -> KeyReader:
        self._fd = self.tty_fd(self.in_stream)
        if self._fd is not None:
            try:
                old = termios.tcgetattr(self._fd)
                self._saved = list(old)
                mode = list(old)
                mode[0] = int(mode[0]) & ~termios.IXON
                mode[3] = int(mode[3]) & ~(termios.ECHO | termios.ICANON | termios.ISIG)
                cc = list(mode[6])
                cc[termios.VMIN] = 1
                cc[termios.VTIME] = 0
                mode[6] = cc
                termios.tcsetattr(self._fd, termios.TCSADRAIN, mode)
            except (OSError, termios.error):
                self._fd = None
                self._saved = None
        return self

    def __exit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _tb: TracebackType | None,
    ) -> None:
        if self._fd is not None and self._saved is not None:
            with contextlib.suppress(OSError, termios.error):
                termios.tcsetattr(self._fd, termios.TCSADRAIN, self._saved)
        self._fd = None
        self._saved = None

    @staticmethod
    def tty_fd(stream: TextIO) -> int | None:
        """Return the underlying OS file descriptor when stream is an interactive TTY."""
        try:
            fd = stream.fileno()
        except (AttributeError, OSError, io.UnsupportedOperation):
            return None
        return fd if os.isatty(fd) else None

    @staticmethod
    def _utf8_extra(lead: int) -> int:
        if lead >= 0xF0:
            return 3
        if lead >= 0xE0:
            return 2
        return 1 if lead >= 0xC0 else 0

    def _read_utf8_fd(self, fd: int) -> str:
        first = os.read(fd, 1)
        if not first:
            return ""
        extra = self._utf8_extra(first[0])
        data = first + (os.read(fd, extra) if extra else b"")
        return data.decode("utf-8", errors="replace")

    def _read_char(self, timeout: float | None = None) -> str:
        if self._fd is not None:
            if timeout is not None:
                ready, _, _ = select.select([self._fd], [], [], timeout)
                if not ready:
                    return ""
            return self._read_utf8_fd(self._fd)
        return self.in_stream.read(1)

    def _decode_csi(self) -> KeyEvent:
        seq = ""
        for _ in range(8):
            ch = self._read_char(timeout=ESCAPE_TIMEOUT_S)
            if not ch:
                break
            seq += ch
            if ch.isalpha() or ch == "~":
                break
        kind = ESCAPE_FINAL_KEYS.get(seq) or CSI_SEQUENCES.get(seq) or KeyKind.ESC
        return KeyEvent(kind)

    def _decode_escape(self) -> KeyEvent:
        second = self._read_char(timeout=ESCAPE_TIMEOUT_S)
        if not second:
            return KeyEvent(KeyKind.ESC)
        if second == "[":
            return self._decode_csi()
        if second == "O":
            third = self._read_char(timeout=ESCAPE_TIMEOUT_S)
            return KeyEvent(ESCAPE_FINAL_KEYS.get(third, KeyKind.ESC))
        if mapped := ALT_KEYS.get(second):
            return KeyEvent(mapped)
        return KeyEvent(KeyKind.ESC)

    def read_key(self) -> KeyEvent:
        """Read and decode the next key event from the underlying stream."""
        ch = self._read_char()
        if ch == "":
            return KeyEvent(KeyKind.EOF)
        if mapped := SINGLE_KEYS.get(ch):
            return KeyEvent(mapped)
        if ch == "\x1b":
            return self._decode_escape()
        if ch >= " ":
            return KeyEvent(KeyKind.CHAR, ch)
        return KeyEvent(KeyKind.CHAR, "")


class _EditBuffer:
    def __init__(self, history: list[str]) -> None:
        self.text = ""
        self.cursor = 0
        self.history = history
        self.hist_idx = len(history)
        self.draft = ""
        self.tab_idx = -1
        self.tab_matches: tuple[CompletionItem, ...] = ()

    def _reset_tab(self) -> None:
        self.tab_idx = -1
        self.tab_matches = ()

    def insert(self, chunk: str) -> None:
        if not chunk:
            return
        self.text = self.text[: self.cursor] + chunk + self.text[self.cursor :]
        self.cursor += len(chunk)
        self._reset_tab()

    def backspace(self) -> None:
        if self.cursor <= 0:
            return
        self.text = self.text[: self.cursor - 1] + self.text[self.cursor :]
        self.cursor -= 1
        self._reset_tab()

    def delete(self) -> None:
        if self.cursor >= len(self.text):
            return
        self.text = self.text[: self.cursor] + self.text[self.cursor + 1 :]
        self._reset_tab()

    def clear_line(self) -> None:
        self.text = ""
        self.cursor = 0
        self._reset_tab()

    @staticmethod
    def _is_word_char(ch: str) -> bool:
        return ch.isalnum() or ch == "_"

    def _word_left_pos(self) -> int:
        pos = self.cursor
        while pos > 0 and not self._is_word_char(self.text[pos - 1]):
            pos -= 1
        while pos > 0 and self._is_word_char(self.text[pos - 1]):
            pos -= 1
        return pos

    def _word_right_pos(self) -> int:
        pos = self.cursor
        size = len(self.text)
        while pos < size and not self._is_word_char(self.text[pos]):
            pos += 1
        while pos < size and self._is_word_char(self.text[pos]):
            pos += 1
        return pos

    def delete_word(self) -> None:
        cut = self._word_left_pos()
        self.text = self.text[:cut] + self.text[self.cursor :]
        self.cursor = cut
        self._reset_tab()

    def delete_word_right(self) -> None:
        cut = self._word_right_pos()
        self.text = self.text[: self.cursor] + self.text[cut:]
        self._reset_tab()

    def kill_to_end(self) -> None:
        self.text = self.text[: self.cursor]
        self._reset_tab()

    def move_left(self) -> None:
        self.cursor = max(0, self.cursor - 1)

    def move_right(self) -> None:
        self.cursor = min(len(self.text), self.cursor + 1)

    def move_word_left(self) -> None:
        self.cursor = self._word_left_pos()

    def move_word_right(self) -> None:
        self.cursor = self._word_right_pos()

    def move_home(self) -> None:
        self.cursor = 0

    def move_end(self) -> None:
        self.cursor = len(self.text)

    def history_prev(self) -> None:
        if not self.history or self.hist_idx <= 0:
            return
        if self.hist_idx == len(self.history):
            self.draft = self.text
        self.hist_idx -= 1
        self.text = self.history[self.hist_idx]
        self.cursor = len(self.text)
        self._reset_tab()

    def history_next(self) -> None:
        if self.hist_idx >= len(self.history):
            return
        self.hist_idx += 1
        self.text = self.draft if self.hist_idx == len(self.history) else self.history[self.hist_idx]
        self.cursor = len(self.text)
        self._reset_tab()

    @staticmethod
    def _shared_prefix(values: list[str]) -> str:
        low, high = min(values), max(values)
        for idx, ch in enumerate(low):
            if ch != high[idx]:
                return low[:idx]
        return low

    def _accept_item(self, item: CompletionItem) -> None:
        self.text = item.insert
        self.cursor = len(self.text) if item.cursor_pos < 0 else item.cursor_pos

    def apply_tab(self, matches: tuple[CompletionItem, ...]) -> None:
        pool = self.tab_matches or matches
        if not pool:
            return
        if len(pool) == 1:
            self._accept_item(pool[0])
            self._reset_tab()
            return
        prefix = self._shared_prefix([item.insert for item in pool])
        if self.tab_idx < 0 and len(prefix) > len(self.text):
            self.text = prefix
            self.cursor = len(self.text)
            return
        self.tab_matches = pool
        self.tab_idx = (self.tab_idx + 1) % len(pool)
        self._accept_item(pool[self.tab_idx])


class LineEditor:
    """Interactive prompt editor with live highlighting, prefix suggestions, Tab, and history."""

    def __init__(
        self,
        renderer: TuiRenderer,
        completer: Callable[[str, int], tuple[CompletionItem, ...]] | None = None,
        valid_commands: tuple[str, ...] = (),
        prompt: str = "",
    ) -> None:
        self.renderer = renderer
        self.completer = completer
        self.valid_commands = valid_commands
        self.prompt = prompt
        self._on_clear: Callable[[], None] | None = None

    def _matches(self, text: str, cursor: int) -> tuple[tuple[CompletionItem, ...], int]:
        if self.completer is None:
            return (), 0
        all_items = self.completer(text, cursor)
        shown = all_items[:MAX_SUGGESTIONS]
        return shown, max(0, len(all_items) - len(shown))

    def _render_frame(
        self,
        out: TextIO,
        state: _EditBuffer,
        matches: tuple[CompletionItem, ...],
        *,
        extra_count: int = 0,
    ) -> None:
        prefix = self.prompt or self.renderer.prompt_prefix()
        visible_prefix = len(self.prompt) if self.prompt else PROMPT_WIDTH
        styled = self.renderer.highlighter.highlight_input(state.text, self.valid_commands)
        out.write(f"\r\x1b[2K{prefix}{styled}\x1b[J")
        if matches:
            pairs = tuple((m.label, m.description) for m in matches)
            rows = list(self.renderer.suggestions_lines(pairs, selected=state.tab_idx))
            if extra_count > 0:
                more = self.renderer.highlighter.style(
                    f"    … +{extra_count} more (type to filter)",
                    self.renderer.theme.dim,
                )
                rows.append(more)
            for row in rows:
                out.write("\n" + row)
            out.write(f"\x1b[{len(rows)}A")
        out.write(f"\r\x1b[{visible_prefix + state.cursor + 1}G")
        out.flush()
        if self._on_clear is not None:
            self._on_clear()

    def _edit_dispatch(self, state: _EditBuffer) -> dict[KeyKind, Callable[[], None]]:
        return {
            KeyKind.BACKSPACE: state.backspace,
            KeyKind.DELETE: state.delete,
            KeyKind.CTRL_DELETE: state.delete_word_right,
            KeyKind.CTRL_K: state.kill_to_end,
            KeyKind.CTRL_U: state.clear_line,
            KeyKind.CTRL_W: state.delete_word,
            KeyKind.LEFT: state.move_left,
            KeyKind.RIGHT: state.move_right,
            KeyKind.CTRL_LEFT: state.move_word_left,
            KeyKind.CTRL_RIGHT: state.move_word_right,
            KeyKind.HOME: state.move_home,
            KeyKind.END: state.move_end,
            KeyKind.UP: state.history_prev,
            KeyKind.DOWN: state.history_next,
        }

    def _apply_key(
        self,
        key: KeyEvent,
        state: _EditBuffer,
        matches: tuple[CompletionItem, ...],
        actions: dict[KeyKind, Callable[[], None]],
    ) -> bool:
        if key.kind is KeyKind.CHAR:
            state.insert(key.text)
            return True
        if key.kind is KeyKind.TAB:
            state.apply_tab(matches)
            return True
        if action := actions.get(key.kind):
            action()
            return True
        return False

    @staticmethod
    def _is_eof(key: KeyEvent, text: str) -> bool:
        return key.kind is KeyKind.EOF or (key.kind is KeyKind.CTRL_D and not text)

    def _finish(self, out: TextIO, state: _EditBuffer, trailer: str) -> None:
        self._render_frame(out, state, ())
        out.write(trailer)
        out.flush()

    def read_line(
        self,
        reader: KeyReader,
        out: TextIO,
        history: list[str],
        on_clear: Callable[[], None] | None = None,
    ) -> str | None:
        """Read one interactive line; returns None on EOF/Ctrl-D (empty) or '' on Ctrl-C."""
        self._on_clear = on_clear
        state = _EditBuffer(history)
        actions = self._edit_dispatch(state)
        out.write("\n")
        with reader:
            while True:
                if state.tab_matches:
                    matches, extra = state.tab_matches, 0
                else:
                    matches, extra = self._matches(state.text, state.cursor)
                self._render_frame(out, state, matches, extra_count=extra)
                key = reader.read_key()
                if key.kind is KeyKind.ENTER:
                    self._finish(out, state, "\n")
                    return state.text
                if key.kind is KeyKind.CTRL_C:
                    self._finish(out, state, "^C\n")
                    return ""
                if self._is_eof(key, state.text):
                    self._finish(out, state, "\n")
                    return None
                self._apply_key(key, state, matches, actions)


class TerminalPicker:
    """Inline arrow-key selection menu and text prompt for interactive TUI switching."""

    def __init__(
        self,
        renderer: TuiRenderer,
        on_clear: Callable[[], None] | None = None,
    ) -> None:
        self.renderer = renderer
        self.on_clear = on_clear

    def _clear_block(self, out: TextIO, rendered_lines: int) -> None:
        if rendered_lines > 1:
            out.write(f"\x1b[{rendered_lines - 1}A")
        out.write("\r\x1b[J")
        out.flush()
        if self.on_clear is not None:
            self.on_clear()

    def _draw_menu(
        self,
        out: TextIO,
        title: str,
        options: tuple[str, ...],
        cursor: int,
        prev_lines: int,
    ) -> int:
        if prev_lines > 0:
            self._clear_block(out, prev_lines)
        rows = self.renderer.picker_lines(title, options, cursor)
        out.write("\n".join(rows))
        out.flush()
        return len(rows)

    @staticmethod
    def _step_cursor(key: KeyEvent, cursor: int, count: int) -> int:
        if key.kind is KeyKind.UP or (key.kind is KeyKind.CHAR and key.text == "k"):
            return (cursor - 1) % count
        if key.kind is KeyKind.DOWN or (key.kind is KeyKind.CHAR and key.text == "j"):
            return (cursor + 1) % count
        return cursor

    @staticmethod
    def _is_cancel(key: KeyEvent) -> bool:
        return key.kind in (KeyKind.ESC, KeyKind.CTRL_C, KeyKind.CTRL_D, KeyKind.EOF) or (
            key.kind is KeyKind.CHAR and key.text == "q"
        )

    def choose(
        self,
        title: str,
        options: tuple[str, ...],
        current: int,
        reader: KeyReader,
        out: TextIO,
    ) -> int | None:
        """Present an arrow-key menu and return the chosen option index, or None if cancelled."""
        if not options:
            return None
        cursor = max(0, min(current, len(options) - 1))
        drawn = 0
        with reader:
            while True:
                drawn = self._draw_menu(out, title, options, cursor, drawn)
                key = reader.read_key()
                if key.kind is KeyKind.ENTER:
                    self._clear_block(out, drawn)
                    return cursor
                if self._is_cancel(key):
                    self._clear_block(out, drawn)
                    return None
                cursor = self._step_cursor(key, cursor, len(options))

    def prompt_text(self, label: str, reader: KeyReader, out: TextIO) -> str | None:
        """Read a single custom text value (e.g. an arbitrary OpenRouter model slug)."""
        editor = LineEditor(self.renderer, prompt=f"{label}: ")
        value = editor.read_line(reader, out, [], on_clear=self.on_clear)
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None
