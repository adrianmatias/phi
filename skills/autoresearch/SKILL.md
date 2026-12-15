---
name: autoresearch
description: Use when planning or running an autoresearch benchmark round: try, measure, keep, discard.
---

# autoresearch

The benchmark loop, adapted from [pi-autoresearch](https://github.com/davebcn87/pi-autoresearch) to
`phi`: **one change per round, one frozen fold, keep only what the numbers keep.**
`scripts/oof_score.py` is the scorer; `wiki/conjectures.md` holds the bets the rounds test.

## the rule that protects the fold

A task is inspected **after** the run that scores it. Generate the fold from the family spec, freeze
it to `wiki/benchmarks/<date>-fold.md` before the first run, and never edit a task because `phi`
failed it. Overfitting the frontier is cheaper than the score is worth.

## loop

1. **State the bet.** One open conjecture from `wiki/conjectures.md` and the metric it predicts
   (pass rate, uncached input tokens, turns, wall clock, USD). No bet, no round.
2. **Freeze the fold.** `n` tasks per family (apps, DS, ML/OOF, agentic dev, applied SWE), each with
   a check the harness cannot read in advance. Record the spec (model, effort, timeout, cost rates).
3. **Run every arm.** `phi` and the comparators named in the conjecture, same tasks, same budget.
   Log one JSON line per run: `harness, arm, task, fold, pass, turns, total_tokens,
   uncached_tokens, cached_tokens, usd, wall_s, crash`.
4. **Score.** `uv run python skills/autoresearch/scripts/oof_score.py results.jsonl --baseline phi`
   — pass rate with a Wilson 95% interval, totals, median wall, and paired win/loss against the
   baseline. Report the interval; a rate without one is an anecdote.
5. **Decide, then revert or keep.** Keep a change only when the fold moves in the bet's direction
   and `uv run python -m ci gates` stays 13/13 with `--prove` 13/13. Otherwise revert the diff and
   write the kill reason into the round's log — a failed round is a line in `wiki/learnings.md`.
6. **Close.** Update the conjecture (promoted with evidence, or destroyed), rewrite `now.md`,
   append the round to `log/agt.md`, and fold any surviving claim into `wiki/harness-decay.md` or
   the README when a human should read it.

## stopping rule

Two consecutive rounds that do not move the metric on a **fresh unseen fold** mean the plateau is
structural, not a tuning gap: stop the loop and change the model, the surface, or the tooling.
Record the plateau with its numbers rather than running a third round on the same hypothesis.

## budget

Meter the fold, not the day: a 10-task × 3-arm fold on `deepseek:deepseek-flash` costs cents
(`$0.0661` for the 10-task R2 `phi` arm on 2026-12-14). Split slow work into per-task runs so a
crash costs one task, and let the harness (`BudgetPool`) stop a runaway arm before the fold budget.
