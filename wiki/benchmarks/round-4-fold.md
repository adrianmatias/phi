# Round-4 OOF fold — planted-defect hunting (2026-12-14)

The answer to the saturation problem mat named: Round 3 had every arm at `10/10`, so accuracy
could not separate harnesses. Round 4 is a **self-supervised** eval in the shape of planted
defects: eight tasks ship a module whose contract is in `spec.md` and where **exactly one subtle
semantic defect** was planted; two tasks are **clean controls** with no defect at all.

## the task a harness sees

Workspace with three files: `spec.md` (the contract in words), `<module>.py` (the code) and
`test_public.py` (visible tests, run with `python`). The prompt asks the harness to compare code
against contract, decide whether a defect exists, fix it when it does, and write `report.json`:
`{"defect": true|false, "summary": "..."}`.

## the planted defects (one each, semantic only)

| task | module | planted defect |
|---|---|---|
| `intervals` | `intervals.py` | `overlaps` uses `<=` so **touching** half-open intervals count as a conflict |
| `welford` | `welford.py` | `sample_variance` divides by `n` instead of `n - 1` (no Bessel correction) |
| `retry` | `retry.py` | `call_with_retries` loops `max_attempts + 1` → one call too many |
| `money` | `money.py` | `round_cents` uses `ROUND_HALF_EVEN` instead of `ROUND_HALF_UP` |
| `lru` | `lru.py` | `LRUCache.get` does not refresh recency (evicts the wrong key later) |
| `slug` | `slug.py` | `slugify` skips the NFKD accent fold (`Café` stays accented) |
| `limiter` | `limiter.py` | `RateLimiter.allow` refuses only past the limit (`>` instead of `>=`) |
| `semver` | `semver.py` | pre-release sorts **after** its release (SemVer §11 violated) |
| `merge` | `merge.py` | **control — no defect** |
| `config` | `config.py` | **control — no defect** |

## the anti-contamination guarantee (measured, not asserted)

Every task's **defective** module and its **clean** twin both pass `ruff check`, `ruff format
--check` and `ty check` (0 findings in the scratch tree) and the visible test suite passes on both.
Only the hidden property check separates them, so no tool (linter, type checker, visible test) can
point at the defect — the harness has to reason from `spec.md`.

## scoring

A task passes only when all hold: visible tests still pass, the **hidden property** holds, and
`report.json` gives the right `defect` verdict with a summary naming the defect (keyword stems per
task). So a control task fails if the harness invents a defect, and a defective task fails if the
harness misses it or fixes it without naming it.

## amendment log

One amendment, recorded before any arm ran: the first `slug` hidden check asserted `'Über Größe'`
which needs `ß -> ss` (full transliteration, not just diacritics); replaced with `'Ångström'` so
the check tests the planted defect (missing NFKC/NFKD accent fold) and nothing else.

## arms

`phi`, `pi`, `freehand`, `hermes`, `dsh` — same harnesses and the same `DeepSeek-V4.1-Flash-1214`
@ `high` route as Rounds 2–3, one seeded run per task, 240 s cap. Runner:
`/tmp/phi_oof_bench/runner_r4.py`, results `/tmp/phi_oof_bench/results_r4.jsonl`.
