# now

What is true today; rewritten every round.

## state

- 2026-12-14 (round 31, phase: compress): closed `log/mat.md:227-231` — committed and pushed
  rounds 25–29, rebuilt the intro golden spiral on real ψ proportion, cleaned the icon set, and
  pushed again.
  - **Committed & pushed (2 commits, `main` at `9d73c35`, pre-push hooks green):**
    - `4ad98f4` — rounds 25–29 (36 files, `+2,042/−457`): line-aware `CodeExtractor` + DSML history
      sanitization + batched-block prompt, warm `stream-json` CLI bridge with accurate cache
      accounting/transient retry/per-thread cancel, $O(1)$ REPL transcript IPC (`7.1 MB → 6.1 KB`
      over 60 turns), TUI error/title hygiene, plus the autoresearch/OOF evidence and `wiki/dreams/`.
    - `9d73c35` — golden-spiral rewrite (8 files, `+140/−153`).
  - **Spiral root cause and fix (`src/phi/tui/spiral.py`):** the old cascade cut 1:1 cell squares
    (2:1 on screen at 2×4 dots per cell) inside a 1.75-aspect canvas, and each arc's sweep was
    normalised to ±π/2 independently, so the chain broke into unrelated curls. Rebuilt on one rule:
    frame `cols = round(2·φ·rows)` (dot canvas ≈1.625 vs φ=1.618), cut the largest square each step,
    and every square contributes one quarter turn about the corner the previous arc stopped on —
    tangent-continuous by construction, so the sweep reads as one spiral. `SpiralTone.CUT` is gone
    with the interior cut lines; `TURN`, `ARC_TABLE`, `PHI`, `_cut`, `_shrink`, `_arc_points` are the
    whole mechanism.
  - **Banner and icons:** 8 spiral rows beside the info column, `/swarm` dropped from `cmds` to stay
    ≤100 columns; the terminal dot in `phi-mark.svg`/`phi-icon-mono.svg` now lands on the smallest
    arc's real end (`341.89, 305.93` and `345.94, 317.27`), `phi-banner.svg` snapped the same way, and
    both PNGs were regenerated from the updated mark. README's visual-identity paragraph now states
    the cascade rule instead of "Fibonacci subdivisions".
  - **Proved:** `uv run python -m ci gates` **13/13 green**, `--prove` **13/13 rejected**, `53/53`
    behaviour tests, `domain.md` re-rendered, working tree clean.
  - **Learning recorded:** a terminal golden spiral is a ratio in the dot grid, not a Fibonacci cell
    staircase (`wiki/learnings.md`, now 150/160 lines).

## next

1. **Run the `c5` held-out harness benchmark:** assemble ≥ 15 held-out tasks (≥ 3 each: apps, DS, ML,
   agentic dev, applied SWE — never tuned on `phi`/`ini`) comparing `phi` against `hermes`, `pi`,
   `dsh`, `freehand`, and `jaz` on pass rate (with spread), cost (uncached + total tokens), and
   wall-clock time.
