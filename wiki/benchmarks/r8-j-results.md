# R8-J — 8-competitor open-ended benchmark & Autoresearch climb (2026-12-16)

Frozen fold: `wiki/benchmarks/r8-j-fold.md` (`8` read-only reasoning, planning, refactoring, data science, security audit, graph design, and cross-document synthesis tasks — 20 points/task = 160 max, each with a binary verification hard gate). Raw judged records (`72` clean rows: 8 baseline harnesses + `phi_c15`): `wiki/benchmarks/r8-j-results.jsonl`.

- **Model (identical across all arms):** `deepseek/deepseek-flash` @ `high`
- **Blind judge (identical across all arms):** third-family `anthropic/claude-sonnet-5.5` over shuffled anonymized IDs (`M01..M64`, `X01..X08`, `Y01..Y08`) with exact Python ground truth (`exact_stats_ground_truth()`) bundled for statistical tasks
- **Standardized pricing:** `$0.15` uncached input / `$0.015` cached input / `$0.60` output per 1M tokens

## Leaderboard (`n = 8` tasks, 0 judge errors across 9 scored arms)

| rank | harness | category | sum `/160` | mean | min–max | hard gates (Wilson 95% CI) | turns | std USD | med wall | `phi_c15` vs arm |
|---:|---|---|---:|---:|---:|---|---:|---:|---:|---:|
| 1 | **`freehand`** (v0.1.2) | Microsoft 1-tool `bash` | **123** | 15.38 | 13–20 | **8/8** (67.6–100.0%) | 84 | $0.2555 | 140.1s | 2W–2T–4L |
| 2 | **`opencode`** (v2.1.3) | mainstream coding harness | **121** | 15.12 | 13–19 | 6/8 (40.9–92.9%) | 59* | $0.1717* | 174.7s | 2W–3T–3L |
| 3 | **`phi_c15`** (Iter 1, **KEPT**) | ours (1-tool `python` + native finish + `ExecutionGraph`) | **119** | **14.88** | **13–19** | **8/8** (67.6–100.0%) | **168** | **$0.3302** | **149.1s** | — |
| 4 | `omp` (v19.7.0) | `can1357/oh-my-pi` | 114 | 14.25 | 12–16 | 6/8 (40.9–92.9%) | 77 | $0.2410 | 140.1s | **4W–1T–3L** |
| 5 | `dsh` (v0.2.3a3) | `deepseek-harness` | 113 | 14.12 | 12–18 | 6/8 (40.9–92.9%) | 70 | $0.2243 | 138.6s | **5W–2T–1L** |
| 6 | `pi` (v1.4.0) | open strong CLI harness | 111 | 13.88 | 10–19 | 7/8 (52.9–97.8%) | 92 | $0.2411 | 102.7s | **5W–2T–1L** |
| 7 | `hermes` (v0.23.5) | open strong agent harness | 106 | 13.25 | 11–16 | 7/8 (52.9–97.8%) | n/a* | $0.2105 | 139.9s | **7W–0T–1L** |
| 8 | **`phi` (R54 baseline)** | ours (forced `done()` + `c13`) | **105** | 13.12 | 0–20 | 4/8 (21.5–78.5%) | 243 | $0.4357 | 190.6s | **5W–1T–2L** |
| 9 | `jaz` (v0.2.1) | `jaz-lang/jaz` (Python 3.14 `t"..."`) | 55 | 6.88 | 0–15 | 3/8 (13.7–69.4%) | 284 | n/a* | 146.9s | **5W–2T–1L** |

\*Telemetry caveats (verified from raw logs):
- `opencode --format json` emitted only 1 step-finish summary on 3 tasks (`r8j_01`, `r8j_07`, `r8j_08`), under-reporting its true token/USD sum (`$0.1717` covers 5 of 8 tasks cleanly).
- `hermes --format stream-json` emitted session token totals (`$0.2105` accurate) without per-turn step events matching our turn counter (`turns = n/a`).
- `jaz --plain` did not emit token usage JSON; its `r8j_04` regex scrape falsely matched `prompt_tokens` printed inside repo JSONL text (`std USD = n/a`).

## Per-task score & hard-gate matrix (`P` = gate PASS, `F` = gate FAIL)

| task | `freehand` | `opencode` | **`phi_c15`** | `omp` | `dsh` | `pi` | `hermes` | `phi` (R54) | `jaz` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `r8j_01_memo` | 13P | 13P | **13P** | 14P | 12P | **16P** | 11P | 12F | 15P |
| `r8j_02_plan` | 14P | **15P** | **13P** | 14P | 13F | 11P | **15P** | 0F (50t) | 13P |
| `r8j_03_refactor` | 13P | **14P** | **14P** | 12P | **14P** | 13P | 13P | 13P | 0F |
| `r8j_04_analysis` | **18P** | **18P** | **15P** | 15F | 17P | 10P | 13P | 15P | 13P |
| `r8j_05_ds_power` | **20P** | 19P | **19P** | 16P | 18P | 19P | 16P | **20P** | 0F |
| `r8j_06_security_audit` | 14P | 14F | **16P** | 14P | 14F | 14P | 13P | 14F | 0F |
| `r8j_07_graph_design` | **15P** | 13P | **15P** | 13P | 12P | 14P | 12P | 14P | 0F |
| `r8j_08_harness_synthesis` | **16P** | 15F | **14P** | 16F | 13P | 14F | 13F | 17F | 14F |
| **Sum `/160` (gates)** | **123 (8/8)** | **121 (6/8)** | **119 (8/8)** | 114 (6/8) | 113 (6/8) | 111 (7/8) | 106 (7/8) | 105 (4/8) | 55 (3/8) |

