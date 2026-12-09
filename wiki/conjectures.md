# conjectures

Deutsch's move (`foundation.md` §lenses): knowledge grows by conjecture and refutation, not by
accumulating notes. Each row is a hard-to-vary claim that could be wrong and names what would show
it wrong. State, criticise, test, then promote or destroy; a conjecture that never moves is a
belief phi pays for.

## open

| id | conjecture | refuted if | status |
|---|---|---|---|
| c1 | **a subprocess `code.InteractiveInterpreter` REPL with JSON-line recursive callbacks gives jaz-style code-mode expressivity with zero `eval`/`exec` in host code** | real multi-turn recursive tasks fail on serialisation, pipe deadlocks, or latency > 200 ms per empty turn | open (2026-12-08) |
| c2 | **a single `Backend` protocol cleanly unifies direct HTTP APIs and official headless CLIs (`agy`, `gemini`, `claude`, `codex`)** | CLI system-prompt overhead or turn latency makes headless plan bridges unusable as REPL step drivers, forcing a separate coarse-grained delegation seam | open (2026-12-08) |
| c3 | **the entire `phi` kernel stays under 1,000 LOC with `pydantic` as its only runtime dependency while supporting real daily workflows** | supporting streaming, tool bindings, or ACP requires exceeding 1,500 LOC or pulling in an orchestration framework | open (2026-12-08) |

## promoted

| id | conjecture | evidence |
|---|---|---|
| c4 | **an invariant static workspace-anchor prefix (`WorkspaceContext`) plus strictly append-only `SessionRecord.messages` pushes steady-state DeepSeek KV-cache hit rates from ~43–85% into the 95–99% range across turns, follow-up prompts, resumes, and delegations** | live DeepSeek V4 Flash sessions recorded `98%` overall cache hit (`log/ext.md:319`, 6.6M tok) and `97%` cache hit by turn 3 (`log/ext.md:333`) (2026-12-09) |
|---|---|---|

## destroyed

| id | conjecture | what killed it |
|---|---|---|

## rule

A conjecture not on this page is a vibe. Every strategic, product or architecture claim gets an id
and a falsifier in the same edit that states it. Keep the id when a row moves between sections; a
kept dream (`skills/dream`) arrives here linked from both pages. Never edit a row silently.
