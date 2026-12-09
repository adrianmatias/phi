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
MAX_STATIC_PREFIX_CHARS = 36_000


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
        except OSError:
            return ""
        return f"=== {name} ===\n{body}" if body else ""

    def render_prefix(self) -> str:
        """Read existing static anchor files in fixed order with zero volatile metadata."""
        if os.environ.get("PHI_NO_ANCHOR_CACHE", "").strip() in ("1", "true", "yes"):
            return ""
        sections: list[str] = []
        used = 0
        for name in self.files:
            chunk = self._read_anchor(name)
            if not chunk or used + len(chunk) > self.max_chars:
                continue
            sections.append(chunk)
            used += len(chunk)
        if not sections:
            return ""
        header = (
            "[Static Workspace Anchors — already loaded in context; "
            "do not re-read these files unless verifying an edit]"
        )
        return "\n\n".join([header, *sections])
