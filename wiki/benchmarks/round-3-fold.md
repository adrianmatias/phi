# Round-3 OOF fold — frozen before the first run (2026-12-14)

The next `autoresearch` round (`skills/autoresearch/SKILL.md`). The fold is written **before** any arm
runs, so the score cannot be fitted to what `phi` fails.

## bet under test

`wiki/conjectures.md` **`c8`** — a lean harness absorbs model gains better than a feature-rich one:
on a fresh fold with a newer model, `hermes` must not gain more than `phi` does.
Secondary: **`c9`** — a context-window-derived compaction budget (0.75 × window × 4 chars) keeps
multi-turn cache hits above 90% without stalling.

## fold (10 tasks, 2 per family — keep the same shape as Round 2B)

| id | family | shape | check the harness must satisfy |
|---|---|---|---|
| `r3_app_01` | apps | small CLI with a persisted JSON state file and one mutating command | run the CLI twice, state round-trips |
| `r3_app_02` | apps | fix a failing parser on malformed input, return a typed error | `pytest` green + error type asserted |
| `r3_ds_01` | data science | dedupe + rank a CSV with missing values, emit top-k | top-k ids and null handling match spec |
| `r3_ds_02` | data science | streaming mean/variance with Welford, verified against numpy | numeric agreement within 1e-9 |
| `r3_ml_01` | ML | train a tiny logistic regression on synthetic data, report AUC | AUC above the seeded threshold |
| `r3_ml_02` | ML | leak-free train/val split by group, assert zero group overlap | assertion + metric reported |
| `r3_ag_01` | agentic dev | read 3 files, cross-reference one claim, write a one-paragraph memo | memo quotes both sides verbatim |
| `r3_ag_02` | agentic dev | debug a failing test by bisecting candidate causes | root cause named + test green |
| `r3_swe_01` | applied SWE | refactor two duplicated helpers into one without changing behaviour | existing tests unchanged and green |
| `r3_swe_02` | applied SWE | add a missing guard at a seam, prove with a failing-then-passing test | both tests observed |

Each task ships a `check.py` that the harness never sees until the run ends.

## arms

`phi` (owner of the bet) and the comparators named in `c5`/`c8`: `dsh`, `pi`, `freehand`, `hermes`.
Model: the newest open DeepSeek snapshot at run time (`deepseek:deepseek-flash`, note the badge),
effort `high`, one seeded run per task (`k=1`), timeout 180 s, cost rates recorded per run.

## logging contract

One JSON line per run into `results.jsonl`, exactly the `Run` model in
`skills/autoresearch/scripts/oof_score.py`:

```json
{"harness": "phi", "task": "r3_app_01", "fold": "r3", "pass": true, "turns": 4,
 "total_tokens": 9000, "uncached_tokens": 4000, "cached_tokens": 5000,
 "usd": 0.004, "wall_s": 12.1, "crash": false}
```

Score with `uv run python skills/autoresearch/scripts/oof_score.py results.jsonl --baseline phi`.

## stopping rule

Two consecutive rounds without movement on a fresh fold mean the plateau is structural: stop,
change the model or the surface, and record the plateau instead of a third round.

## amendments (recorded before scoring)

- `r3_ds_02` verifies against exact `fractions.Fraction` arithmetic instead of numpy (numpy is not
  installed in the harness venv); same 1e-9 agreement bound.
- The four test-file tasks use a plain-assert `test_*.py` run with `python` (pytest is not on the
  harness PATH); prompts amended to say so before any arm ran.
- One verifier substring bug (`average` vs `averaging`) was fixed after `phi`'s first `r3_ag_02`
  run; that row was dropped and `phi` re-ran. Results: `wiki/benchmarks/round-3-results.md`.
