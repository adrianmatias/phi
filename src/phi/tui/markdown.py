"""ANSI Theme, live input/Python Highlighter, and Rich-backed terminal MarkdownRenderer."""

import io
import keyword
import re
import shutil
import tokenize
from dataclasses import dataclass

from rich.console import Console
from rich.markdown import Markdown
from rich.theme import Theme as RichTheme

PHI_BUILTINS: frozenset[str] = frozenset(
    {"done", "invoke", "delegate", "swarm", "transcript", "history", "scope"}
)
CHECKBOX_DONE_RE = re.compile(r"^(\s*[-*]\s+)\[[xX]\]\s+", re.MULTILINE)
CHECKBOX_TODO_RE = re.compile(r"^(\s*[-*]\s+)\[ \]\s+", re.MULTILINE)
RICH_MARKDOWN_THEME = RichTheme(
    {
        "markdown.h1": "bold cyan",
        "markdown.h2": "bold cyan",
        "markdown.h3": "bold",
        "markdown.item.bullet": "yellow",
        "markdown.item.number": "yellow",
        "markdown.code": "cyan",
        "markdown.block_quote": "dim",
        "markdown.link": "bold cyan",
        "markdown.link_url": "dim",
    }
)


@dataclass(frozen=True, slots=True)
class Theme:
    """Declarative ANSI color schema shared across prompts, markdown, highlighting, and pickers."""

    reset: str = "\x1b[0m"
    bold: str = "\x1b[1m"
    dim: str = "\x1b[2m"
    gold: str = "\x1b[1;33m"
    accent: str = "\x1b[1;36m"
    command: str = "\x1b[1;35m"
    arg: str = "\x1b[33m"
    keyword: str = "\x1b[35m"
    builtin: str = "\x1b[36m"
    string: str = "\x1b[32m"
    number: str = "\x1b[33m"
    comment: str = "\x1b[2;37m"
    ok: str = "\x1b[32m"
    warn: str = "\x1b[33m"
    err: str = "\x1b[1;31m"
    selected: str = "\x1b[7;36m"


DEFAULT_THEME = Theme()


@dataclass(frozen=True, slots=True)
class Highlighter:
    """Syntax and slash-command highlighter using stdlib tokenize and the active Theme."""

    color: bool = True
    theme: Theme = DEFAULT_THEME

    def style(self, text: str, code: str) -> str:
        """Wrap text in ANSI color escapes when color output is enabled."""
        return f"{code}{text}{self.theme.reset}" if self.color and text else text

    def _token_color(self, tok_type: int, tok_str: str) -> str:
        if tok_type == tokenize.COMMENT:
            return self.theme.comment
        if tok_type in (
            tokenize.STRING,
            tokenize.FSTRING_START,
            tokenize.FSTRING_MIDDLE,
            tokenize.FSTRING_END,
        ):
            return self.theme.string
        if tok_type == tokenize.NUMBER:
            return self.theme.number
        if tok_type == tokenize.NAME and keyword.iskeyword(tok_str):
            return self.theme.keyword
        if tok_type == tokenize.NAME and tok_str in PHI_BUILTINS:
            return self.theme.builtin
        return ""

    @staticmethod
    def _line_offsets(code: str) -> list[int]:
        offsets = [0]
        for line in code.splitlines(keepends=True):
            offsets.append(offsets[-1] + len(line))
        return offsets

    def _render_tokens(self, code: str, tokens: list[tokenize.TokenInfo]) -> str:
        offsets = self._line_offsets(code)
        out: list[str] = []
        cursor = 0
        for tok in tokens:
            start = offsets[tok.start[0] - 1] + tok.start[1]
            end = offsets[tok.end[0] - 1] + tok.end[1]
            if end <= start:
                continue
            out.append(code[cursor:start])
            color = self._token_color(tok.type, tok.string)
            out.append(self.style(code[start:end], color) if color else code[start:end])
            cursor = end
        out.append(code[cursor:])
        return "".join(out)

    def highlight_python(self, code: str) -> str:
        """Highlight Python source using stdlib tokenize, falling back cleanly on syntax errors."""
        if not self.color or not code:
            return code
        try:
            tokens = list(tokenize.generate_tokens(io.StringIO(code).readline))
        except tokenize.TokenError, IndentationError:
            return self.style(code, self.theme.builtin)
        return self._render_tokens(code, tokens)

    def _highlight_backticks(self, text: str) -> str:
        parts = text.split("`")
        if len(parts) < 3:
            return text
        styled: list[str] = []
        for idx, segment in enumerate(parts):
            is_code = idx % 2 == 1 and idx < len(parts) - 1
            styled.append(self.style(f"`{segment}`", self.theme.builtin) if is_code else segment)
        return "".join(styled)

    def _highlight_at_refs(self, text: str) -> str:
        if "@" not in text:
            return text
        parts = text.split(" ")
        styled = [
            self.style(part, self.theme.builtin) if part.startswith("@") and len(part) > 1 else part
            for part in parts
        ]
        return " ".join(styled)

    def highlight_input(self, line: str, valid_commands: tuple[str, ...] = ()) -> str:
        """Highlight a live user input line: `/command`, arguments, `@file` paths, and inline code."""
        if not self.color or not line:
            return line
        if line.startswith("/"):
            head, sep, tail = line.partition(" ")
            known = not valid_commands or any(
                cmd.startswith(head.lower()) for cmd in valid_commands
            )
            head_color = self.theme.command if known else self.theme.err
            styled_tail = self.style(tail, self.theme.arg) if tail else ""
            return self.style(head, head_color) + sep + styled_tail
        return self._highlight_backticks(self._highlight_at_refs(line))


@dataclass(frozen=True, slots=True)
class MarkdownRenderer:
    """Rich-backed terminal Markdown renderer with reflow-safe line trimming and NO_COLOR fallback."""

    color: bool = True
    theme: Theme = DEFAULT_THEME
    width: int = 0

    def _columns(self) -> int:
        if self.width > 0:
            return max(40, self.width)
        return max(40, shutil.get_terminal_size((100, 24)).columns - 1)

    @staticmethod
    def _prepare(text: str) -> str:
        prepared = CHECKBOX_DONE_RE.sub(r"\1✓ ", text)
        return CHECKBOX_TODO_RE.sub(r"\1☐ ", prepared)

    def render(self, text: str) -> str:
        """Render Markdown via Rich when color is enabled, or return plain text for NO_COLOR."""
        if not text or not self.color:
            return text
        buf = io.StringIO()
        console = Console(
            file=buf,
            force_terminal=True,
            no_color=False,
            color_system="standard",
            width=self._columns(),
            highlight=False,
            theme=RICH_MARKDOWN_THEME,
        )
        console.print(Markdown(self._prepare(text), code_theme="ansi_dark", justify="left"))
        return "\n".join(line.rstrip() for line in buf.getvalue().splitlines()).strip("\n")
