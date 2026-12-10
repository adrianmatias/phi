"""Minimal pure-stdlib ANSI Theme, Python/input Highlighter, and terminal MarkdownRenderer."""

import io
import keyword
import re
import tokenize
from dataclasses import dataclass

PHI_BUILTINS: frozenset[str] = frozenset(
    {"done", "invoke", "delegate", "swarm", "transcript", "history", "scope"}
)
PYTHON_FENCE_LANGS: frozenset[str] = frozenset({"", "py", "python"})
BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
ITALIC_RE = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
NUMBERED_RE = re.compile(r"^(\s*)(\d+\.)\s+(.*)$")
HR_RE = re.compile(r"^\s*([-*_])\1{2,}\s*$")
TABLE_SEP_RE = re.compile(r"^\s*\|?(\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$")


@dataclass(frozen=True, slots=True)
class Theme:
    """Declarative ANSI color schema shared across prompts, markdown, highlighting, and pickers."""

    reset: str = "\x1b[0m"
    bold: str = "\x1b[1m"
    dim: str = "\x1b[2m"
    italic: str = "\x1b[3m"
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
        except (tokenize.TokenError, IndentationError):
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
            known = not valid_commands or any(cmd.startswith(head.lower()) for cmd in valid_commands)
            head_color = self.theme.command if known else self.theme.err
            styled_tail = self.style(tail, self.theme.arg) if tail else ""
            return self.style(head, head_color) + sep + styled_tail
        return self._highlight_backticks(self._highlight_at_refs(line))


