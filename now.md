# now

What is true today; rewritten every round.

## state

- 2026-12-15 (round 45, phase: compress): **built the Harbor `phi` adapter and ran the first
  Terminal-Bench 4.1 task** — the `c10` path is end to end.
  - **Commit + push of rounds 32–44 done** (checkpoint 1 as asked): 4 commits (`038fade` runtime/TUI
    fixes, `7857bc4` agy effort slug + MiniMax demotion, `fc74ee2` autoresearch skill + folds R3–R7 +
    cost anatomy + public-benchmark survey + harness-decay, `b7d8dc8` anchors/logs/ledger), pushed
    to `origin/main` with the pre-push hook green (13/13).
  - **`PhiAgent` Harbor adapter** (`skills/autoresearch/scripts/phi_harbor_agent.py`): `BaseAgent`
    subclass with `options_model` (backend, api_key_name, api_key, effort, max_turns, timeout).
    `setup()` installs `uv` + a locally built `phi` wheel uploaded into the container (a
    `git+https://…` install fails there — no git credentials); `run()` executes `phi run --json`
    and copies the trace usage into `AgentContext`.
  - **End to end proved**: local smoke task `hello` → **reward 1.0**, tokens captured
    (`482 in / 256 cached / 194 out`). First real TB 4.1 task **`vllm-deepseek-streaming`** →
    **reward 0.0 with `phi error: invocation exceeded max_turns=60 without calling done(value)`** —
    a turn-budget exhaustion on a repo-scale debugging task, not a crash and not a wrong answer.
    Next knob: `--ak max_turns=120|200`, `--timeout 300`, then a 5-task slice.
  - **Docs:** `wiki/benchmarks/terminal-bench.md` (adapter, smoke task, first TB run, what `c10`
    still needs), `public-benchmarks.md` + benchmark page linked, `c10` updated (open, now testable).
  - **Proved:** `uv run python -m ci gates` **13/13 green**, `--prove` **13/13 rejected**,
    `uv run pytest` **58/58 passing**.

## next

1. Commit and push round 45 when mat approves (adapter, terminal-bench page, `c10`, now/agt).
2. Raise the turn budget (`--ak max_turns=200`) and run a **5-task Terminal-Bench slice** — the
   first public, non-saturated `phi` row (`c10`).
3. R6-J stays the path for mat's ground-truth-free work.
