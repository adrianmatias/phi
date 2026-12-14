# conjectures

Deutsch's move (`foundation.md` §lenses): knowledge grows by conjecture and refutation, not by
accumulating notes. Each row is a hard-to-vary claim that could be wrong and names what would show
it wrong. State, criticise, test, then promote or destroy; a conjecture that never moves is a
belief phi pays for.

## open

| id | conjecture | refuted if | status |
|---|---|---|---|
| — | *(no open conjectures — state a new falsifiable bet before expanding)* | — | — |

## promoted

| id | conjecture | evidence |
|---|---|---|
| c1 | **a subprocess `code.InteractiveInterpreter` REPL with JSON-line recursive callbacks gives jaz-style code-mode expressivity with zero `eval`/`exec` in host code** | survived 36 real daily sessions + 40 live Dev/OOF runs (including parallel `swarm` on both HTTP and CLI backends); `0.04 ms` median empty turn, fd 0/1/2 isolated, and `6.1 KB` / `178 ms` total across 60 turns of 4 KB stdout after $O(1)$ incremental transcript IPC (`-99.9%` vs `7.1 MB`) (2026-12-14) |
| c2 | **a single `Backend` protocol cleanly unifies direct HTTP APIs and official headless CLIs (`agy`, `gemini`, `claude`, `codex`)** | warm `stream-json` sessions in `CliBackend` passed `10/10` live Dev+OOF tasks (`0.0%` error turns, `-39.4%` OOF uncached tokens) and a live 3-turn repo-anchor `TuiApp` run on `agy-cli:gemini-4-hydrogen-high` (`15.23s` total including `pytest`, `85.1%` turn-2 / `82.9%` last-turn cache hit, `0` errors) (2026-12-14) |
| c4 | **an invariant static workspace-anchor prefix (`WorkspaceContext`) plus strictly append-only `SessionRecord.messages` pushes steady-state DeepSeek KV-cache hit rates from ~43–85% into the 95–99% range across turns, follow-up prompts, resumes, and delegations** | live DeepSeek V4 Flash sessions recorded `98%` overall cache hit (`log/ext.md:319`, 6.6M tok) and `97%` cache hit by turn 3 (`log/ext.md:333`) (2026-12-09) |

| c5 | **on held-out tasks matching mat's daily work (apps, DS, ML, agentic dev, applied SWE), `phi` matches or beats `hermes`, `pi`, `dsh`, `freehand`, and `jaz` on accuracy at lower cost and competitive wall-clock time** | **234 live runs across 2 unseen OOF folds & all 5 comparators** (`wiki/benchmarks/2026-12-14-oof-benchmark.md`): Round 1 (15 OOF tasks, `DeepSeek-V4.1-Flash-1214` @ `high`): `phi` `15/15` (`100%`, 0 crashes), fewest turns (`80`), lowest total tokens (`843k`: `-69%` vs `dsh` `2.71M`, `-54%` vs `freehand`, `-79%` vs `hermes`), `$0.1494` (`0.91× dsh`, `0.90× freehand`, `0.76× hermes`, `1.00×` 5-comparator median), `34.4s` median (`0.67×` median). Round 2 unseen 10-task fold (`phi` v2 after Stage-1 learnings): `10/10` (`100%`, 0 crashes), `248k` tok (`5.1×` leaner than `dsh`), `$0.0661` (`-28.5%` vs `dsh` `$0.0924`); and on unseen `minimax/minimax-m4` @ `low`: `5/5` (`100%`), **#1 lowest cost** `$0.0836` (`-27.5%` vs `pi`/`freehand`, `6.2×` fewer tokens) (2026-12-14) |

## destroyed

| id | conjecture | what killed it |
|---|---|---|
| c3 | **the entire `phi` kernel stays under 1,000 LOC with `pydantic` as its only runtime dependency while supporting real daily workflows** | measured 2026-12-10: `core+hooks+repl+runtime` reached 1,618 LOC (> 1,500 falsifier) and `core+hooks+repl+backends` reached 2,044 LOC (full `src/phi/` 7,558 LOC) before streaming or ACP, driven by `delegate`/`swarm`, `InterruptController`, `WorkspaceContext`, DSML recovery, and self-healing REPL; `pydantic` stayed the sole runtime dependency with zero orchestration framework |
| c6 | **preventing parallel `swarm()` fan-out onto plan-backed `CliBackend` routes (`agy-cli`, `gemini-cli`, `claude-cli`, `codex-cli`) — serializing or requiring an API backend — prevents plan-quota lockouts without hurting API swarm throughput** | director decision (2026-12-10, `log/mat.md:196`): overly defensive without measured provider abuse; keep `swarm()` unencumbered unless real plan-quota abuse occurs |

## rule

A conjecture not on this page is a vibe. Every strategic, product or architecture claim gets an id
and a falsifier in the same edit that states it. Keep the id when a row moves between sections; a
kept dream (`skills/dream`) arrives here linked from both pages. Never edit a row silently.
