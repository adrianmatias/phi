# now

What is true today; rewritten every round.

## state

- 2026-12-16 (round 60, phase: expand → compress): **Merged proven `c17` (`5/8` #1 tie on Terminal-Bench 5.0 at `-16%` lower cost than `freehand`, R8-J `-21%` turns `168 → 133`) + `c19` (`ExecutionGraph` `(turn, step)` acyclic DAG + `stop_reason`) onto `main`, pruned both worktrees, ran a two-pass author-blind cross-family adversarial review (`deepseek:deepseek-v4-pro` @ `high`, 68.1k reasoning tokens), adjudicated all 16 findings (14 accepted & fixed including a blocking one-shot error-guard bypass, 2 rejected with counter-evidence), upgraded `README.md` + `assets/phi-tb-benchmark.svg` + `paper/` + `CITATION.cff`, proved `13/13` CI gates + `--prove`, and pushed to public `origin/main`.**
  - **Residual DeepSeek API audit:** verified `0` lingering `phi*` systemd units, `0` Docker containers, and `0` stray Harbor/benchmark processes (`terminus-2` finished `16:03`, `phi_c17` R8-J check finished `16:17`; residual calls were mat's interactive `phi` sessions).
  - **Runtime & graph hardened (`c10`, `c17`, `c19` promoted in `wiki/conjectures.md`):**
    - `_unresolved_error_tail` scans the entire latest executed REPL turn across parallel calls and persists across repeated plain nudges until resolved (`P1-1 [blocks]`, `P1-2 [should-fix]`).
    - `ExecutionGraph` emits strictly acyclic stage-qualified edges `[src_turn, src_step, dst_turn, dst_step, sym]` (`P1-3`), enforces `kw_only=True` on `TurnNode` (`P1-7`), and records deterministic `stop_reason` on both normal and exceptional exits (`P1-4`).
    - `skills/autoresearch/scripts/phi_harbor_agent.py` fails fast with `FileNotFoundError` when an explicit `wheel_path` is missing (`P1-6`).
  - **Public repo surface upgraded:**
    - `README.md`: Linux/macOS/Windows quick install with immediate `PATH` reload and honest POSIX `termios`/WSL2 note, fixed top-level `BackendRegistry` import in the Python snippet, 5-competitor Terminal-Bench 5.0 `#1` tie (`5/8`, `$1.70` vs `freehand` `5/8` `$2.03` `-16%`) with visually inspected `assets/phi-tb-benchmark.svg`, R8-J `c17` turn drop (`243 → 168 → 133`), and open-research preprint (`paper/`) + `CITATION.cff` section.
  - **Proved:** `uv run python -m ci domain --write`, `uv run python -m ci gates` **`13/13` green**, `--prove` **`13/13` rejected**, `ruff` clean on Harbor script, `0` secrets / local paths, `AGENTS.md` `102/120`, `wiki/learnings.md` `155/160`, global `phi` reinstalled.

## next

1. Next structural bet (`c18`): sanctioned CLI auth-readiness probes in `src/phi/backends/cli.py` (in an isolated worktree `../phi-exp-c18`) so `phi_backends` stops advertising unauthenticated vendor CLIs.
2. Preprint `v0.2` & Zenodo DOI: fold the promoted 5-competitor Terminal-Bench Slice 3 `5/8` #1 tie (`c17`) and hardened `(turn, step)` DAG (`c19`) into `paper/` and mint a Zenodo DOI for `CITATION.cff`.
3. Feed the 4 `~/pro/wit` feedback items (`wit` entrypoint, BM25 `brief` fallback, demote `kind: work` in `walk`, harvest `phi` principles) into `~/pro/wit` (and optionally enable GitHub `main` branch protection on `adrianmatias/phi`).
