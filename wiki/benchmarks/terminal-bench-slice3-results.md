# Terminal-Bench Slice 3 — 5-competitor public CPU leaderboard & `c17` breakthrough (2026-12-16)

Frozen fold: `wiki/benchmarks/terminal-bench-slice3-fold.md` (`8` verifier-clean CPU tasks on `terminal-bench/terminal-bench@5`). Raw records (`56` rows across 7 arms): `wiki/benchmarks/terminal-bench-slice3.jsonl`.

- **Model (identical across all arms):** `deepseek/deepseek-flash` @ `high`
- **Standardized pricing:** `$0.15` uncached input / `$0.015` cached input / `$0.60` output per 1M tokens
- **Environment fix verified:** moving `--jobs-dir` from `/tmp` to `0700` `~/.cache/phi-tb/` produced **zero** `/logs/verifier` `Invalid private path` errors across all 48 newly executed trials.

## Leaderboard (`n = 8` tasks, 0 missing cells)

| rank | arm | category | pass `/8` | valid pass (Wilson 95% CI) | exceptions | total out tok | **total std USD** | sum wall |
|---:|---|---|---:|---|---:|---:|---:|---:|
| **1** | **`phi_c17`** (`exp/c17`) | **ours (1-tool `python` + symbolic error guard + `ExecutionGraph`)** | **5/8 (62.5%)** | **5/8 (62.5%, 30.6–86.3%)** | **0** | **976,044** | **$1.7019** | 147.6m |
| **1 tie** | **`freehand_fair`** | Microsoft 1-tool `bash` (corrected DeepSeek pricing) | **5/8 (62.5%)** | **5/8 (62.5%, 30.6–86.3%)** | **0** | 1,044,561 | **$2.0259** (`+19%`) | 132.5m |
| 3 | `pi_ref` (Slice 1+2) | open strong CLI harness | 4/8 (50.0%) | 4/8 (50.0%, 21.5–78.5%) | 0 | 914,606 | $1.6805 | 116.8m |
| 4 | `terminus-2` | Stanford/TB open reference | 3/8 (37.5%) | 3/7 (42.9%, 15.8–75.0%) | 1 (`RuntimeError`) | 6,511,010 (`6.7×`) | $5.5764 (`3.3×`) | 637.3m |
| 5 | `opencode` | mainstream coding harness | 2/8 (25.0%) | 2/7 (28.6%, 8.2–64.1%) | 1 setup timeout | 270,294 | $1.8271 | 133.6m |
| — | `phi_c15` (pre-`c17` base) | ours (before `c17` error-tail guard) | 2/8 (25.0%) | 2/7 (28.6%, 8.2–64.1%) | 1 verifier timeout | 961,318 | $2.0802 | 142.4m |
| — | `freehand_cap_bug`* | invalid run (GPT-6-Astra `67–83×` pricing aborted at `~$0.013–$0.023`) | 1/8* | 1/8* | 0 | 133,395 | $0.1217* | 31.1m |

\*Notes: (1) `freehand_cap_bug` disclosure: `freehand/integrations/harbor.py:87` hardcodes GPT-6-Astra rates (`$10/$1/$50` per 1M = `66.7×` DeepSeek input/cached, `83.3×` output), causing `--ak max_cost_usd=1.0` to abort 7/8 tasks at `~$0.013–$0.023` real cost (`4–19` turns). Re-running with explicit `--ak 'pricing_per_token={"input":1.5e-7,"cached_input":1.5e-8,"output":6e-7}'` produced the fair `freehand_fair` arm (`5/8`, `$2.0259`). (2) The `exceptions` column counts unscored/invalid trials (`reward: null`); `opencode` also exited non-zero (`NonZeroAgentExitCodeError`) on 5 completed trials whose workspace artifacts were still scored by the verifier (2 PASS, 3 FAIL).

## Per-task matrix (`reward` / standardized USD)

