# R6-J fold spec — open-ended work, frozen rubric, a judge outside the arms (2026-12-15)

mat's rulings: *"r6-j would add many moving parts and subjectivity"* (2026-12-14) → *"do not drop
the r6-j. coding is solved, my usecases are the one to optimize if we can set a measurement of
output quality"* (2026-12-15). So R6-J stays, re-opened with the moving parts bounded:

## the bound moving parts (frozen before any run)

1. **Prompts come from mat's real work** — one deliverable each, four classes: a memo from a
   source document, a plan from a repo tree, a refactor judgement (what would you change and why),
   a benchmark analysis from a results file. 4 tasks, one per class, frozen with their source
   material copied into the task dir.
2. **One frozen rubric per task** (`rubric.md`): 5 numbered criteria, each 0–4 with anchored
   descriptors (0 absent, 2 adequate, 4 strong), plus a hard gate (e.g. "cites no invented
   numbers"). A rubric is edited only between rounds, never on the fold.
3. **The judge is outside the arms**: arms run `DeepSeek-V4.1-Flash-1214` @ `high`; the judge is
   `gemini-4-neon-xhigh` via `agy-cli` (different family, separate vendor). The judge sees the
   deliverable and the rubric, not the harness name (blind, randomized file name), and returns
   structured JSON `{criterion: score, rationale, gate_ok}`.
4. **Agreement sample**: mat (or a second judge from a third family) scores 2 of the 4 prompts by
   hand; the reported quantity is **agreement (exact ±1 on the 0–4 scale) and the judge's
   spread** — not the raw mean alone.
5. **No cost comparison unless the band splits** — same rule as every fold since Round 6.

## what R6-J measures

Output quality on work that has **no deterministic check** — exactly the half the CPU-fold
saturation left uncovered (R2–R7 saturated for all arms). A number with an uncertainty: score per
criterion with the judge's spread, plus agreement on the hand-scored sample.

## state

- **Spec written 2026-12-15 (round 47), not yet run.** Generator: the tasks themselves are written
  by hand from mat's real artifacts; the rubric is frozen in the fold file before the first arm
  run, per `skills/autoresearch` (the rule that protects the fold).
- Runner: the deterministic runner of R3–R7 (`/tmp/phi_oof_bench/runner_*.py` pattern) launches the
  same harness CLI per task, saves the deliverable, then calls the judge **after** all arms
  finished. The judge prompt is frozen beside each rubric.
- Next: write the 4 tasks + rubrics, freeze the fold file, run `phi` first, then the comparators
  only once the judge agrees with the hand scores on 2 prompts.
