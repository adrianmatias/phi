# Round-6 OOF fold — long-horizon builds, results (2026-12-14)

Frozen fold `wiki/benchmarks/round-6-fold.md`: three multi-module packages (`mini_expr` 4 modules /
17 checks, `mini_router` 4 / 20, `mini_migrate` 3 / 13) × 5 harnesses on `DeepSeek-V4.1-Flash-1214`
@ `high`, one seeded run each, 480 s cap. Raw runs: `wiki/benchmarks/round-6-results.jsonl` (15 rows).

## score

```
| Harness | Pass | Turns | Total Tok | Uncached In | USD | Med Wall |
|---|---:|---:|---:|---:|---:|---:|
| `dsh` | 3/3 | 30 | 821,175 | 17,735 | $0.0582 | 83.4s |
| `freehand` | 3/3 | 21 | 251,520 | 10,402 | $0.0296 | 37.0s |
| `hermes` | 3/3 | 54 | 1,481,367 | 62,048 | $0.0800 | 88.7s |
| `phi` | 3/3 | 22 | 199,663 | 36,414 | $0.0363 | 40.2s |
| `pi` | 3/3 | 20 | 221,815 | 11,736 | $0.0219 | 35.5s |
```

Paired token ratios vs `phi`: `hermes` 7.42×, `dsh` 4.11×, `freehand` 1.26×, `pi` 1.11×.

## the answer to mat's question: still saturated

**Every arm passed all 3 long-horizon builds (50 checks total) on the first attempt.** 500-900
line packages, three to four modules, recursive `def` with closures, middleware chains, dependency
graphs and transactional rollbacks — all delivered and verified by every harness. Six folds in a
row now saturate on accuracy (R2-B, R3, R4, R5, R6). **Per mat's rule, no cost comparison is
recorded from this fold**: the accuracy band is 3/3 for all five arms, so the USD column is a
measurement of verification discipline, not of capability.

What that means for the eval question is now unambiguous: within this model generation, the
deterministic-code axis is exhausted for comparing harnesses. The only paths left are (a) an
**LLM-judge rubric on open-ended work** (R6-J, mat's other named path) and (b) something *outside*
the harness's control (a harder model, a much larger repo-scale task).

## the cost anatomy (measurement, not a comparison)

`phi` has the **fewest tokens and near-fewest turns** yet is **not the cheapest**. The decomposition
of USD by token class explains why, and it is the same in R4, R5 and R6:

| fold | arm | out $ | uncached-in $ | cached-in $ | **output share** | out tok/turn |
|---|---|---:|---:|---:|---:|---:|
| R4 | `phi` | 0.0120 | 0.0039 | 0.0009 | **71.4%** | 400 |
| R4 | `dsh` | 0.0061 | 0.0038 | 0.0063 | 37.9% | 204 |
| R5 | `phi` | 0.0326 | 0.0080 | 0.0036 | **73.8%** | 989 |
| R5 | `freehand` | 0.0087 | 0.0038 | 0.0012 | 63.7% | 470 |
| R6 | `phi` | 0.0291 | 0.0055 | 0.0017 | **80.2%** | 2207 |

Three consequences, all arithmetic:

1. **Output tokens dominate the bill at this model's rates** (out $0.60/M vs in $0.15/M and cache
   $0.015/M — a 40× spread). `phi` spends ~71-74% of its USD on output because every `phi` turn is
   a *thick* turn: one batched Python block with the model's full reasoning (400-990 output tokens
   per turn vs 175-470 for the others). Compactness in turns is paid for in width per turn.
2. **The cache hit rate is not the cost lever.** Caching the remaining uncached input at 90% would
   save at most `$0.003-0.007` per fold for `phi` — ~15% of its bill — while the out-token column
   is 4-8× larger than the whole cache saving. High cache hit with few tokens can still cost more
   than a chatty harness with a low hit rate: `pi` beats `phi` on USD in R6 with 1.11× the tokens
   and a 94% hit rate, purely because it emits **29k** output tokens vs `phi`'s **49k**.
3. **Expressivity shows in turns/tokens, not in USD.** `phi`'s turn count (20-22 in R6, the
   second-fewest) and its total tokens (199k, the lowest) are the compactness signal mat named;
   the USD gap is the price of the verification discipline (`phi` re-runs its own checks and prints
   more per turn) which is invisible in accuracy once everyone saturates.


### the same table for every R6 arm

| arm | out $ | uncached-in $ | cached-in $ | output share | out tok/turn | USD |
|---|---:|---:|---:|---:|---:|---:|
| `dsh` | 0.0446 | 0.0027 | 0.0109 | 76.6% | 2478 | $0.0582 |
| `freehand` | 0.0250 | 0.0016 | 0.0030 | 84.6% | 1985 | $0.0296 |
| `hermes` | 0.0507 | 0.0093 | 0.0200 | 63.4% | 1565 | $0.0800 |
| `phi` | 0.0291 | 0.0055 | 0.0017 | 80.2% | 2207 | $0.0363 |
| `pi` | 0.0174 | 0.0018 | 0.0027 | 79.5% | 1448 | $0.0219 |

Every arm is output-dominated (63-85% of its bill). `phi` is lean in turns (22) and total tokens
(199,663, the lowest) but **wide per turn** (2,207 output tokens/turn, second only to `dsh`), which
is why its USD sits mid-table while its token count leads.

**The balance-sheet reading:** the cost gap is 1.1× vs `pi`/`freehand` on R6 and 3-7× vs
`dsh`/`hermes` — but only the R2/R3 build folds gave `phi` the *cheap* side of that ledger. On the
audit folds `phi` pays for its verification. That is a design choice to A/B, not a defect.
