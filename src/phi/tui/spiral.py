"""Golden-ratio spiral geometry and unified TUI iconography rooted in φ = 1 + 1/φ."""

import math
from dataclasses import dataclass
from enum import StrEnum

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
"""Per square phase (left, top, right, bottom), quarter arc `(centre, start, end)` fractions."""

type _Box = tuple[float, float, float, float]
type _Square = tuple[float, float, float]
type _Arc = tuple[float, float, float, float, float, int]
type _Span = tuple[str, SpiralTone]


@dataclass(frozen=True, slots=True)
class SpiralConst:
    """Single-point geometry constants governing the framed golden-spiral cascade."""

    phi: float = (1 + 5**0.5) / 2
    braille_base: int = 0x2800
    outer_arcs: int = 1
    min_side_dots: float = 2.0
    min_cut_dots: float = 8.0
    cut_step: int = 2
    max_squares: int = 12
    turn: float = math.pi / 2


SPIRAL_CONST = SpiralConst()


class SpiralTone(StrEnum):
    """Visual role assigned to each cell or span of a framed golden spiral."""

    EMPTY = "empty"
    FRAME = "frame"
    CUT = "cut"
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
    """Largest-square cascade in a φ frame: each cut leaves a square, its quarter arcs chain in."""

    rows: int = 9

    @property
    def cols(self) -> int:
        """Frame width in cells so the outer border centerline `(cols-1)/(2*(rows-1))` holds φ."""
        return max(3, round(2 * SPIRAL_CONST.phi * max(1, self.rows - 1)) + 1)

    def _interior_dims(self) -> tuple[int, int]:
        return max(0, self.cols - 2) * 2, max(0, self.rows - 2) * 4

    def _interior_box(self) -> _Box:
        width, height = self._interior_dims()
        if width < 2 or height < 2:
            return (0.0, 0.0, 0.0, 0.0)
        h_span = float(height - 1)
        w_span = min(float(width - 1), float(round(h_span * SPIRAL_CONST.phi)))
        x0 = float((width - 1 - int(w_span)) // 2)
        y0 = (height - 1 - h_span) / 2.0
        return (x0, y0, w_span, h_span)

    def squares(self) -> tuple[_Square, ...]:
        """Cut the largest square off the interior golden rectangle, cycling left/top/right/bot."""
        box = self._interior_box()
        squares: list[_Square] = []
        for turn in range(SPIRAL_CONST.max_squares):
            side = min(box[2], box[3])
            if side < SPIRAL_CONST.min_side_dots:
                break
            squares.append(_cut(turn % 4, box, side))
            box = _shrink(turn % 4, box, side)
        return tuple(squares)

    @staticmethod
    def arc_chain(squares: tuple[_Square, ...]) -> tuple[_Arc, ...]:
        """One quarter arc per square, each starting tangentially where the previous one ended."""
        arcs: list[_Arc] = []
        for ordinal, (x, y, side) in enumerate(squares):
            centre, start, _end = _arc_points(ordinal % 4, x, y, side)
            a0 = math.atan2(start[1] - centre[1], start[0] - centre[0])
            arcs.append((centre[0], centre[1], side, a0, a0 + SPIRAL_CONST.turn, ordinal))
        return tuple(arcs)

    @staticmethod
    def frame_mask(cols: int, rows: int) -> list[list[int]]:
        """Box-drawing bitmask of the rounded φ outer frame."""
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
    def rasterize_cuts(
        squares: tuple[_Square, ...],
        width: int,
        height: int,
    ) -> list[list[bool]]:
        """Plot subtle architectural square-cut hairlines inside the interior dot canvas."""
        grid = [[False] * width for _ in range(height)]
        for ordinal, square in enumerate(squares):
            if square[2] < SPIRAL_CONST.min_cut_dots:
                break
            _stamp_cut(grid, ordinal % 4, square, width, height)
        return grid

    @staticmethod
    def rasterize(arcs: tuple[_Arc, ...], width: int, height: int) -> list[list[int | None]]:
        """Plot each quarter arc onto the interior dot canvas without border clipping."""
        grid: list[list[int | None]] = [[None] * width for _ in range(height)]
        for cx, cy, radius, a0, a1, ordinal in arcs:
            steps = max(64, int(abs(radius) * 24))
            for step in range(steps + 1):
                theta = a0 + (a1 - a0) * (step / steps)
                px = round(cx + radius * math.cos(theta))
                py = round(cy + radius * math.sin(theta))
                if 0 <= px < width and 0 <= py < height:
                    grid[py][px] = ordinal
        return grid

    @staticmethod
    def _encode_interior(
        arcs: list[list[int | None]],
        cuts: list[list[bool]],
        row: int,
        col: int,
    ) -> _Span:
        arc_dots = 0
        cut_dots = 0
        newest = -1
        for dx, dy, bit in BRAILLE_DOTS:
            py, px = row * 4 + dy, col * 2 + dx
            if (ordinal := arcs[py][px]) is not None:
                arc_dots |= bit
                newest = max(newest, ordinal)
            if cuts[py][px]:
                cut_dots |= bit
        if arc_dots:
            tone = SpiralTone.OUTER if newest < SPIRAL_CONST.outer_arcs else SpiralTone.INNER
            return chr(SPIRAL_CONST.braille_base + arc_dots), tone
        if cut_dots:
            return chr(SPIRAL_CONST.braille_base + cut_dots), SpiralTone.CUT
        return " ", SpiralTone.EMPTY

    @classmethod
    def _encode_cell(
        cls,
        mask: list[list[int]],
        arcs: list[list[int | None]],
        cuts: list[list[bool]],
        row: int,
        col: int,
    ) -> _Span:
        if row in (0, len(mask) - 1) or col in (0, len(mask[0]) - 1):
            ch = BOX_CHARS[mask[row][col]]
            return ROUNDED_CORNERS.get(ch, ch), SpiralTone.FRAME
        return cls._encode_interior(arcs, cuts, row - 1, col - 1)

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
        width, height = self._interior_dims()
        squares = self.squares()
        arcs = self.rasterize(self.arc_chain(squares), width, height)
        cuts = self.rasterize_cuts(squares, width, height)
        mask = self.frame_mask(cols, rows)
        return tuple(
            self._merge_spans(tuple(self._encode_cell(mask, arcs, cuts, r, c) for c in range(cols)))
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


def _stamp_cut(
    grid: list[list[bool]],
    phase: int,
    square: _Square,
    width: int,
    height: int,
) -> None:
    x, y, side = square
    step = SPIRAL_CONST.cut_step
    if phase in (0, 2):
        cx = round(x + side if phase == 0 else x)
        if 0 <= cx < width:
            for py in range(max(0, round(y)), min(height, round(y + side) + 1), step):
                grid[py][cx] = True
        return
    cy = round(y + side if phase == 1 else y)
    if 0 <= cy < height:
        for px in range(max(0, round(x)), min(width, round(x + side) + 1), step):
            grid[cy][px] = True


GLYPHS = Glyphs()
DEFAULT_SPIRAL = GoldenSpiral()
