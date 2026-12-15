# now

What is true today; rewritten every round.

## state

- 2026-12-15 (round 46, phase: compress): **a $1 USD budget, an error-tracking JSON payload, and
  the first 5-task Terminal-Bench slice running in parallel** — the three asks of the prompt.
  - **Prices are code** (`Prices` in `core/models.py`; `ModelInfo.prices` for deepseek-flash,
    minimax-m4 and openrouter 1214; `BackendRegistry.prices_for`). `BudgetPool(max_usd, prices)`
    raises `cost budget exceeded`; `phi run --max-usd` wires it to the resolved model's prices.
  - **`phi run --json` payload** is `{"result","error","usage","cost_usd","trace"}` — a `PhiError`
    keeps the JSON with `error` filled (exit 1), so the Harbor adapter records the refusal as
    data (`context.metadata["error"]`, plus tokens and `cost_usd` in `AgentContext`).
  - **Adapter**: `max_turns` default 200 (≤400), `timeout` 300, `max_usd` kwarg. Smoke `hello` →
    reward 1.0, usage 1095/217/640, `cost_usd 0.000208`. Wheel rebuilt at
    `/tmp/phi_wheel/phi-0.1.0-py3-none-any.whl`.
  - **Slice in flight:** `/tmp/htask/tb-slice1/phi-tb-slice1` (`-l 5 -n 5`, `max_turns=200`,
    `max_usd=1.0`). `gsea-proteomics` → reward 0.0, 11/16 checks, $0.0346, `error ""` (real wrong
    answer); `fp8-rmsnorm-gemm` → infra error (H100 GPU, rootless Docker); three still running.
  - **Proved:** `uv run python -m ci gates` **13/13 green**, `--prove` **13/13 rejected**,
    `uv run pytest` **59/59**; `domain.md` re-rendered.

## next

1. Read the slice results when it finishes (`result.json` + each `*/result.json` +
   `agent/phi_debug.json`); count GPU infra errors separately from harness failures.
2. Commit and push round 46 when mat approves.
3. `c10`: one 5-task row is not a row — a 20–30 task slice with the same knobs is the next datum.
