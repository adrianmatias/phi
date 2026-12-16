"""Deterministic static workspace anchor loader for high-hit KV-prefix prompt caching."""

import os
from dataclasses import dataclass
from pathlib import Path

ANCHOR_FILES: tuple[str, ...] = (
    "AGENTS.md",
    "objective.md",
    "foundation.md",
    "domain.md",
    "code-standard.md",
)
MAX_STATIC_PREFIX_CHARS = 64_000


@dataclass(frozen=True, slots=True)
class WorkspaceContext:
    """Builds a byte-invariant static anchor prefix shared across turns, sessions, and children."""

    root: Path
    files: tuple[str, ...] = ANCHOR_FILES
    max_chars: int = MAX_STATIC_PREFIX_CHARS

    def _read_anchor(self, name: str) -> str:
        path = self.root / name
        if not path.is_file():
            return ""
        try:
            body = path.read_text(encoding="utf-8").replace("\r\n", "\n").strip()
        except (OSError, UnicodeDecodeError):
            return ""
        return f"=== {name} ===\n{body}" if body else ""

    @staticmethod
    def _manifest_header(loaded: list[str], omitted: list[str]) -> str:
        loaded_text = ", ".join(loaded) if loaded else "(none)"
        omit_note = f"; omitted (exceeded budget): {', '.join(omitted)}" if omitted else ""
        tail = "; do not re-read loaded files unless verifying an edit" if loaded else ""
        return f"[Static Workspace Anchors — loaded: {loaded_text}{omit_note}{tail}]"

    def render_prefix(self) -> str:
        """Read existing static anchor files in fixed order with an explicit loaded/omitted manifest."""
        if os.environ.get("PHI_NO_ANCHOR_CACHE", "").strip() in ("1", "true", "yes"):
            return ""
        sections: list[str] = []
        loaded: list[str] = []
        omitted: list[str] = []
        used = 0
        for name in self.files:
            chunk = self._read_anchor(name)
            if not chunk:
                continue
            if used + len(chunk) > self.max_chars:
                omitted.append(name)
                continue
            sections.append(chunk)
            loaded.append(name)
            used += len(chunk)
        if not sections and not omitted:
            return ""
        return "\n\n".join([self._manifest_header(loaded, omitted), *sections])
