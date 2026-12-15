# Round-6 OOF fold — long-horizon multi-module builds (2026-12-14)

mat's ruling after Round 5: *"at that token cost i would say we are not saturating the benchmark. we
should need longer horizon tasks to saturate. i would only trust cost comparison if the accuracy
band is less than perfect. R6 and R6-J seem both good paths. do not engage in comparison until
finding a saturating task set."*

So R6 is **three long-horizon builds**, each a whole multi-module package delivered from a written
spec and verified against **all** of its deterministic checks:

| task | deliverable | modules | checks |
|---|---|---:|---:|
| `expr` | a small expression language: lexer, recursive-descent parser, tree-walking evaluator with `def`/recursion | 4 | 17 |
| `routes` | an HTTP request router: literal + `{param}` patterns, precedence, 404/405+`Allow`, `HttpError`, query parsing, middleware chain, `json_body`/`request_id`/`require_header` | 4 | 20 |
| `mig` | a sqlite migration runner: ledger table, dependency order, cycle/unknown detection, idempotency, per-migration transaction rollback, `rollback_last`, status/pending | 3 | 13 |

Each task ships `spec.md` (numbered requirements) and `TASK.md`; the task passes only when **every**
check exits 0. The checks were validated three ways before any arm ran: (1) failing on an empty
workspace, (2) passing on reference implementations built by a child `phi` invocation
(`/tmp/r6ref_{expr,routes,mig}`), and (3) the two non-hand-written references were built with
`swarm()` and reported 20/20 and 13/13 with no unsatisfiable check.

## the rule for this fold

**No cost comparison is recorded unless the accuracy band splits.** A fold where every arm passes
is a saturation failure, and comparing cost on it (as Round 4-5 showed) measures verification
discipline, not capability. R6's job is only to answer: *does a 4-file, 17-20 requirement build
split the arms?*

Arms: `phi`, `pi`, `freehand`, `hermes`, `dsh` on `DeepSeek-V4.1-Flash-1214` @ `high`, one seeded
run per task, **480 s** cap. Runner `/tmp/phi_oof_bench/runner_r6.py`, results
`/tmp/phi_oof_bench/results_r6.jsonl`.
