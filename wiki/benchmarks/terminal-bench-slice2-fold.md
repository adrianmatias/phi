# Terminal-Bench Slice 2 — frozen unseen 10-task heterogeneous fold (2026-12-15)

Frozen **before** the first run (`skills/autoresearch`: never inspect or edit tasks after launch).
Zero overlap with Slice 1 (`gsea-proteomics`, `vf2-speedup-networkx`, `vllm-deepseek-streaming`,
`fp8-rmsnorm-gemm`, `formal-crypto`). Selected from `terminal-bench/terminal-bench@5` to balance
statistical power (`n=10`) and domain heterogeneity across CPU-only tasks:

| # | task | domain |
|---:|---|---|
| 1 | `terminal-bench/mvcc-lsm-compaction` | systems / storage engine |
| 2 | `terminal-bench/wal-recovery-ordering` | systems / DB crash recovery |
| 3 | `terminal-bench/distributed-dedup` | distributed systems |
| 4 | `terminal-bench/ctr-optimization` | ML / CTR optimization |
| 5 | `terminal-bench/embedding-drift-monitor` | ML monitoring / drift |
| 6 | `terminal-bench/telecom-entity-resolution` | data science / entity resolution |
| 7 | `terminal-bench/payments-pipeline-fix` | applied SWE / debugging |
| 8 | `terminal-bench/session-window-debug` | stream / window debugging |
| 9 | `terminal-bench/ks-solver-cpp` | C++ scientific solver |
| 10 | `terminal-bench/ontology-kg-querying` | knowledge graph querying |

## protocol & two-sided falsifier (`c12` Axis A)

- **Arms:** `phi` (round-52 wheel: `c11` native `python(code)` + interleaved CoT + `phi_host_python`
  + metacognitive `phi_task`/`phi_state` + child `effort=`) vs `pi` (Harbor built-in).
- **Model & budget:** `deepseek:deepseek-flash` (`deepseek/deepseek-flash` for `pi`) @ `high` effort,
  `max_turns=200`, `timeout=300`, `max_usd=1.0`/task for `phi`, `-n 2` concurrency, standardized
  pricing `$0.15 / $0.015 / $0.60` per 1M tokens.
- **Two-sided falsifier (amended via Dream `p04`, accuracy-conditioned cost):**
  - **Refuted** if `phi` trails `pi` by `> 15 pp` on valid-task pass rate OR costs `> 1.5×` `pi` on
    normalized USD at matched or lower pass rate (never penalizing verification spend that buys
    higher pass rate).
  - **Supported** if `phi` matches or beats `pi` within `≤ 15 pp` pass rate and (when tied or
    trailing) `≤ 1.5×` normalized USD on unseen tasks (zero Slice-1 tuning carryover).
- **Detached runner:** `systemd-run --user --unit=phi-tb-slice2` → `/tmp/htask/tb-slice2-{phi,pi}`,
  log `/tmp/htask/tb-slice2.log`.

## Dream links

Conjectures, not record: each joins two sourced claims.
- [[benchmarks/round-5-results]] — cost refutation clauses must be accuracy-conditioned (>1.5x USD at matched or lower pass rate) so verification spend that buys real pass rate is never mislabeled refuted ([[conjectures]] c12)
