# Round-5 OOF fold — compositional defects, results (2026-12-14)

Frozen fold `wiki/benchmarks/round-5-fold.md`: 7 tasks (5 compositional planted defects + 2 clean
controls, 43–140 LOC modules) × 5 harnesses on `DeepSeek-V4.1-Flash-1214` @ `high`, one seeded run
per task, 240 s cap. Raw runs: `wiki/benchmarks/round-5-results.jsonl` (35 rows).

## score

```
| Harness | Pass | Turns | Total Tok | Uncached In | USD | Med Wall |
|---|---:|---:|---:|---:|---:|---:|
| `dsh` | 7/7 | 40 | 424,946 | 27,698 | $0.0196 | 12.7s |
| `freehand` | 7/7 | 31 | 119,479 | 25,291 | $0.0137 | 7.4s |
| `hermes` | 7/7 | 74 | 856,073 | 86,384 | $0.0345 | 18.9s |
| `phi` | 7/7 | 55 | 345,736 | 53,539 | $0.0442 | 29.1s |
| `pi` | 7/7 | 41 | 322,818 | 27,055 | $0.0254 | 15.0s |
```

Paired token ratios vs `phi`: `hermes` 2.48×, `dsh` 1.23×, `pi` 0.93×, `freehand` **0.35×**.

## what happened: the fold saturated again, and the ordering flipped

1. **Every arm caught all five compositional defects and left both controls clean.** Even a defect
   that only shows across a `put`/`get` pair (or the `dumps`/`loads` round-trip) is inside
   `DeepSeek-V4.1-Flash-1214`'s reach in a 43–140 LOC module. **Five folds in a row now saturate**
   (R2-B, R3, R4, R5): the eval design, not the harness, is the binding constraint.
2. **The cost ranking inverted.** `phi` is now the **most expensive** arm in USD (`$0.0442`) and
   second-highest in total tokens — `freehand` is `0.35×` `phi`'s tokens (119k vs 346k). In Rounds
   2–3 `phi` was leanest; on the read-and-judge folds (R4, R5) it spends more, because it **writes
   and re-runs its own verification** rather than trusting the visible tests.
   - `phi`'s turn counts on the hardest tasks: `settings_ini` **15 turns / 79.9k**, `kv_cache`
     **11 / 132.4k**, `path_norm` **10 / 81.0k** (a clean control!), `shop` 7 / 25.5k.
   - `freehand` did the same tasks in 4–6 turns each; `pi` 5–7; `dsh` 5–6.
3. **Over-verification is the real finding, not a fluke.** `path_norm` had **no defect** and is
   43 lines; `phi` spent 10 turns and 68.6 s proving it correct. That is the same behaviour that
   found every defect — and it is a cost, not a quality win, when accuracy is already 7/7 for
   everybody. The lever is **verification discipline scaled to the evidence** (verify the claim,
   not every function), not fewer checks.

## what it says about the fold design

Compositional defects raised the *reasoning* bar (the model has to connect two functions) but not
the *detection* bar enough: a frontier model reads a 120-line module and its spec, then runs the
pair. To separate harnesses now, the task must be beyond one read: multi-file (a parser + its
consumer), 400+ LOC, or a *sequence* of dependent fixes. The deterministic-harness alternative is
exhausted at this scale — which is mat's point about needing `llm-as-a-judge` on the wider,
ground-truth-free work.

## next (named, not run)

- **R6-J (LLM-judge)** — the open-ended work mat actually does (memo, plan, refactor judgement,
  benchmark analysis), scored by a frozen rubric with a model *outside* the arms, with a hand-scored
  agreement sample. This is the only path that covers the half that has no ground truth.
- **R6 (multi-file deterministic)** — 3 tasks, ~400 LOC across 3 files, defect in a seam between
  modules, deterministic hidden check.

## Dream links

Conjectures, not record: each joins two sourced claims.
- [[benchmarks/terminal-bench-slice2-fold]] — cost refutation clauses must be accuracy-conditioned (>1.5x USD at matched or lower pass rate) so verification spend that buys real pass rate is never mislabeled refuted ([[conjectures]] c12)
