# Round-3 OOF fold — results (2026-12-14)

The frozen fold (`wiki/benchmarks/round-3-fold.md`) run **before** any arm was tuned, scored by
`skills/autoresearch/scripts/oof_score.py` over `wiki/benchmarks/round-3-results.jsonl` (50 runs:
10 tasks × 5 harnesses, `DeepSeek-V4.1-Flash-1214` @ `high`, one seeded run per task, 240 s cap).

## score

```
| Harness | Pass (Wilson 95%) | Crashes | Turns | Total Tok | Uncached In | USD | Med Wall |
|---|---:|---:|---:|---:|---:|---:|---:|
| `dsh` | 10/10 (100%, [72.2-100.0%]) | 0 | 56 | 743,605 | 35,040 | 0.0442 | 9.5s |
| `freehand` | 10/10 (100%, [72.2-100.0%]) | 0 | 41 | 166,222 | 18,959 | 0.0219 | 6.1s |
| `hermes` | 10/10 (100%, [72.2-100.0%]) | 0 | 77 | 1,002,442 | 106,072 | 0.0437 | 14.9s |
| `phi` | 10/10 (100%, [72.2-100.0%]) | 0 | **38** | **91,589** | 27,988 | 0.0211 | 8.6s |
| `pi` | 10/10 (100%, [72.2-100.0%]) | 0 | 47 | 261,328 | 26,396 | 0.0167 | 7.4s |

## paired deltas

- `dsh` vs `phi` on 10 shared task(s): +0/-0 pass, token ratio 8.12x
- `freehand` vs `phi` on 10 shared task(s): +0/-0 pass, token ratio 1.81x
- `hermes` vs `phi` on 10 shared task(s): +0/-0 pass, token ratio 10.95x
- `pi` vs `phi` on 10 shared task(s): +0/-0 pass, token ratio 2.85x
```

## what it says

1. **Accuracy has hit the ceiling on this fold: every harness passed 10/10.** Round 3 therefore
   cannot discriminate on pass rate — 10 tasks at `k=1` is a coin-flip sample at 100%. The
   discriminating axis moved entirely to **cost**.
2. **`phi` is the cheapest *tokens* arm and the fewest-turn arm.** `91.6k` total tokens (38 turns)
   vs `hermes` `1.00M` (**10.95×**), `dsh` `744k` (**8.12×**), `pi` `261k` (**2.85×**),
   `freehand` `166k` (**1.81×**); `pi` is cheaper in USD (`$0.0167` vs `$0.0211`) because its
   prompts hit the 89% cache while `phi`'s tiny prompts hit 56.5%.
3. **Cache is a function of prompt size, not of the harness.** `phi`'s Round-3 runs average
   `1.7k` input tokens/turn — below the cacheable-prefix regime, so 56.5% is the arithmetic floor,
   not a regression. On a **real multi-turn TUI session** (`sessions/20261214-161831-9986.json`,
   the round-35 session) `phi` recorded **99.2% overall / 99.9% last-turn** cache hit over 30.5M
   input tokens — the 99% mat saw. The 0.75 × context-window compaction budget did not fire there.
4. **`c8` is supported on tokens, not yet tested on a newer model.** The `hermes` token handicap is
   stable (9.5× on Round-2B, 10.95× on Round-3) and nothing about the lean harness got worse as the
   tasks changed — but no newer model snapshot appeared, and 10/10 pass rates cannot separate the
   arms. `c8` stays **open**.
5. **`c9` is unexercised, not confirmed.** No session has yet reached the 0.75-window budget, so
   the compaction path was not taken; the 99.2% multi-turn session shows the *uncompacted* regime
   is healthy.

## amendments (recorded, not hidden)

- `r3_ds_02` was specified to verify against numpy; numpy is not installed in the harness venv, so
  the verifier uses exact `fractions.Fraction` arithmetic instead (same 1e-9 agreement bound).
- The four "pytest" tasks ship a plain-assert test file (`test_*.py` run with python) because pytest
  is not installed on the harness PATH; the prompts were amended to match before any arm ran.
- One verifier bug was found and fixed **after** the first `phi` run: `r3_ag_02` required the word
  "average" but `phi`'s diagnosis said "averaging" (substring mismatch). The contaminated row was
  dropped and `r3_ag_02` re-run for `phi` only; the other four harnesses ran under the fixed
  verifier. The `r3_ag_02` pass for `phi` is thus post-hoc-clean but not blind — noted, and it does
  not change the outcome (all five arms pass 10/10).
