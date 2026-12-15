# Round-4 OOF fold — planted-defect hunting, results (2026-12-14)

Frozen fold `wiki/benchmarks/round-4-fold.md` (8 planted-defect tasks + 2 clean controls) × 5
harnesses on `DeepSeek-V4.1-Flash-1214` @ `high`, one seeded run per task, 240 s cap. Raw runs:
`wiki/benchmarks/round-4-results.jsonl` (50 rows).

## score

```
| Harness | Pass | Turns | Total Tok | Uncached In | USD | Med Wall |
|---|---:|---:|---:|---:|---:|---:|
| `dsh` | 10/10 | 50 | 454,642 | 25,102 | $0.0162 | 8.4s |
| `freehand` | 10/10 | 40 | 83,316 | 22,096 | $0.0090 | 4.2s |
| `hermes` | 10/10 | 86 | 771,273 | 104,457 | $0.0345 | 13.7s |
| `phi` | 10/10 | 50 | 108,217 | 25,764 | $0.0168 | 8.3s |
| `pi` | 10/10 | 68 | 393,802 | 33,133 | $0.0198 | 7.5s |
```

## the honest headline: still saturated

**Every arm found every planted defect and left both controls clean** — 8/8 defects caught and 2/2
controls untouched for all five harnesses. The planted-defect design works mechanically (the fold
is clean, the verifier tightens both directions: a control task fails if a harness invents a
defect) but **DeepSeek-V4.1-Flash-1214 is simply strong enough to read `spec.md` and spot a
one-line semantic deviation in a 20–40 line module.** Saturation moved from "easy tasks" to
"easy defects" — the eval, not the harness, is the limiting factor.

What did separate the arms is again **cost**:

- `freehand` is now the leanest by tokens (`83.3k`, 40 turns, `$0.0090`) — `phi`'s ratio vs
  `freehand` is **0.77×**, the first fold where `phi` spends MORE than a comparator
  (`108.2k` tokens, 50 turns, `$0.0168`).
- `phi` vs `hermes`: **7.13×** tokens (`771k`), `dsh` **4.20×** (`455k`), `pi` **3.64×** (`394k`).
- `phi`'s extra spend on this fold came from verification discipline: it wrote and ran extra
  self-checks (up to 8 turns on `lru`), and on `merge` (a control) it spent 20.2 s and 19.7k
  tokens proving the function correct.

## what the fold taught

1. **A one-line semantic plant is not enough to separate frontier harnesses.** To reach
   discrimination the defects must be *compositional* (only reachable through an interaction
   between two functions), or the task must be much larger than one screen — or the scoring must
   move to an LLM-as-a-judge rubric on open-ended work.
2. **Defect hunting also measures false positives.** Both controls passed for every arm: no
   harness invented a defect, so the prompt discipline ("there is either exactly ONE subtle defect
   or NO defect at all") held — this part of the design is validated.
3. **The cost ranking is fold-dependent.** `phi` was leanest on the Round-2/3 build-from-scratch
   folds; `freehand` was leanest on Round-4's read-and-judge fold. That is a real finding: lean
   *generation* and lean *auditing* are different capabilities, and `phi` pays more on audit
   because it verifies its own fix.

## next fold shape (named, not run)

- `R5`: composition defects across two functions of a 120–200 line module, plus one clean control
  per family; scoring stays deterministic.
- Or `R5-J`: an LLM-as-a-judge rubric on open-ended work from the real activity (mat's wider use
  cases that lack ground truth), which mat asked about as the alternative to synthetic folds.
