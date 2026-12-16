# eval design — how to escape the saturation trap

Round 3 (build-from-scratch) and Round 4 (planted one-line defects) both saturated: every harness
passed everything. mat's question is the right one — **the eval, not the harnesses, is what is
being measured now.** This page records what the two folds proved about eval design and the three
ways forward mat named.

## what saturation cost us

| fold | design | outcome |
|---|---|---|
| R2-B | 10 unseen build tasks | 10/10 all arms — `phi` leanest (`248k` vs `hermes` `2.36M`) |
| R3 | 10 new unseen build tasks | 10/10 all arms — `phi` fewest turns (38), `pi` cheapest USD |
| R4 | 8 one-line planted defects + 2 controls | 8/8 caught + 2/2 controls clean for **all five** |

So accuracy is pinned at the ceiling while cost still separates arms by 4–11×. Catching a
one-line deviation in a 20–40 line module is well inside DeepSeek-V4.1-Flash's ability — the
*defect* was easy, even though the *task shape* was new.

## what a discriminating eval needs

1. **Compositional defects** — the bug must be reachable only through the interaction of two
   functions (e.g. a cache whose key is normalised in `put` but not in `get`, so every single
   function is correct in isolation and only the pair is wrong). A reader that checks one function
   at a time passes; only someone who reasons about the pair finds it.
2. **Module size beyond one screen** — 120–200 LOC, with the defect three calls deep, so a
   full-file read is not enough and the harness has to *search* (this also exercises `phi`'s
   observation pruning and `pi`/`freehand` tool loops differently).
3. **Multiple coupled specs** — two files whose contracts constrain each other (a parser + its
   serializer with a round-trip invariant). Breaks the "read one file, spot the odd line" strategy.
4. **Real use-case rubrics** — mat's wider activity does not have ground truth. An **LLM-as-a-judge**
   rubric on a real deliverable (memo quality, plan quality, refactor judgement) scored by a
   *fixed* judge model outside the harness under test, with the rubric frozen before the runs.
   This is the alternative mat named and the only one that covers the open-ended half of the work.

## the three paths mat named, judged against what we measured

| path | verdict | why |
|---|---|---|
| harder **public code datasets** | **measured 2026-12-14 — not saturated, but they rank the model, not the harness** | Terminal-Bench 4.1 splits 71.2%→0% (72 rows) and OpenRouter's τ²-Bench Airline 80%→12% (142 rows), so the accuracy band is far from perfect; but on TB 4.1 **no model appears under two different agents** (each row is `model + its vendor CLI`) and OpenRouter runs its own fixed tool loop — public boards cannot separate harnesses. Freehand had to run the harness-vs-harness comparison itself through **Harbor** (`harbor run -p tasks/<task> -a <our-agent> -m <model>`), which is the bridge: public task set + pluggable agent. See `wiki/benchmarks/public-benchmarks.md` |
| **synthetic dataset / LLM-as-a-judge** | promising | the judge is the new risk: freeze the rubric, use a family *outside* the arms, and report agreement on a hand-scored subset. Doable next round on mat's open-ended work (memo, plan, refactor) |
| **self-supervised planted defects** | promising but must be compositional | R4 proved the mechanics work (clean fold, tight verifier, controls catch false positives) and that *one-line* plants are too easy. R5 should plant **compositional** defects in 120–200 line modules |

## the trap to avoid

A fold can be made hard by being ambiguous rather than by being deep, and that measures noise. The
guard is the one the fold already has: every task ships a **deterministic hidden check** so
"hard" never means "subjective" outside the explicit LLM-judge class. For the LLM-judge class the
guard is a frozen rubric plus a sampled human-scored subset to report the judge's agreement.

## concrete next fold (frozen shapes, not yet built)

- **R5 (deterministic, compositional):** 6 tasks — 2 defects that only appear across a `put`/`get`
  key-normalisation pair, 2 in a parser/serializer round-trip, 2 in a concurrency/timing seam
  (injectable clock) — each module 120–200 LOC, plus 2 clean controls.
- **R5-J (LLM-judge):** 6 open-ended prompts drawn from mat's real work (memo, plan, refactor,
  benchmark analysis), scored by a frozen rubric with a model outside the arms, reported with a
  hand-scored agreement on 2 prompts.

## calibrated decision judges (`gemini-decide`, 2026-12-16)

For open-ended rubric folds (`R6-J`, `R8-J`, and future `R*-J` suites), Google's Decisions API
models (`gemini-decision-1`, `gemini-decision-2` — *gemini-decide*) directly score categorical
rubric scales and numerical dimensions with calibrated probabilities and low latency instead of
long-form generative judge prose. Currently unavailable via OpenRouter or `agy` CLI (and
`GEMINI_API_KEY` is unset locally); worth wiring into the blind judge harness once API access is
configured so every rubric dimension gets a calibrated probability distribution alongside hard-gate
checks.
