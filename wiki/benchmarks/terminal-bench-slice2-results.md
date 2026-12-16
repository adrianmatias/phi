# Terminal-Bench slice 2 — phi vs pi on 10 unseen CPU tasks (2026-12-16)

Frozen fold: `wiki/benchmarks/terminal-bench-slice2-fold.md`. Raw rows: `wiki/benchmarks/terminal-bench-slice2.jsonl` (`24` rows = `10` `phi_s2_base` + `4` `phi_c13_rerun` on curl-less images + `10` `pi_s2`). Same model `deepseek/deepseek-flash`, `effort/thinking=high`, `-n 2`, `max_usd=1.0` (`phi`).

**Note on `phi` wheel vintage:** `phi_s2_base` ran the pre-`c13`/pre-`c15`/pre-`c16` wheel (before host-`uv` upload, native tool termination, `parallel_tool_calls=True`, and live `status_line`). The 4 minimal images lacking `curl` (`setup_rc=127` in `phi_s2_base`) were re-run under `phi_c13_rerun` after the host-`uv` + CA-cert upload fix (`4/4` clean `setup_rc=0`).

## Valid head-to-head results (`n = 6` tasks)

| task | `phi` reward | `phi` turns | `phi` out tok | `phi` std USD | `phi` wall | `pi` reward | `pi` out tok | `pi` std USD | `pi` wall | note |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `payments-pipeline-fix` | **1.0** | 62 | 104,773 | $0.1365 | 20.7m | **1.0** | 80,155 | $0.0793 | 10.2m | both pass |
| `telecom-entity-resolution` | **1.0** | 200 | **231,293** | **$0.7181** | 31.7m | **1.0** | 318,874 | $0.9211 | 30.2m | both pass; **`phi` `-22%` cheaper** |
| `distributed-dedup` | **1.0** | 104 | 190,749 | $0.3853 | 65.3m | 0.0 | 99,082 | $0.0959 | 31.8m | **`phi` wins head-to-head** |
| `mvcc-lsm-compaction` (`c13`) | 0.0 | 19 | 37,428 | $0.0314 | 5.2m | **1.0** | 15,284 | $0.0115 | 5.6m | `phi` passed 11/15 tests (`4` flush-publication failures) |
| `ctr-optimization` | 0.0 | 143 | 193,198 | $0.4132 | 289.1m | **1.0** | 188,978 | $0.3422 | 289.7m | `pi` wins (`~4.8h` verifier/training run) |
| `session-window-debug` | 0.0 | 28 | 62,236 | $0.0593 | 7.8m | 0.0 | 77,974 | $0.0605 | 7.1m | both fail (`phi` 6/9 tests, idle watermark) |
| **Total (`n = 6` valid)** | **3/6 (50.0%)** | **556** | **819,677** | **$1.7438** | **6.99h** | **4/6 (66.7%)** | **780,347** | **$1.5105** | **6.24h** | **Fisher `p = 1.0`, cost `1.15×`, out `1.05×`** |

\*`std USD` normalizes both arms on the same `deepseek-flash` price sheet (`$0.15` uncached in / `$0.015` cached in / `$0.60` out). `pi`'s raw reported USD (`$1.8468` across all 10 trials) used `$0.30 / $0.006 / $1.20`.

## Separated Harbor verifier infra errors (`n = 4` tasks — identical across both arms)

| task | `phi_c13_rerun` | `pi_s2` | root cause |
|---|---|---|---|
| `embedding-drift-monitor` | `RewardFileNotFoundError` (`13t`, `$0.0232`) | `RewardFileNotFoundError` (`$0.0291`) | verifier rejected bind-mounted `/logs/verifier` under world-writable `/tmp` (`Invalid private path: Untrusted parent directory of /logs/verifier`) |
| `ks-solver-cpp` | `reward=0.0` (SSL pre-CA-fix) | `RewardFileNotFoundError` (`$0.0877`) | same `/tmp` untrusted parent check in verifier (`Invalid private path: Untrusted parent directory of /logs/verifier`) |
| `ontology-kg-querying` | `RewardFileNotFoundError` (`47t`, `$0.1451`) | `RewardFileNotFoundError` (`$0.1044`) | verifier produced 0-byte `test-stdout.txt` and no reward file for both arms |
| `wal-recovery-ordering` | `RewardFileNotFoundError` (`20t`, `$0.0571`) | `RewardFileNotFoundError` (`$0.0321`) | `structural_gate: worker setup failed` inside verifier for both arms |

## Statistical verdict & engineering lessons

1. **Non-saturated accuracy band confirmed (`c10` supported):** `pi` `4/6` (`66.7%`, Wilson 95% CI `[30.0%, 90.3%]`) vs pre-`c15` `phi` `3/6` (`50.0%`, Wilson 95% CI `[18.8%, 81.2%]`), two-sided Fisher exact `p = 1.0`. The `16.7 pp` (`1`-task) delta is well inside `n=6` noise (`power < 10%` for a `15 pp` effect), and neither harness dominates the other (`phi` beat `pi` on `distributed-dedup`; `pi` beat `phi` on `mvcc-lsm-compaction` and `ctr-optimization`).
2. **Cost and output-token parity reached (`c11` + `c12` validated on unseen TB tasks):** total normalized cost dropped from **`2.57×`** `pi` in Slice 1 (R48) to **`1.15×`** (`$1.7438` vs `$1.5105`), and output tokens to **`1.05×`** (`820k` vs `780k`). On the hardest shared pass (`telecom-entity-resolution`), `phi` cost **`-22%` less** than `pi` (`$0.7181` vs `$0.9211`).
3. **Root cause of `RewardFileNotFoundError` diagnosed:** passing `--jobs-dir /tmp/...` placed Harbor's bind-mounted `/logs/verifier` under world-writable `/tmp` (`01777`), causing strict TB 5.0 verifiers (`embedding-drift-monitor`, `ks-solver-cpp`) to abort with `Invalid private path: Untrusted parent directory of /logs/verifier`. Future Harbor jobs MUST place `--jobs-dir` under a `0700` user-owned directory (e.g., `~/.cache/phi-tb/`).
4. **Next benchmark (Slice 3 multi-competitor):** run the winning post-`c15`/`c16` `phi` wheel head-to-head against **`freehand`**, **`opencode`**, **`pi`**, and **`hermes` / `mini-swe-agent`** under a `0700` jobs directory on clean CPU tasks (`ctr-optimization` excluded from short runs because its training loop alone takes ~`4.8h` per arm!).
