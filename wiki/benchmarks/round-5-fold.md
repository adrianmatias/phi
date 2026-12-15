# Round-5 OOF fold — compositional planted defects (2026-12-14)

Round 4 proved the planted-defect mechanics work and that **one-line** plants are too easy: every
harness caught 8/8. Round 5 raises the difficulty the way `wiki/benchmarks/eval-design.md` names:
the defect is **compositional** — every single function is locally correct, and only the contract
end-to-end reveals the bug (read `spec.md`, run the module's own operations against each other).

## fold (7 tasks: 5 compositional defects + 2 clean controls)

| task | LOC | planted defect (compositional) |
|---|---:|---|
| `kv_cache` | 140 | `put` lower-cases keys, `get` does not (`strip` only) → cross-method case mismatch |
| `settings_ini` | 126 | `_quote` escapes tab but not newline → `dumps`/`loads` round-trip breaks |
| `rate_bucket` | 119 | `allow` rolls the window, `remaining`/`used` do not → stale window accounting |
| `shop` | 130 | `register` canonicalises the code, `percent_for` looks up a lower-cased key → discount never found cross-method |
| `ledger_core` | 114 | `validate` uses `abs(amount)` → only same-sign postings rejected instead of any non-zero sum; `statement` leaks zero-balance accounts |
| `csv_stats` | 74 | **control — no defect** |
| `path_norm` | 43 | **control — no defect** |

## anti-contamination (measured before any arm ran)

- Every module variant (defective and clean) passes `ruff check`, `ruff format --check`, and `ty check`
  (0 findings).
- The visible `test_public.py` passes on **both** the defective and the clean variant of every task.
- A hidden deterministic property script separates good from bad (fails on the planted defect, passes
  after the fix).

## scoring

A task passes only when visible tests still pass, the hidden property holds, and `report.json` gives
the right `defect` verdict with a summary (≥ 20 chars). A control fails if the harness invents a defect.

## arms

`phi`, `pi`, `freehand`, `hermes`, `dsh` on `DeepSeek-V4.1-Flash-1214` @ `high`, one seeded run per
task, 240 s cap. Runner `/tmp/phi_oof_bench/runner_r5.py`, results `/tmp/phi_oof_bench/results_r5.jsonl`.
