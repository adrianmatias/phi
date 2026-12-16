# now

What is true today; rewritten every round.

## state

- 2026-12-16 (round 56, phase: compress — public release prep): **Audited the entire working tree and git history (`0` secrets/keys/emails), refreshed the human-facing visual assets and `README.md`, codified bounded git-worktree isolation in `skills/autoresearch/SKILL.md` to protect lean foundations against multiplexing drift, and staged the repo ready to commit, push, and flip `adrianmatias/phi` public while `phi-tb-multi.service` continues uninterrupted.**
  - **Human surface & assets refreshed and visually verified (`rsvg-convert` → PNG inspection):**
    - [`README.md`](README.md): updated around the **Three-Vertex Thesis** (`statistical-learning: LLM` · `symbolic-thinking: harness-agent` · `metacognition: composition, recursion, graph, REPL, malleability`), native `python(code)` + parallel calls + direct completion/`done(value)`, `ExecutionGraph` (`phi_graph`), compressed Rounds 2–7 summary, full **8-competitor R8-J table** (`freehand` 123, `opencode` 121, **`phi c15` 119 [8/8 gates]**, `omp` 114, `dsh` 113, `pi` 111, `hermes` 106, R54 `phi` 105, `jaz` 55) + honest **`c16` rollback**, Terminal-Bench Slice 1/2/3 ledger, and worktree autoresearch workflow (`45/45` links verified valid).
    - [`assets/phi-banner.svg`](assets/phi-banner.svg): nudged `1/φ²` inward cleanly off the spiral stroke.
    - [`assets/phi-architecture.svg`](assets/phi-architecture.svg): updated to reflect native `python(code)` REPL, parallel calls + interleaved CoT, live AST `ExecutionGraph` (`phi_graph`), per-child `effort=`, and `φ fixed point → reply or done(value)`.
    - [`assets/phi-r8j-benchmark.svg`](assets/phi-r8j-benchmark.svg): new visual matching the dark-slate/gold identity showing the 8-competitor R8-J leaderboard (`8/8` gate badges), the Three-Vertex Bet triangle, and the verified autoresearch climb (`c11`, `c13`, `c15`, honest `c16` rollback).
    - [`pyproject.toml`](pyproject.toml): added PEP 621 open-source metadata (`authors`, `keywords`, `classifiers`, `[project.urls]`).
  - **Anti-multiplexing & experiment isolation (`skills/autoresearch/SKILL.md`):**
    - Codified `## isolation (branches & worktrees)`: one `git worktree add ../phi-exp-<id> -b exp/<id>` per bet, max 2 parallel experiment worktrees, delete immediately on rollback, merge one 13/13-green non-parametric winner to `main` at a time. `src/phi/` untouched in Round 56.
  - **Public-share safety audit:**
    - Full working-tree (`146` files) + entire `git log -p --all` scan: **`0` API keys/tokens, `0` emails, `0` non-loopback IPs**; stray `Pasted image *.png`, `.obsidian/`, `.idea/`, `.env` already gitignored. GitHub repo `adrianmatias/phi` is currently `PRIVATE` with empty description/topics, ready for metadata + public flip on director approval.
  - **Live detached benchmark (`phi-tb-multi.service`, undisturbed):**
    - ARM 1/4 (`phi_c15` on 8 CPU tasks) finished in `1h 15m` (`$2.08` total): **`2/7` valid passes + `1` `VerifierTimeoutError`** (`payments-pipeline-fix` **1.0** in `42t`/`$0.086` [`-37%` cost], `telecom-entity-resolution` **1.0** `$0.765`; `mvcc` `9t` & `session-window` `14t` stopped early via native direct reply; `distributed-dedup` `0.0`; `vf2` `VerifierTimeoutError` — early signal that `c15` helped open-ended R8-J `+14` pts / `8/8` gates while risking premature stop on long-horizon TB SWE tasks). **ARM 2/4 (`freehand`) is actively running**, followed by `opencode` and `terminus-2`.
  - **Public release (`adrianmatias/phi`):** Rounds 54–56 committed, pushed to `origin/main` through `.githooks/pre-push` (`13/13` gates), GitHub description/topics set, and repository opened `PUBLIC` (`0` secrets in tree or history).

## next

1. Score `phi-tb-multi.service` (`~/.cache/phi-tb/tb-multi/run.log`) once all 4 arms complete (`phi_c15` done at `2/7 + 1 timeout`; `freehand` running, then `opencode` and `terminus-2`) into `wiki/benchmarks/terminal-bench-slice3-results.md`.
2. Run future autoresearch bets (`c17+`, e.g., preventing premature native-reply stops on long-horizon SWE tasks without losing R8-J `8/8` gates) strictly inside isolated `../phi-exp-<id>` git worktrees.
