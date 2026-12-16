# Terminal-Bench Slice 3 — 5-competitor CPU fold (frozen 2026-12-16)

Frozen **before** launching `phi-tb-multi.service` (`~/.cache/phi-tb/tb-multi/`).

## Purpose & protocol

Expand public, non-saturated Terminal-Bench 5.0 evaluation from a 2-arm (`phi` vs `pi`) check to a **5-competitor public leaderboard** on the exact same model (`deepseek/deepseek-flash` @ `high`) and 8 verifier-clean CPU tasks:

- **Dataset:** `terminal-bench/terminal-bench@5` (`sha256:5881c1b1c74a96f07baef00a7c869e09802704bc0dc912c870e7acccc11440da`)
- **Jobs directory:** `~/.cache/phi-tb/tb-multi/` (`chmod 700` — fixes the `/tmp` world-writable `Invalid private path` verifier rejection discovered in Slice 2)
- **Concurrency & caps:** `-n 2`, `max_turns=200`, `max_usd=1.0`/task (`phi_c15` and `freehand`), standardized cost sheet `$0.15` uncached in / `$0.015` cached in / `$0.60` out

## Frozen 8 CPU tasks (0 verifier exceptions across Slice 1 & 2)

1. `terminal-bench/mvcc-lsm-compaction`
2. `terminal-bench/session-window-debug`
3. `terminal-bench/gsea-proteomics`
4. `terminal-bench/payments-pipeline-fix`
5. `terminal-bench/vllm-deepseek-streaming`
6. `terminal-bench/vf2-speedup-networkx`
7. `terminal-bench/distributed-dedup`
8. `terminal-bench/telecom-entity-resolution`

(`ctr-optimization` is excluded from the 5-arm sweep solely because its training/verifier loop takes ~`4.8h` per arm; `embedding-drift-monitor`, `ks-solver-cpp`, `ontology-kg-querying`, and `wal-recovery-ordering` are excluded due to Slice 2 verifier errors.)

## Frozen 5 competitor arms

| arm | category | Harbor adapter | status |
|---|---|---|---|
| `phi_c15` | ours (1-tool `python` + `ExecutionGraph` + native completion) | `phi_harbor_agent:PhiAgent` (`/tmp/phi_wheel/phi-0.1.0-py3-none-any.whl`) | queued (arm 1) |
| `freehand` | Microsoft 1-tool `bash` (#1 on R8-J) | `freehand.integrations.harbor:FreehandAgent` | queued (arm 2) |
| `opencode` | mainstream coding harness (#2 on R8-J) | built-in `opencode` | queued (arm 3) |
| `terminus-2` | open Terminal-Bench reference harness | built-in `terminus-2` | queued (arm 4) |
| `pi` | open strong CLI harness | built-in `pi` | completed in Slice 1+2 (`4/8`, `$1.680` std USD) |

## Pre-registered hypothesis (`c15` public transfer)

- **Refuted** if `phi_c15` scores `< 4/8` (regressing below pre-`c15` `phi` `4/8`), trails the top competitor by `> 2` tasks, or exceeds `$2.20` total normalized USD (`phi` pre-`c15` baseline across these 8 tasks).
- **Supported** if `phi_c15` matches or improves on `4/8` (`≥ 4/8`) at lower total normalized USD (`< $2.00`) while staying competitive (`≤ 1` task behind `#1`) against `freehand`, `opencode`, `pi`, and `terminus-2`.