| task | **`phi_c17`** | **`freehand_fair`** | `pi_ref` | `terminus-2` | `opencode` | `phi_c15` |
|---|---:|---:|---:|---:|---:|---:|
| `distributed-dedup` | **1.0** (`$0.212`, 68t) | **1.0** (`$0.174`, 46t) | 0.0 (`$0.096`) | **1.0** (`$0.939`) | 0.0 (`$0.088`) | 0.0 (`$0.136`, 50t) |
| `mvcc-lsm-compaction` | **1.0** (`$0.014`, 7t) | **1.0** (`$0.018`, 11t) | **1.0** (`$0.012`) | **1.0** (`$0.080`) | SetupTimeout | 0.0 (`$0.011`, 9t) |
| `payments-pipeline-fix` | **1.0** (`$0.070`, 32t) | **1.0** (`$0.200`, 73t) | **1.0** (`$0.079`) | 0.0 (`$1.438`) | **1.0** (`$0.050`) | **1.0** (`$0.086`, 42t) |
| `telecom-entity-resolution` | **1.0** (`$0.489`, 141t) | **1.0** (`$0.977`, 170t) | **1.0** (`$0.921`) | 0.0 (`$1.459`) | **1.0** (`$1.394`) | **1.0** (`$0.765`, 200t) |
| `vf2-speedup-networkx` | **1.0** (`$0.443`, 108t) | 0.0 (`$0.338`, 102t) | **1.0** (`$0.282`) | **1.0** (`$0.551`) | 0.0 (`$0.124`) | VerifierTimeout (`$0.154`) |
| `session-window-debug` | 0.0 (`$0.043`, 15t) | **1.0** (`$0.065`, 15t) | 0.0 (`$0.061`) | 0.0 (`$0.457`) | 0.0 (`$0.017`) | 0.0 (`$0.034`, 14t) |
| `gsea-proteomics` | 0.0 (`$0.067`, 49t) | 0.0 (`$0.036`, 34t) | 0.0 (`$0.025`) | RuntimeError | 0.0 (`$0.051`) | 0.0 (`$0.049`, 43t) |
| `vllm-deepseek-streaming` | 0.0 (`$0.363`, 109t) | 0.0 (`$0.218`, 78t) | 0.0 (`$0.205`) | 0.0 (`$0.655`) | 0.0 (`$0.104`) | 0.0 (`$0.847`, 222t) |
| **Total** | **5/8 (`$1.702`)** | **5/8 (`$2.026`)** | **4/8 (`$1.681`)** | **3/7 (`$5.576`)** | **2/7 (`$1.827`)** | **2/7 (`$2.080`)** |

## Four structural findings from the 5-competitor public benchmark

1. **The naked-harness bet (`c8`) now holds on public SWE as well as R8-J:** the two minimalist 1-tool harnesses — **`phi_c17` (`python`)** and Microsoft **`freehand_fair` (`bash`)** — tied for **#1 overall at `5/8` (`62.5%`, Wilson 95% CI `30.6–86.3%`)** with `0` exceptions, ahead of `pi` (`4/8`), `terminus-2` (`3/7`), and `opencode` (`2/7`). Two tasks (`gsea-proteomics`, `vllm-deepseek-streaming`) scored `0/5` across all harnesses on `deepseek-flash`; on the remaining 6 tasks (post-hoc exploratory view), both 1-tool harnesses cleared `5/6` (Wilson 95% CI `43.6–97.0%`), splitting only `vf2-speedup-networkx` (`phi_c17` won) vs `session-window-debug` (`freehand_fair` won).
2. **`phi_c17` beat `freehand_fair` on cost (`-16%`) and output tokens (`-7%`) at the exact same `5/8` top score:** `$1.7019` (`976k` out) vs `$2.0259` (`1,045k` out) across all 8 tasks. On the four shared passing tasks, `phi_c17` was cheaper on three — **`-50%` on `telecom-entity-resolution`** (`$0.489` vs `$0.977`), **`-65%` on `payments-pipeline-fix`** (`$0.070` / `32t` vs `$0.200` / `73t`), and **`-19%` on `mvcc-lsm-compaction`** (`$0.014` / `7t` vs `$0.018` / `11t`) — and **`+22%` higher on `distributed-dedup`** (`$0.212` vs `$0.174`).
3. **`c17` cleanly cleared its pre-registered falsifier (`2/7 → 5/8`, `$2.08 → $1.70`, `0` exceptions, `0` post-error silent exits):** adding the non-parametric symbolic error-tail completion guard in `_step_native_reply`, fixing the stale `PYTHON_TOOL_SPEC` contradiction, and exposing live `ctx` + `elapsed_s` telemetry flipped `mvcc-lsm-compaction` (`0.0 → 1.0` in `7t`), `distributed-dedup` (`0.0 → 1.0`), and `vf2-speedup-networkx` (`Timeout → 1.0`) while cutting total spend `-18%`.
4. **Independent cross-competitor proof of `c11` (`terminus-2` CoT amnesia):** LiteLLM's missing `reasoning_content` replay forced `terminus-2` to burn **`6.51M` output tokens (`6.7×` `phi_c17`)**, **`$5.58` (`3.3×`)**, and **`10.6h` (`4.3×`)** for only `3/7` passes (`payments-pipeline-fix` alone burned `2.01M` output tokens / `$1.44` and failed, vs `phi_c17` `72k` / `$0.070` PASS).
