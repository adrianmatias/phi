# now

What is true today; rewritten every round.

## state

- 2026-12-15 (round 53, phase: compress): **Ingested mat's Spark principle (avoid intermediate
  LLM checkpoints), elevated the entire Rounds 45–52 eval climb onto the human-readable surface,
  verified `13/13` gates + `--prove`, refreshed global `phi`, and committed & pushed a clean
  checkpoint to `origin/main` while `phi-tb-slice2.service` continues running.**
  - **Spark principle ingested across tiers:**
    - `foundation.md` (`## phi`): added **Avoid intermediate LLM checkpoints (fuse inside the
      REPL)** — every LLM turn boundary is a Spark action barrier that blocks cross-step fusion and
      pays quadratic prefix replay + extra CoT turns.
    - `src/phi/runtime/engine.py`: sharpened `SYSTEM_PROMPT` and `TOOL_SYSTEM_PROMPT` to express
      avoiding intermediate turn checkpoints directly (zero prompt bloat).
    - `wiki/harness-decay.md`: added `## the Spark principle: avoid intermediate checkpoints`.
    - `wiki/cost-anatomy.md`: updated `4K/2K` → `32K` (`24K/6K`) and added `## 6. update` covering
      long-horizon CoT amnesia (`c11`) + quadratic cached-prefix replay from premature checkpoints.
    - `wiki/learnings.md`: folded Spark checkpoint principle into line 65 (`160/160` lines).
  - **Human-readable surface updated (`README.md`):**
    - Updated `## the code thesis` (single native `python(code)` tool, Spark stage fusion,
      metacognitive `phi_task`/`phi_state`/`phi_host_python`, dynamic per-child `effort=`).
    - Added `### the eval climb: Terminal-Bench, CoT amnesia, R6-J & the Spark principle` linking
      the full Rounds 45–52 arc (`vf2` `60/60` at `9,046x`, R6-J 2-family `96.7%` agreement,
      `8K → 32K` discovery, Slice 2 `c12` falsifier).
  - **Conjectures (`wiki/conjectures.md`):** `c11` promoted; `c12` open with two-sided falsifier
    across unseen 10-task TB Slice 2 (Axis A) and post-`32K` R6-J (Axis B).
  - **Detached 10-task unseen TB Slice 2 running (`phi-tb-slice2.service`, outside agy/gemini):**
    frozen in `wiki/benchmarks/terminal-bench-slice2-fold.md`; early unseen pass on
    `telecom-entity-resolution` (`1.0`, `100.0%` cache, `$0.718`); 4 `curl`-less images hit
    `setup_rc=127` on the pre-fix adapter (host-`uv` upload + loud `RuntimeError` now landed in
    `skills/autoresearch/scripts/phi_harbor_agent.py` for clean re-run). Monitor:
    `systemctl --user status phi-tb-slice2`, `tail -f /tmp/htask/tb-slice2.log`.
  - **Checkpoint shipped:** Rounds 48–53 committed and pushed to `origin/main` (`.githooks/pre-push`
    green), global `phi` refreshed (`uv tool install --reinstall -e .`), wheel rebuilt.

## next

1. Score `phi-tb-slice2.service` (`phi` vs `pi` on unseen 10-task TB Slice 2), and re-run the
   `setup_rc=127` `curl`-less tasks cleanly on the fixed host-`uv` + `32K` + Spark-prompt wheel
   (`c12` Axis A).
2. Re-run frozen **R6-J** on the `32K` + Spark-prompt wheel (`c12` Axis B) to test `4/4` completion
   and turn parity vs `pi`.
3. Clarify whether mat wants `pub` to also cut a GitHub release tag or change repo visibility
   (`github.com/adrianmatias/phi` is currently `PRIVATE`).