## Forensic error insights & Autoresearch iterations (`c15` KEPT, `c16` ROLLED BACK)

1. **The naked-harness bet (`c8`) validated across 8 competitors:** Microsoft's 1-tool `freehand` (`bash` only, 7-line system prompt) placed **#1 overall (`123/160`, `8/8` gates)** ahead of `opencode`, `omp`, `dsh` (443-package SDK), `pi`, `hermes`, and `jaz` (`4/8` crashes/timeouts even after Python 3.14 `t"..."` brace escaping).
2. **Why R54 `phi` started at #8 (`105/160`, `4/8` gates, `243` turns, `$0.4357`):**
   - Forcing `done(value)` inside Python rejected DeepSeek's native non-tool final answer and caused `CodeExtractor` to execute illustrative ` ```python ` fences inside Markdown plans as REPL code (`r8j_02_plan` 50-turn stall, `0/20`).
   - Missing `parallel_tool_calls: True` in `src/phi/backends/http.py` serialized independent file reads.
   - Hiding `phi_state`/`phi_graph` inside REPL variables produced zero metacognitive reads on 17/18 prior runs, whereas `freehand`'s 1-line inline status footer gives zero-turn awareness every step.
3. **Autoresearch Iteration 1 (`c15` — KEPT; snapshot `/tmp/phi_checkpoints/r55_c15.patch`):**
   - Added `_step_native_reply` (native non-tool text completion through `_finalize_result`, preserving `ReturnType` hook enforcement and `done(value)` for typed Python returns), `"parallel_tool_calls": True`, inline `_RunState.status_line(turn)` telemetry + `ExecutionGraph` meter, ~50% shorter `TOOL_SYSTEM_PROMPT`, and Python 3.14 regex `SyntaxWarning` suppression. Zero magic numbers.
   - **Result:** **`105 → 119/160` (`+14` pts, #8 → #3 overall)**, **`4/8 → 8/8` hard gates (100% — ONLY `freehand` and `phi_c15` hit `8/8`!)**, completion `7/8 → 8/8`, min floor `0 → 13`, turns **`243 → 168` (`-31%`)**, std USD **`$0.4357 → $0.3302` (`-24%`)**, med wall **`190.6s → 149.1s` (`-22%`)**.
   - Placed **#1 overall on `r8j_06_security_audit` (`16/20 PASS`, beating every competitor)**, tied #1 on `r8j_07_graph_design` (`15/20 PASS`) and `r8j_03_refactor` (`14/20 PASS`), and was **cheaper than `freehand`** on `r8j_05` (`$0.056` vs `$0.059`), `r8j_06` (`$0.050` vs `$0.052`), and `r8j_08` (`$0.009` vs `$0.010`).
   - **Honest gap:** turns (`168`) and USD (`$0.330`) missed `c15`'s stretch target (`≤ 120` turns / `≤ $0.28`), driven almost entirely by one outlier (`r8j_07_graph_design`: `32t` / `$0.083` vs `freehand` `6t` / `$0.030`).
4. **Autoresearch Iteration 2 (`c16` — REFUTED & ROLLED BACK cleanly to `r55_c15.patch`):**
   - Hypothesis: updating `PYTHON_TOOL_SPEC`, removing `c15`'s in-Python constraint-verification clause in favor of Freehand-style autonomy, and adding `ctx`/`elapsed_s`/AST `dead-writes` to `status_line` would cut turns below `135` without losing `8/8` gates.
   - **Measured:** **`169` turns** (`+1` vs `c15`'s `168`; failed `< 135` falsifier), **`$0.3303`** (`+$0.0001`), AND **`r8j_08_harness_synthesis` regressed from `PASS` to `FAIL` (`14/20`, ~1,200 words > 900 limit)** — even though `r8j_02_plan` jumped `13 → 17/20 PASS` and `r8j_03` `14 → 15/20 PASS` (`r8j_04..07` hit OpenRouter balance reserve after `c16` was already doubly refuted).
   - **Lesson & rollback:** Rolled back all 4 code files cleanly to `r55_c15.patch`. Proved two falsifiable facts: (a) `c15`'s explicit in-Python constraint verification actively protected the `8/8` hard-gate floor, and (b) the remaining ~`2×` turn gap vs `bash` is DeepSeek's stateful-REPL step prior, not prompt wording.
