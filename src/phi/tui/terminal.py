"""Pure-stdlib raw-TTY key decoder, history store, live line editor, and arrow-key picker."""

import contextlib
import io
import os
import select
import shutil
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
PICKER_CHROME_ROWS = 2
READ_CHUNK = 4096
PASTE_START = "200~"
PASTE_END = "\x1b[201~"
PASTE_END_BYTES = PASTE_END.encode()
BRACKETED_PASTE_ON = "\x1b[?2004h"
BRACKETED_PASTE_OFF = "\x1b[?2004l"


class KeyKind(StrEnum):
    """Decoded terminal keystroke event kind."""

    CHAR = "char"
    PASTE = "paste"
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
    PAGE_UP = "page_up"
    PAGE_DOWN = "page_down"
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
    "5~": KeyKind.PAGE_UP,
    "6~": KeyKind.PAGE_DOWN,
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
                line for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()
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
        self._buf = b""
        self._pushback: KeyEvent | None = None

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
            except OSError, termios.error:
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
        except AttributeError, OSError, io.UnsupportedOperation:
            return None
        return fd if os.isatty(fd) else None

    @staticmethod
    def _utf8_extra(lead: int) -> int:
        if lead >= 0xF0:
            return 3
        if lead >= 0xE0:
            return 2
        return 1 if lead >= 0xC0 else 0

    def _append_from_fd(self, timeout: float | None = None) -> bool:
        if self._fd is None:
            return False
        ready, _, _ = select.select([self._fd], [], [], timeout)
        if not ready:
            return False
        data = os.read(self._fd, READ_CHUNK)
        if not data:
            return False
        self._buf += data
        return True

    def _fill_buffer(self, timeout: float | None = None) -> bool:
        if self._buf:
            return True
        return self._append_from_fd(timeout)

    def _read_byte(self, timeout: float | None = None) -> bytes:
        if not self._fill_buffer(timeout):
            return b""
        first = self._buf[:1]
        self._buf = self._buf[1:]
        return first

    def _read_utf8_fd(self, timeout: float | None = None) -> str:
        first = self._read_byte(timeout)
        if not first:
            return ""
        extra = self._utf8_extra(first[0])
        data = first + b"".join(self._read_byte() for _ in range(extra))
        return data.decode("utf-8", errors="replace")

    def _read_char(self, timeout: float | None = None) -> str:
        if self._fd is not None:
            return self._read_utf8_fd(timeout)
        return self.in_stream.read(1)

    def _read_paste_pipe(self) -> str:
        buffer = ""
        while True:
            ch = self.in_stream.read(1)
            if not ch:
                break
            buffer += ch
            if buffer.endswith(PASTE_END):
                return buffer[: -len(PASTE_END)]
        return buffer

    def _read_paste_fd(self) -> str:
        data = bytearray()
        keep = len(PASTE_END_BYTES) - 1
        while True:
            index = self._buf.find(PASTE_END_BYTES)
            if index >= 0:
                data.extend(self._buf[:index])
                self._buf = self._buf[index + len(PASTE_END_BYTES) :]
                break
            if len(self._buf) > keep:
                data.extend(self._buf[:-keep])
                self._buf = self._buf[-keep:]
            if not self._append_from_fd():
                data.extend(self._buf)
                self._buf = b""
                break
        return bytes(data).decode("utf-8", errors="replace")

    def _decode_csi(self) -> KeyEvent:
        seq = ""
        for _ in range(8):
            ch = self._read_char(timeout=ESCAPE_TIMEOUT_S)
            if not ch:
                break
            seq += ch
            if ch.isalpha() or ch == "~":
                break
        if seq == PASTE_START:
            body = self._read_paste_fd() if self._fd is not None else self._read_paste_pipe()
            return KeyEvent(KeyKind.PASTE, body)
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

    def push_back(self, key: KeyEvent) -> None:
        """Return one decoded key to the head of the queue for the next read_key call."""
        self._pushback = key

    def has_pending(self) -> bool:
        """True when another key can be decoded without blocking."""
        if self._pushback is not None:
            return True
        if self._fd is None:
            return False
        if self._buf:
            return True
        ready, _, _ = select.select([self._fd], [], [], 0)
        return bool(ready)

    def read_key(self) -> KeyEvent:
        """Read and decode the next key event from the underlying stream."""
        if self._pushback is not None:
            key = self._pushback
            self._pushback = None
            return key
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
        self.text = (
            self.draft if self.hist_idx == len(self.history) else self.history[self.hist_idx]
        )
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

    def _matches(self, text: str, cursor: int) -> tuple[tuple[CompletionItem, ...], int]:
        if self.completer is None:
            return (), 0
        all_items = self.completer(text, cursor)
        shown = all_items[:MAX_SUGGESTIONS]
        return shown, max(0, len(all_items) - len(shown))

    @staticmethod
    def _paste_text(text: str) -> str:
        """Collapse pasted line breaks into spaces so one paste stays a single prompt line."""
        return text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")

    def _display_slice(self, state: _EditBuffer) -> tuple[str, int]:
        """Return visible input and cursor offset, windowing lines wider than the terminal."""
        prefix_w = len(self.prompt) if self.prompt else PROMPT_WIDTH
        budget = max(8, self.renderer.term_width() - prefix_w - 1)
        if len(state.text) <= budget:
            return state.text, state.cursor
        start = min(max(0, state.cursor - budget // 2), len(state.text) - budget)
        return state.text[start : start + budget], state.cursor - start

    def _suggestion_rows(
        self,
        matches: tuple[CompletionItem, ...],
        extra_count: int,
        tab_idx: int,
    ) -> list[str]:
        if not matches:
            return []
        pairs = tuple((m.label, m.description) for m in matches)
        rows = list(self.renderer.suggestions_lines(pairs, selected=tab_idx))
        if extra_count > 0:
            rows.append(
                self.renderer.highlighter.style(
                    f"    … +{extra_count} more (type to filter)",
                    self.renderer.theme.dim,
                )
            )
        return rows

    def _render_frame(
        self,
        out: TextIO,
        state: _EditBuffer,
        matches: tuple[CompletionItem, ...],
        prev_rows: int,
        *,
        extra_count: int = 0,
    ) -> int:
        prefix = self.prompt or self.renderer.prompt_prefix()
        visible_prefix = len(self.prompt) if self.prompt else PROMPT_WIDTH
        shown, cursor = self._display_slice(state)
        styled = self.renderer.highlighter.highlight_input(shown, self.valid_commands)
        rows = self._suggestion_rows(matches, extra_count, state.tab_idx)
        total = max(len(rows), prev_rows)
        out.write(f"\r\x1b[2K{prefix}{styled}")
        for idx in range(total):
            out.write(f"\n\x1b[2K{rows[idx] if idx < len(rows) else ''}")
        if total:
            out.write(f"\x1b[{total}A")
        out.write(f"\r\x1b[{visible_prefix + cursor + 1}G")
        out.flush()
        return len(rows)

    def _refresh(
        self,
        out: TextIO,
        state: _EditBuffer,
        drawn: int,
    ) -> tuple[int, tuple[CompletionItem, ...]]:
        if state.tab_matches:
            matches, extra = state.tab_matches, 0
        else:
            matches, extra = self._matches(state.text, state.cursor)
        drawn = self._render_frame(out, state, matches, drawn, extra_count=extra)
        return drawn, matches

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
        if key.kind is KeyKind.PASTE:
            state.insert(self._paste_text(key.text))
            return True
        if key.kind is KeyKind.TAB:
            state.apply_tab(matches)
            return True
        if action := actions.get(key.kind):
            action()
            return True
        return False

    @staticmethod
    def _collect_chars(reader: KeyReader, first: KeyEvent) -> KeyEvent:
        chunks = [first.text]
        while reader.has_pending():
            nxt = reader.read_key()
            if nxt.kind is not KeyKind.CHAR:
                reader.push_back(nxt)
                break
            chunks.append(nxt.text)
        return KeyEvent(KeyKind.CHAR, "".join(chunks))

    @staticmethod
    def _is_eof(key: KeyEvent, text: str) -> bool:
        return key.kind is KeyKind.EOF or (key.kind is KeyKind.CTRL_D and not text)

    def _exit_response(self, key: KeyEvent, state: _EditBuffer) -> tuple[bool, str | None, str]:
        if key.kind is KeyKind.ENTER:
            return True, state.text, "\n"
        if key.kind is KeyKind.CTRL_C:
            return True, "", "^C\n"
        if self._is_eof(key, state.text):
            return True, None, "\n"
        return False, None, ""

    def _finish(
        self,
        out: TextIO,
        state: _EditBuffer,
        trailer: str,
        drawn: int,
    ) -> None:
        self._render_frame(out, state, (), drawn)
        out.write(BRACKETED_PASTE_OFF + trailer)
        out.flush()

    def read_line(
        self,
        reader: KeyReader,
        out: TextIO,
        history: list[str],
    ) -> str | None:
        """Read one interactive line; returns None on EOF/Ctrl-D (empty) or '' on Ctrl-C."""
        state = _EditBuffer(history)
        actions = self._edit_dispatch(state)
        out.write("\n" + BRACKETED_PASTE_ON)
        out.flush()
        with reader:
            drawn, matches = self._refresh(out, state, 0)
            while True:
                key = reader.read_key()
                if key.kind is KeyKind.CHAR:
                    key = self._collect_chars(reader, key)
                finished, result, trailer = self._exit_response(key, state)
                if finished:
                    self._finish(out, state, trailer, drawn)
                    return result
                if self._apply_key(key, state, matches, actions):
                    drawn, matches = self._refresh(out, state, drawn)


class TerminalPicker:
    """Inline scrollable arrow-key selection menu and text prompt for interactive TUI switching."""

    def __init__(
        self,
        renderer: TuiRenderer,
        reserved_rows: Callable[[], int] | None = None,
    ) -> None:
        self.renderer = renderer
        self._reserved_rows = reserved_rows or (lambda: 0)

    def _capacity(self) -> int:
        rows = shutil.get_terminal_size((100, 24)).lines
        return max(1, rows - PICKER_CHROME_ROWS - self._reserved_rows())

    @staticmethod
    def _clear_block(out: TextIO, rendered_lines: int) -> None:
        if rendered_lines <= 0:
            return
        out.write("\r\x1b[2K")
        for _ in range(rendered_lines - 1):
            out.write("\x1b[1A\r\x1b[2K")
        out.flush()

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
        out.write("\r" + "\n".join(rows))
        out.flush()
        return len(rows)

    @staticmethod
    def _window_title(title: str, top: int, shown: int, total: int) -> str:
        if shown >= total:
            return title
        return f"{title}  [{top + 1}-{top + shown}/{total}]"

    @staticmethod
    def _follow_cursor(top: int, cursor: int, visible: int, total: int) -> int:
        if cursor < top:
            return cursor
        if cursor >= top + visible:
            return cursor - visible + 1
        return max(0, min(top, max(0, total - visible)))

    @staticmethod
    def _step_cursor(key: KeyEvent, cursor: int, count: int, page: int) -> int:
        if key.kind in (KeyKind.UP, KeyKind.DOWN) or (
            key.kind is KeyKind.CHAR and key.text in ("j", "k")
        ):
            step = -1 if key.kind is KeyKind.UP or key.text == "k" else 1
            return (cursor + step) % count
        if key.kind is KeyKind.PAGE_UP:
            return max(0, cursor - page)
        if key.kind is KeyKind.PAGE_DOWN:
            return min(count - 1, cursor + page)
        if key.kind is KeyKind.HOME:
            return 0
        if key.kind is KeyKind.END:
            return count - 1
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
        """Present a scrollable arrow-key menu and return the chosen index, or None if cancelled."""
        if not options:
            return None
        cursor = max(0, min(current, len(options) - 1))
        visible = min(len(options), self._capacity())
        top = max(0, min(cursor - visible // 2, len(options) - visible))
        drawn = 0
        with reader:
            while True:
                top = self._follow_cursor(top, cursor, visible, len(options))
                window = options[top : top + visible]
                title_text = self._window_title(title, top, len(window), len(options))
                drawn = self._draw_menu(out, title_text, window, cursor - top, drawn)
                key = reader.read_key()
                if key.kind is KeyKind.ENTER:
                    self._clear_block(out, drawn)
                    return cursor
                if self._is_cancel(key):
                    self._clear_block(out, drawn)
                    return None
                cursor = self._step_cursor(key, cursor, len(options), visible)

    def prompt_text(self, label: str, reader: KeyReader, out: TextIO) -> str | None:
        """Read a single custom text value (e.g. an arbitrary OpenRouter model slug)."""
        editor = LineEditor(self.renderer, prompt=f"{label}: ")
        value = editor.read_line(reader, out, [])
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None
