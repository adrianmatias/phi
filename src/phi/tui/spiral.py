"""Golden-ratio spiral geometry and unified TUI iconography rooted in φ = 1 + 1/φ."""

import math
from dataclasses import dataclass
from enum import StrEnum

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

type _CellBox = tuple[int, int, int, int]
type _Square = tuple[int, int, int, int, int, int]
type _Span = tuple[str, SpiralTone]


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
    """Computes a recursive golden-rectangle subdivision where each cut leaves a square and arc."""

    cols: int = 25
    rows: int = 7
    subdivisions: int = 6

    @staticmethod
    def _add_hline(mask: list[list[int]], row: int, c_lo: int, c_hi: int) -> None:
        for col in range(c_lo, c_hi + 1):
            if col > c_lo:
                mask[row][col] |= 8
            if col < c_hi:
                mask[row][col] |= 2

    @staticmethod
    def _add_vline(mask: list[list[int]], col: int, r_lo: int, r_hi: int) -> None:
        for row in range(r_lo, r_hi + 1):
            if row > r_lo:
                mask[row][col] |= 1
            if row < r_hi:
                mask[row][col] |= 4

    @classmethod
    def _cut_vertical(
        cls,
        mask: list[list[int]],
        box: _CellBox,
        direction: int,
        turn: int,
    ) -> tuple[_CellBox, _Square] | None:
        c0, r0, c1, r1 = box
        span = min(c1 - c0 - 1, 2 * (r1 - r0))
        if span < 1:
            return None
        cut_c = c0 + span if direction == 0 else c1 - span
        cls._add_vline(mask, cut_c, r0, r1)
        if direction == 0:
            return (cut_c, r0, c1, r1), (c0, r0, cut_c, r1, direction, turn)
        return (c0, r0, cut_c, r1), (cut_c, r0, c1, r1, direction, turn)

    @classmethod
    def _cut_horizontal(
        cls,
        mask: list[list[int]],
        box: _CellBox,
        direction: int,
        turn: int,
    ) -> tuple[_CellBox, _Square] | None:
        c0, r0, c1, r1 = box
        span = min(r1 - r0 - 1, round((c1 - c0) / 2))
        if span < 1:
            return None
        cut_r = r0 + span if direction == 1 else r1 - span
        cls._add_hline(mask, cut_r, c0, c1)
        if direction == 1:
            return (c0, cut_r, c1, r1), (c0, r0, c1, cut_r, direction, turn)
        return (c0, r0, c1, cut_r), (c0, cut_r, c1, r1, direction, turn)

    def _subdivide(self, tw: int, th: int) -> tuple[list[list[int]], tuple[_Square, ...]]:
        mask = [[0] * tw for _ in range(th)]
        self._add_hline(mask, 0, 0, tw - 1)
        self._add_hline(mask, th - 1, 0, tw - 1)
        self._add_vline(mask, 0, 0, th - 1)
        self._add_vline(mask, tw - 1, 0, th - 1)
        box: _CellBox = (0, 0, tw - 1, th - 1)
        offset = 0 if (tw - 1) >= 2 * (th - 1) else 1
        squares: list[_Square] = []
        for turn in range(self.subdivisions):
            direction = (turn + offset) % 4
            cutter = self._cut_vertical if direction in (0, 2) else self._cut_horizontal
            step = cutter(mask, box, direction, turn)
            if step is None:
                break
            box, square = step
            squares.append(square)
        return mask, tuple(squares)

    @staticmethod
    def _arc_geometry(square: _Square) -> tuple[float, float, float, float, float, float] | None:
        c0, r0, c1, r1, direction, _turn = square
        ix0, ix1 = float((c0 + 1) * 2), float(c1 * 2 - 1)
        iy0, iy1 = float((r0 + 1) * 4), float(r1 * 4 - 1)
        if ix1 <= ix0 or iy1 <= iy0:
            return None
        rx, ry = ix1 - ix0, iy1 - iy0
        corners: tuple[tuple[float, float, float, float], ...] = (
            (ix1, iy1, math.pi, 1.5 * math.pi),
            (ix0, iy1, 1.5 * math.pi, 2.0 * math.pi),
            (ix0, iy0, 0.0, 0.5 * math.pi),
            (ix1, iy0, 0.5 * math.pi, math.pi),
        )
        cx, cy, a0, a1 = corners[direction]
        return cx, cy, rx, ry, a0, a1

    @classmethod
    def _stamp_arc(
        cls,
        grid: list[list[int | None]],
        square: _Square,
        width: int,
        height: int,
    ) -> None:
        geom = cls._arc_geometry(square)
        if geom is None:
            return
        cx, cy, rx, ry, a0, a1 = geom
        turn = square[5]
        steps = max(64, int(max(rx, ry) * 12))
        for idx in range(steps + 1):
            theta = a0 + (a1 - a0) * (idx / steps)
            px = round(cx + rx * math.cos(theta))
            py = round(cy + ry * math.sin(theta))
            if 0 <= px < width and 0 <= py < height:
                grid[py][px] = turn

    @classmethod
    def _rasterize_arcs(
        cls,
        squares: tuple[_Square, ...],
        tw: int,
        th: int,
    ) -> list[list[int | None]]:
        width, height = tw * 2, th * 4
        grid: list[list[int | None]] = [[None] * width for _ in range(height)]
        for square in squares:
            cls._stamp_arc(grid, square, width, height)
        return grid

    @staticmethod
    def _encode_spiral_cell(grid: list[list[int | None]], row: int, col: int) -> _Span:
        dots = 0
        max_turn = -1
        base_y = row * 4
        base_x = col * 2
        for dx, dy, bit in BRAILLE_DOTS:
            turn = grid[base_y + dy][base_x + dx]
            if turn is not None:
                dots |= bit
                max_turn = max(max_turn, turn)
        if not dots:
            return " ", SpiralTone.EMPTY
        tone = SpiralTone.OUTER if max_turn == 0 else SpiralTone.INNER
        return chr(BRAILLE_BASE + dots), tone

    @classmethod
    def _encode_cell(
        cls,
        mask: list[list[int]],
        spiral: list[list[int | None]],
        row: int,
        col: int,
    ) -> _Span:
        is_border = row in (0, len(mask) - 1) or col in (0, len(mask[0]) - 1)
        bits = mask[row][col]
        if is_border:
            ch = BOX_CHARS[bits]
            return ROUNDED_CORNERS.get(ch, ch), SpiralTone.FRAME
        if bits:
            return BOX_CHARS[bits], SpiralTone.CUT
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
        """Return run-length styled `(text, SpiralTone)` spans for the golden-square spiral."""
        tw = max(3, self.cols + 2)
        th = max(3, self.rows + 2)
        mask, squares = self._subdivide(tw, th)
        spiral = self._rasterize_arcs(squares, tw, th)
        return tuple(
            self._merge_spans(tuple(self._encode_cell(mask, spiral, r, c) for c in range(tw)))
            for r in range(th)
        )


GLYPHS = Glyphs()
DEFAULT_SPIRAL = GoldenSpiral()
