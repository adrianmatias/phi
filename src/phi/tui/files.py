"""Workspace file-tree prefix completion for `@folder/filename` references in the phi TUI."""

from dataclasses import dataclass
from pathlib import Path

from phi.tui.terminal import CompletionItem

IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "__pycache__",
        "node_modules",
    }
)


@dataclass(frozen=True, slots=True)
class FileTreeCompleter:
    """Completes `@folder/file` tokens against the local workspace directory tree."""

    root: Path

    @staticmethod
    def extract_token(line: str, cursor: int) -> tuple[int, str] | None:
        """Locate the `@prefix` token immediately under or left of cursor, if any."""
        pos = max(0, min(cursor, len(line)))
        start = pos
        while start > 0 and not line[start - 1].isspace():
            start -= 1
        token = line[start:pos]
        if not token.startswith("@"):
            return None
        return start, token[1:]

    @staticmethod
    def _format_size(path: Path) -> str:
        try:
            size = path.stat().st_size
        except OSError:
            return "file"
        if size >= 1_048_576:
            return f"{size / 1_048_576:.1f} MB"
        if size >= 1_024:
            return f"{size / 1_024:.1f} KB"
        return f"{size} B"

    @staticmethod
    def _matches_entry(name: str, name_prefix: str) -> bool:
        if name in IGNORED_DIRS:
            return False
        if name.startswith(".") and not name_prefix.startswith("."):
            return False
        return name.startswith(name_prefix)

    def _scan_dir(self, rel_dir: str, name_prefix: str) -> list[tuple[str, str]]:
        target = (self.root / rel_dir).resolve()
        root_resolved = self.root.resolve()
        if not target.is_dir() or not target.is_relative_to(root_resolved):
            return []
        dirs: list[tuple[str, str]] = []
        files: list[tuple[str, str]] = []
        for entry in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            if not self._matches_entry(entry.name, name_prefix):
                continue
            rel = f"{rel_dir}{entry.name}"
            if entry.is_dir():
                dirs.append((f"{rel}/", "dir"))
            else:
                files.append((rel, self._format_size(entry)))
        return dirs + files

    def complete(self, line: str, cursor: int, limit: int = 8) -> tuple[CompletionItem, ...]:
        """Return prefix-matching `@folder/` and `@folder/file` CompletionItems at cursor."""
        found = self.extract_token(line, cursor)
        if found is None:
            return ()
        start, prefix = found
        cleaned = prefix.lstrip("/")
        if "/" in cleaned:
            head, _, tail = cleaned.rpartition("/")
            rel_dir = f"{head}/"
        else:
            rel_dir, tail = "", cleaned
        entries = self._scan_dir(rel_dir, tail)[:limit]
        before = line[:start]
        after = line[cursor:]
        items: list[CompletionItem] = []
        for rel_path, desc in entries:
            label = f"@{rel_path}"
            inserted = f"{before}{label}{after}"
            items.append(CompletionItem(inserted, label, desc, cursor_pos=len(before) + len(label)))
        return tuple(items)

    def referenced_files(self, line: str) -> list[str]:
        """Return existing workspace relative file paths mentioned as `@path` in line."""
        root_resolved = self.root.resolve()
        found: list[str] = []
        for raw in line.split():
            if not raw.startswith("@") or len(raw) < 2:
                continue
            candidate = raw[1:].lstrip("/").rstrip(".,:;!?")
            resolved = (self.root / candidate).resolve()
            if (
                resolved.is_file()
                and resolved.is_relative_to(root_resolved)
                and candidate not in found
            ):
                found.append(candidate)
        return found

    @staticmethod
    def _extract_markdown_tail(text: str, max_lines: int = 6) -> str:
        lines = text.splitlines()
        headings = [idx for idx, line in enumerate(lines) if line.startswith("## ")]
        section = lines[headings[-1] :] if headings else [line for line in lines if line.strip()]
        non_empty = [line.rstrip() for line in section if line.strip()]
        return "\n".join(non_empty[:max_lines]) if headings else "\n".join(non_empty[-max_lines:])

    @classmethod
    def _preview_file(cls, path: Path, *, max_lines: int = 6) -> str:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        if path.suffix.lower() == ".md":
            return cls._extract_markdown_tail(text, max_lines=max_lines)
        non_empty = [line.rstrip() for line in text.splitlines() if line.strip()]
        return "\n".join(non_empty[-max_lines:])

    def preview_references(
        self,
        line: str,
        *,
        max_files: int = 3,
        max_lines: int = 6,
    ) -> tuple[tuple[str, str], ...]:
        """Extract compact start-of-run previews for `@file` references (latest section for `.md`)."""
        previews: list[tuple[str, str]] = []
        for ref in self.referenced_files(line)[:max_files]:
            snippet = self._preview_file(self.root / ref, max_lines=max_lines)
            if snippet:
                previews.append((ref, snippet))
        return tuple(previews)
