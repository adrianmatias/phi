# now

What is true today; rewritten every round.

## state

- 2026-12-14 (round 34, phase: expand → compress): closed `log/mat.md` latest prompt — integrated
  **`deepseek-harness` (`dsh`)** and **DeepSeek-V4.1-Flash-1214** into a complete **two-round
  learning-and-generalization benchmark** (**234 total live runs** across all 6 harnesses and 2
  unseen OOF folds).
  - **Stage 1 (Learning Stage — `dsh` integration + source study + 15-task R1 OOF, n=154):**
    - Installed `deepseek-harness-sdk` (`dsh` v0.2.3a3) in an isolated temp venv and ran all 15 R1
      OOF tasks on **DeepSeek-V4.1-Flash-1214** (`deepseek-flash` @ `high`): `dsh` scored `15/15`
      (`1` 180s timeout on `app_02`, `124+` turns, `2.71M+` tok, `95.5%` cache, `$0.1635+`, `57.3s`
      median). `phi` v1 already beat `dsh` on turns (`80`), total tokens (`843k`, `-69%`), wall
      clock (`34.4s`, `-40%`), cost (`$0.1494`), and footprint (`1.9 MB` / 2 deps vs `190 MB` /
      443 Cordis packages).
    - Harvested 4 lean, portable improvements from `dsh` + R1 trace forensics (rejecting Cordis
      plugin bloat and DeepSeek-specific `reasoning_content` replay after live A/B proved it a
      no-op across user turns):
      1. **`DeepSeek-V4.1-Flash-1214` support (`http.py`, `registry.py`):** live `client_metadata`
         badge parsing (`(1214)`) + `openrouter:deepseek/deepseek-v4.1-flash-1214` in `MODEL_CATALOG`.
      2. **Hysteretic `8K → 4K/2K` observation pruning + 20-var cap (`engine.py`)** inspired by
         `dsh`'s `compaction-tool-result-pruner`.
      3. **Advisory repeat-loop guard (`engine.py`)** inspired by `dsh`'s `repeat-tool-reminder`
         (non-blocking nudge on repeated identical code `>= 2` or error `>= 3`).
      4. **Concise batching while preserving inspect-before-`done()` (`engine.py`):** R2A pilot
         cut tokens `-47%` and cost `-26%`, caught premature `done()` on `ag_03`, and tightened
         wording before unseen Round 2.
    - Cross-family critic (`deepseek:deepseek-flash` via `delegate`) flagged masked error advisory
      + missing inspect-stdout clause — fixed cleanly via `_count_streak` / `_repeat_advisories`.
  - **Stage 2 (Unseen Round-2 Generalization Benchmark, n=80 — `wiki/benchmarks/2026-12-14-oof-benchmark.md`):**
    - **Round 2B (10 brand-new unseen OOF tasks × 5 harnesses, `DeepSeek-V4.1-Flash-1214` @ `high`, n=50):**
      `phi` v2 **10/10 (100%, 0 crashes)**, tied #1 fewest turns (**45**), **#1 lowest total tokens
      (`248k`: 5.1× leaner than `dsh` `1.26M`, 9.5× leaner than `hermes` `2.36M`, `-37%` vs `pi`,
      `-47%` vs `freehand`)**, and **`-28.5%` cheaper than `dsh`** (`$0.0661` vs `$0.0924`).
    - **Round 2C (5 stratified unseen R2 tasks, `openrouter:minimax/minimax-m4` @ `low`, n=15):**
      `phi` v2 **5/5 (100%, 0 crashes)** — **#1 lowest cost (`$0.0836`, `-27.5%` vs `pi`/`freehand`)**,
      **2.4× fewer turns (`13` vs `31`/`33`)**, and **6.2× fewer total tokens (`48.2k` vs `299.9k`)**.
    - Updated promoted `c5` in `wiki/conjectures.md` with all 5 comparators (`dsh`, `pi`, `freehand`,
      `hermes`, `jaz`) across 234 live runs; added lesson to `wiki/learnings.md` (`156/160`).
  - **Proved:** `uv run python -m ci gates` **13/13 green**, `--prove` **13/13 rejected**, `57/57`
    behaviour tests passing. Local rounds 32–34 changes remain uncommitted pending mat's approval.

## next

1. **Commit and push rounds 32–34 when mat approves.** All `c1`/`c2`/`c4`/`c5` conjectures are now
   promoted with hard empirical proof; state the next falsifiable bet in `wiki/conjectures.md`
   before the next expansion wave.
