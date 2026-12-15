# now

What is true today; rewritten every round.

## state

- 2026-12-15 (round 47, phase: compress): **round 46 committed and pushed (`cef1e8e`), live
  progress streaming for running evals, R6-J re-opened as a frozen-rubric spec**.
  - **Observability:** `ProgressHook` (`hooks/base.py`) emits one compact JSON line per
    `MODEL_EXIT` (`run_id, depth, turn, input/cached/output tokens, usd, elapsed_s`);
    `phi run --progress` → stderr, `--progress-file <path>` → append-only file. Harbor adapter runs
    with `--progress-file /logs/agent/phi_progress.jsonl` and `_poll_progress` mirrors it to
    `logs/phi_progress.jsonl` every 60 s while the trial runs. Wheel rebuilt at
    `/tmp/phi_wheel/phi-0.1.0-py3-none-any.whl`.
  - **Round 46 shipped:** price sheet as code (`Prices`, `ModelInfo.prices`, `prices_for`),
    `BudgetPool(max_usd)` + `phi run --max-usd`, error-tracking JSON payload
    (`{"result","error","usage","cost_usd","trace"}`), adapter `max_turns=200 / timeout=300 /
    max_usd`.
  - **Slice 1** (`/tmp/htask/tb-slice1/phi-tb-slice1`, 5 tasks, `-n 5`, `max_turns=200`,
    `max_usd=1.0`): `gsea-proteomics` → 0.0 (11/16 checks, $0.0346, `error ""` — real wrong answer);
    `fp8-rmsnorm-gemm` → infra error (H100 GPU absent under rootless Docker);
    `formal-crypto`, `vf2-speedup-networkx`, `vllm-deepseek-streaming` still running (~1 h) at close.
  - **R6-J kept:** `wiki/benchmarks/r6-j-fold.md` — 4 open-ended tasks from mat's real work, frozen
    5-criterion 0–4 rubric per task, judge outside the arms (`gemini-4-neon-xhigh` via `agy-cli`),
    blind to the harness, hand-scored agreement on 2 prompts, no cost comparison unless the band
    splits. Written; not run.
  - **Proved:** `uv run python -m ci gates` **13/13 green**, `--prove` **13/13 rejected**,
    `uv run pytest` **61/61**; `domain.md` re-rendered (`ProgressHook`).

## next

1. Collect the three remaining slice-1 trials when they finish; count GPU/infra errors separately.
2. Build the 4 R6-J tasks + frozen rubrics and run `phi` first; comparators only after the judge
   agrees with the hand-scored sample.
3. `c10`: a 5-task slice is not a row — widen to 20–30 tasks with the same knobs.
