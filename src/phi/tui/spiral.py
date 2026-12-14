"""Golden-ratio spiral geometry and unified TUI iconography rooted in φ = 1 + 1/φ."""

import math
from dataclasses import dataclass
from enum import StrEnum

PHI = (1 + 5**0.5) / 2
"""The golden ratio: frame width is `2·φ·rows` cells, so the dot grid itself is a φ rectangle."""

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
BOX_CHARS: dict[int, str] = {
    0: " ",
    1: "╵",
    2: "╶",
    4: "╷",
    8: "╴",
    5: "│",
    10: "─",
    6: "┌",
    12: "┐",
    3: "└",
    9: "┘",
    7: "├",
    13: "┤",
    14: "┬",
    11: "┴",
    15: "┼",
}
ROUNDED_CORNERS: dict[str, str] = {"┌": "╭", "┐": "╮", "└": "╰", "┘": "╯"}

ARC_TABLE: tuple[tuple[float, float, float, float, float, float], ...] = (
    (1.0, 1.0, 0.0, 1.0, 1.0, 0.0),
    (0.0, 1.0, 0.0, 0.0, 1.0, 1.0),
    (0.0, 0.0, 1.0, 0.0, 0.0, 1.0),
    (1.0, 0.0, 1.0, 1.0, 0.0, 0.0),
)
"""Per square phase (left, top, right, bottom), the quarter arc as `(centre, start, end)` fractions.

Each phase turns about the corner the previous arc stopped on, so the chain is tangent-continuous —
one sense of curvature from the outermost sweep to the innermost curl.
"""

OUTER_ARCS = 2
"""The cascade's first arcs stay gold `OUTER`; every curl inside them is `INNER`."""

MIN_SIDE_DOTS = 6.0
"""A square narrower than six dots cannot hold a readable quarter arc; the cascade stops there."""

TURN = math.pi / 2
"""Every arc turns exactly one quarter in the same sense: that single rule is the spiral."""

type _Box = tuple[float, float, float, float]
type _Square = tuple[float, float, float]
type _Arc = tuple[float, float, float, float, float, int]
type _Span = tuple[str, SpiralTone]