@dataclass(frozen=True, slots=True)
class MarkdownRenderer:
    """Minimal terminal Markdown renderer for headings, inline styles, lists, quotes, tables, fences."""

    color: bool = True
    theme: Theme = DEFAULT_THEME

    @property
    def _hl(self) -> Highlighter:
        return Highlighter(color=self.color, theme=self.theme)

    def _style(self, text: str, code: str) -> str:
        return self._hl.style(text, code)

    def _style_prose_chunk(self, chunk: str) -> str:
        if not self.color:
            return chunk
        text = LINK_RE.sub(
            lambda m: f"{self._style(m.group(1), self.theme.accent)} "
            f"{self._style('(' + m.group(2) + ')', self.theme.dim)}",
            chunk,
        )
        text = BOLD_RE.sub(lambda m: self._style(m.group(1), self.theme.bold), text)
        return ITALIC_RE.sub(lambda m: self._style(m.group(1), self.theme.italic), text)

    def _render_inline(self, text: str) -> str:
        parts = text.split("`")
        out: list[str] = []
        for idx, segment in enumerate(parts):
            is_code = idx % 2 == 1 and idx < len(parts) - 1
            if is_code:
                out.append(self._style(f"`{segment}`", self.theme.builtin))
            else:
                out.append(self._style_prose_chunk(segment))
        return "".join(out)

    def _render_heading(self, stripped: str) -> str:
        level = len(stripped) - len(stripped.lstrip("#"))
        title = stripped[level:].strip()
        if not self.color:
            return stripped
        if level == 1:
            rule = self._style("─" * min(40, max(6, len(title))), self.theme.dim)
            return f"{self._style(title, self.theme.accent)}\n{rule}"
        code = self.theme.accent if level == 2 else self.theme.bold
        return self._style(title, code)

    def _render_list_item(self, indent: str, stripped: str) -> str:
        body = stripped[2:]
        if not self.color:
            return f"{indent}{stripped}"
        if body.startswith(("[x] ", "[X] ")):
            return f"{indent}{self._style('✓', self.theme.ok)} {self._render_inline(body[4:])}"
        if body.startswith("[ ] "):
            return f"{indent}{self._style('☐', self.theme.warn)} {self._render_inline(body[4:])}"
        return f"{indent}{self._style('•', self.theme.arg)} {self._render_inline(body)}"

    @staticmethod
    def _split_key_value(stripped: str) -> tuple[str, str] | None:
        if stripped.startswith(("http://", "https://")) or ": " not in stripped:
            return None
        key, _, rest = stripped.partition(": ")
        if not key or len(key) > 32 or "`" in key:
            return None
        return key, rest

    def _render_key_line(self, indent: str, stripped: str) -> str | None:
        if stripped.endswith(":") and len(stripped) <= 33 and " " not in stripped[:-1]:
            return f"{indent}{self._style(stripped, self.theme.accent)}"
        pair = self._split_key_value(stripped)
        if pair is None:
            return None
        key, rest = pair
        return f"{indent}{self._style(key + ':', self.theme.accent)} {self._render_inline(rest)}"

    def _render_body_line(self, indent: str, stripped: str) -> str:
        if stripped.startswith(("- ", "* ")):
            return self._render_list_item(indent, stripped)
        if match := NUMBERED_RE.match(indent + stripped):
            num = self._style(match.group(2), self.theme.arg)
            return f"{match.group(1)}{num} {self._render_inline(match.group(3))}"
        if keyed := self._render_key_line(indent, stripped):
            return keyed
        return f"{indent}{self._render_inline(stripped)}"

    def _render_prose_line(self, line: str) -> str:
        stripped = line.lstrip()
        if not stripped:
            return ""
        indent = line[: len(line) - len(stripped)]
        if stripped.startswith("#") and " " in stripped:
            return self._render_heading(stripped)
        if HR_RE.match(stripped):
            return self._style("─" * 36, self.theme.dim)
        if stripped.startswith("> "):
            bar = self._style("│", self.theme.dim)
            return f"{indent}{bar} {self._style(stripped[2:], self.theme.dim)}"
        return self._render_body_line(indent, stripped)

    @staticmethod
    def _parse_table_row(line: str) -> list[str]:
        return [cell.strip() for cell in line.strip().strip("|").split("|")]

    def _render_table(self, raw_rows: list[str]) -> list[str]:
        parsed = [self._parse_table_row(row) for row in raw_rows if not TABLE_SEP_RE.match(row)]
        if not parsed:
            return []
        cols = max(len(r) for r in parsed)
        widths = [
            max(len(row[c]) if c < len(row) else 0 for row in parsed)
            for c in range(cols)
        ]
        rendered: list[str] = []
        for idx, row in enumerate(parsed):
            padded = [f"{(row[c] if c < len(row) else ''):<{widths[c]}}" for c in range(cols)]
            line = "  " + " │ ".join(padded)
            rendered.append(self._style(line, self.theme.bold) if idx == 0 else line)
            if idx == 0 and len(parsed) > 1:
                divider = "  " + "─┼─".join("─" * w for w in widths)
                rendered.append(self._style(divider, self.theme.dim))
        return rendered

    def _render_fence(self, lang: str, body_lines: list[str]) -> list[str]:
        label = lang or "code"
        body = "\n".join(body_lines)
        highlighted = (
            self._hl.highlight_python(body)
            if lang in PYTHON_FENCE_LANGS
            else self._style(body, self.theme.dim)
        )
        if not self.color:
            return [f"```{lang}", *highlighted.splitlines(), "```"]
        top = self._style(f"┌─ {label} " + "─" * max(4, 24 - len(label)), self.theme.dim)
        bottom = self._style("└" + "─" * 28, self.theme.dim)
        bar = self._style("│", self.theme.dim)
        return [top, *(f"{bar} {row}" for row in highlighted.splitlines()), bottom]

    def _consume_table(self, lines: list[str], start: int) -> tuple[list[str], int]:
        rows: list[str] = []
        idx = start
        while idx < len(lines) and "|" in lines[idx] and lines[idx].strip():
            rows.append(lines[idx])
            idx += 1
        return self._render_table(rows), idx

    def _consume_fence(self, lines: list[str], start: int) -> tuple[list[str], int]:
        lang = lines[start].strip()[3:].strip().lower()
        body: list[str] = []
        idx = start + 1
        while idx < len(lines) and not lines[idx].strip().startswith("```"):
            body.append(lines[idx])
            idx += 1
        return self._render_fence(lang, body), min(len(lines), idx + 1)

    @staticmethod
    def _is_table_start(lines: list[str], idx: int) -> bool:
        return (
            idx + 1 < len(lines)
            and "|" in lines[idx]
            and bool(TABLE_SEP_RE.match(lines[idx + 1]))
        )

    def render(self, text: str) -> str:
        """Render Markdown text into terminal-styled headings, lists, quotes, tables, and fences."""
        if not text:
            return text
        lines = text.splitlines()
        out: list[str] = []
        idx = 0
        while idx < len(lines):
            if lines[idx].strip().startswith("```"):
                block, idx = self._consume_fence(lines, idx)
                out.extend(block)
            elif self._is_table_start(lines, idx):
                block, idx = self._consume_table(lines, idx)
                out.extend(block)
            else:
                out.append(self._render_prose_line(lines[idx]))
                idx += 1
        return "\n".join(out)
