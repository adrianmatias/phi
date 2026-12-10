"""Golden-ratio spiral geometry and unified TUI iconography rooted in φ = 1 + 1/φ."""

import math
from dataclasses import dataclass

PHI = (1.0 + math.sqrt(5.0)) / 2.0
BRAILLE_BASE = 0x2800
BRAILLE_DOTS: tuple[tuple[int, int, int], ...] = (
    (0, 0, 0x01),
    (0, 1, 0x02),
    (0, 2, 0x04),
    (0, 3, 0x40),
    (1, 0, 0x08),
    (1, 1, 0x10),
    (1, 2, 0x20),
    (1, 3, 0x80),
)

type _Box = tuple[float, float, float, float]
type _Arc = tuple[float, float, float, float, float]


@dataclass(frozen=True, slots=True)
class Glyphs:
    """Cohesive golden-spiral and φ iconography shared across TUI prompts, panels, and traces."""

    phi: str = "φ"
    prompt: str = "▸ "
    answer: str = "φ>"
    ready: str = "φ ready"
    thinking: str = "φ"
    exec: str = "⚙"
    delegate: str = "↳"
    swarm: str = "❖"
    ok: str = "✓"
    err: str = "✗"
    spinner: tuple[str, ...] = ("◜", "◠", "◝", "◞", "◡", "◟")


@dataclass(frozen=True, slots=True)
class GoldenSpiral:
    """Computes a self-referential Fibonacci golden spiral as framed Braille terminal art."""

    cols: int = 14
    rows: int = 4
    subdivisions: int = 7

    @staticmethod
    def _cut_square(box: _Box, turn: int) -> tuple[_Arc, _Box]:
        x0, y0, x1, y1 = box
        side = min(x1 - x0, y1 - y0)
        direction = turn % 4
        if direction == 0:
            return (x0 + side, y1, side, math.pi, 1.5 * math.pi), (x0 + side, y0, x1, y1)
        if direction == 1:
            return (x0, y0 + side, side, 1.5 * math.pi, 2.0 * math.pi), (x0, y0 + side, x1, y1)
        if direction == 2:
            return (x1 - side, y0, side, 0.0, 0.5 * math.pi), (x0, y0, x1 - side, y1)
        return (x1, y1 - side, side, 0.5 * math.pi, math.pi), (x0, y0, x1, y1 - side)

    def _golden_bounds(self, width: int, height: int) -> _Box:
        avail_w = width - 2.0
        avail_h = height - 1.5
        if avail_w / avail_h > PHI:
            rect_h = avail_h
            rect_w = rect_h * PHI
        else:
            rect_w = avail_w
            rect_h = rect_w / PHI
        ox = (width - 1 - rect_w) / 2.0
        oy = (height - 1 - rect_h) / 2.0
        return ox, oy, ox + rect_w, oy + rect_h

    def _quarter_arcs(self, width: int, height: int) -> tuple[_Arc, ...]:
        box = self._golden_bounds(width, height)
        arcs: list[_Arc] = []
        for turn in range(self.subdivisions):
            if min(box[2] - box[0], box[3] - box[1]) < 0.7:
                break
            arc, box = self._cut_square(box, turn)
            arcs.append(arc)
        return tuple(arcs)

    @staticmethod
    def _rasterize(arcs: tuple[_Arc, ...], width: int, height: int) -> list[list[bool]]:
        grid = [[False] * width for _ in range(height)]
        for cx, cy, radius, a0, a1 in arcs:
            steps = max(32, int(radius * 10))
            for idx in range(steps + 1):
                theta = a0 + (a1 - a0) * (idx / steps)
                px = round(cx + radius * math.cos(theta))
                py = round(cy + radius * math.sin(theta))
                if 0 <= px < width and 0 <= py < height:
                    grid[py][px] = True
        return grid

    @staticmethod
    def _encode_cell(grid: list[list[bool]], row: int, col: int) -> str:
        mask = 0
        base_y = row * 4
        base_x = col * 2
        for dx, dy, bit in BRAILLE_DOTS:
            if grid[base_y + dy][base_x + dx]:
                mask |= bit
        return chr(BRAILLE_BASE + mask)

    def braille_rows(self) -> tuple[str, ...]:
        """Render the mathematical golden spiral into crisp 2x4 sub-pixel Unicode Braille rows."""
        width = self.cols * 2
        height = self.rows * 4
        grid = self._rasterize(self._quarter_arcs(width, height), width, height)
        return tuple(
            "".join(self._encode_cell(grid, r, c) for c in range(self.cols))
            for r in range(self.rows)
        )

    def framed_rows(self) -> tuple[tuple[str, str, str], ...]:
        """Return `(left_frame, spiral_inner, right_frame)` rows with golden-cut notches."""
        cut_x = round(self.cols / PHI)
        cut_y = round(self.rows / PHI) - 1
        top = f"╭{'─' * cut_x}┬{'─' * (self.cols - cut_x - 1)}╮"
        bottom = f"╰{'─' * cut_x}┴{'─' * (self.cols - cut_x - 1)}╯"
        body = tuple(
            ("│", row, "┤" if idx == cut_y else "│") for idx, row in enumerate(self.braille_rows())
        )
        return ((top, "", ""), *body, (bottom, "", ""))


GLYPHS = Glyphs()
DEFAULT_SPIRAL = GoldenSpiral()