class SpiralTone(StrEnum):
    """Visual role assigned to each cell or span of a framed golden spiral."""

    EMPTY = "empty"
    FRAME = "frame"
    OUTER = "outer"
    INNER = "inner"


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
    """Largest-square cascade in a φ frame: each cut leaves a square, its quarter arcs chain inward."""

    rows: int = 8

    @property
    def cols(self) -> int:
        """Frame width in cells; `2·φ·rows` gives the dot grid the golden-ratio aspect."""
        return max(3, round(2 * PHI * self.rows))

    def squares(self) -> tuple[_Square, ...]:
        """Cut the largest square off the leftover rectangle, cycling left, top, right, bottom."""
        box: _Box = (0.0, 0.0, float(self.cols * 2), float(self.rows * 4))
        squares: list[_Square] = []
        for turn in range(9):
            side = min(box[2], box[3])
            if side < MIN_SIDE_DOTS:
                break
            squares.append(_cut(turn % 4, box, side))
            box = _shrink(turn % 4, box, side)
        return tuple(squares)

    @staticmethod
    def arc_chain(squares: tuple[_Square, ...]) -> tuple[_Arc, ...]:
        """One quarter arc per square, each starting where the previous one stopped."""
        arcs: list[_Arc] = []
        for ordinal, (x, y, side) in enumerate(squares):
            centre, start, _end = _arc_points(ordinal % 4, x, y, side)
            a0 = math.atan2(start[1] - centre[1], start[0] - centre[0])
            arcs.append((centre[0], centre[1], side, a0, a0 + TURN, ordinal))
        return tuple(arcs)

    @staticmethod
    def frame_mask(cols: int, rows: int) -> list[list[int]]:
        """Box-drawing bitmask of the rounded frame alone: the arc carries the proportion."""
        mask = [[0] * cols for _ in range(rows)]
        GoldenSpiral._add_hline(mask, 0, 0, cols - 1)
        GoldenSpiral._add_hline(mask, rows - 1, 0, cols - 1)
        GoldenSpiral._add_vline(mask, 0, 0, rows - 1)
        GoldenSpiral._add_vline(mask, cols - 1, 0, rows - 1)
        return mask

    @staticmethod
    def _add_hline(mask: list[list[int]], row: int, c_lo: int, c_hi: int) -> None:
        for col in range(max(0, c_lo), min(len(mask[0]) - 1, c_hi) + 1):
            if col > c_lo:
                mask[row][col] |= 8
            if col < c_hi:
                mask[row][col] |= 2

    @staticmethod
    def _add_vline(mask: list[list[int]], col: int, r_lo: int, r_hi: int) -> None:
        for row in range(max(0, r_lo), min(len(mask) - 1, r_hi) + 1):
            if row > r_lo:
                mask[row][col] |= 1
            if row < r_hi:
                mask[row][col] |= 4

    @staticmethod
    def rasterize(arcs: tuple[_Arc, ...], cols: int, rows: int) -> list[list[int | None]]:
        """Plot each arc on the dot canvas, remembering which cascade step lit the dot."""
        width, height = cols * 2, rows * 4
        grid: list[list[int | None]] = [[None] * width for _ in range(height)]
        for cx, cy, radius, a0, a1, ordinal in arcs:
            for step in range(max(64, int(abs(radius) * 16)) + 1):
                theta = a0 + (a1 - a0) * (step / max(64, int(abs(radius) * 16)))
                px = round(cx + radius * math.cos(theta))
                py = round(cy + radius * math.sin(theta))
                if 0 <= px < width and 0 <= py < height:
                    grid[py][px] = ordinal
        return grid

    @staticmethod
    def _encode_spiral_cell(grid: list[list[int | None]], row: int, col: int) -> _Span:
        dots = 0
        newest = -1
        for dx, dy, bit in BRAILLE_DOTS:
            ordinal = grid[row * 4 + dy][col * 2 + dx]
            if ordinal is not None:
                dots |= bit
                newest = max(newest, ordinal)
        if not dots:
            return " ", SpiralTone.EMPTY
        tone = SpiralTone.OUTER if newest < OUTER_ARCS else SpiralTone.INNER
        return chr(BRAILLE_BASE + dots), tone

    @classmethod
    def _encode_cell(
        cls, mask: list[list[int]], spiral: list[list[int | None]], row: int, col: int
    ) -> _Span:
        if row in (0, len(mask) - 1) or col in (0, len(mask[0]) - 1):
            ch = BOX_CHARS[mask[row][col]]
            return ROUNDED_CORNERS.get(ch, ch), SpiralTone.FRAME
        return cls._encode_spiral_cell(spiral, row, col)

    @staticmethod
    def _merge_spans(cells: tuple[_Span, ...]) -> tuple[_Span, ...]:
        merged: list[_Span] = []
        for text, tone in cells:
            if merged and merged[-1][1] == tone:
                merged[-1] = (merged[-1][0] + text, tone)
            else:
                merged.append((text, tone))
        return tuple(merged)

    def framed_spans(self) -> tuple[tuple[_Span, ...], ...]:
        """Return run-length styled `(text, SpiralTone)` spans, one tuple per rendered row."""
        cols, rows = self.cols, self.rows
        spiral = self.rasterize(self.arc_chain(self.squares()), cols, rows)
        mask = self.frame_mask(cols, rows)
        return tuple(
            self._merge_spans(tuple(self._encode_cell(mask, spiral, r, c) for c in range(cols)))
            for r in range(rows)
        )


def _cut(phase: int, box: _Box, side: float) -> _Square:
    x, y, width, height = box
    match phase:
        case 0 | 1:
            return (x, y, side)
        case 2:
            return (x + width - side, y, side)
        case _:
            return (x, y + height - side, side)


def _shrink(phase: int, box: _Box, side: float) -> _Box:
    x, y, width, height = box
    match phase:
        case 0:
            return x + side, y, width - side, height
        case 1:
            return x, y + side, width, height - side
        case 2:
            return x, y, width - side, height
        case _:
            return x, y, width, height - side


def _arc_points(
    phase: int, x: float, y: float, side: float
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
    cx, cy, sx, sy, ex, ey = ARC_TABLE[phase]
    return (
        (x + cx * side, y + cy * side),
        (x + sx * side, y + sy * side),
        (x + ex * side, y + ey * side),
    )


GLYPHS = Glyphs()
DEFAULT_SPIRAL = GoldenSpiral()
