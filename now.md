# now

What is true today; rewritten every round.

## state

- 2026-12-09 (round 16, phase: compressed): committed and pushed verified baseline (`54fe1b0`),
  executed a zero-behaviour-change consolidation sweep (`fa21b35`), improved plain-`phi` TUI
  ergonomics, and rewrote `README.md` around daily plain `phi` usage:
  - **Consolidation (`fa21b35`, `-42` net lines):**
    - Added `Usage.sum()` (`phi.core.models`) and `BackendRegistry.canonical_spec()`
      (`phi.backends.registry`), removing repeated aggregation and `provider:model` formatting in
      `runtime.engine`, `tui.app`, `tui.commands`, and `backends.registry`.
    - Unified `_RunState.event()` and `Runtime._run_parallel()` (`phi.runtime.engine`) across
      REPL child swarm callbacks and `Runtime.run_swarm()`.
    - Single-sourced slash command aliases in `CommandSpec.aliases` / `COMMAND_ALIASES`,
      consolidated 6 session update/save paths into `CommandRouter._save_update()`, and unified
      `_select` / `_switch_model` (`phi.tui.commands`).
    - Consolidated `WorkspaceProbe.format_label()` (`phi.tui.session`), `KeyReader.tty_fd()`
      (`phi.tui.terminal` + `interrupt`), and `TuiRenderer.session_row()` (`phi.tui.render` +
      `commands`), and cleaned a stray table separator in `wiki/conjectures.md`.
  - **Plain `phi` ergonomics & user guides (`phi.cli.main`, `phi.tui.render`, `README.md`):**
    - Top-level `phi` now directly accepts TUI flags (`phi -l`, `phi --last`, `phi --session ...`,
      `phi --backend ...`, `phi --effort ...`, `--max-turns`, `--max-depth`, `--timeout`) without
      requiring the `tui` subcommand (`phi tui ...` remains backwards-compatible).
    - Updated the compact TUI launch banner (`TuiRenderer.banner`) to include `/trace`, `/zoom`,
      and `Ctrl+O zoom`.
    - Rewrote `README.md` as a concise, complete user guide centered on plain `phi` TUI usage
      (install on `PATH`, auth, pinned `FlightPanel`, full slash-command and hotkey reference
      tables, KV-cache & session persistence, non-interactive CLI, Python SDK, and CI gates).
- Proved: 44/44 behaviour tests passing, `uv run python -m ci gates` 13/13 green, pushed to
  `origin/main` through `.githooks/pre-push`.
- Open conjectures in `wiki/conjectures.md`: `c1`, `c2`, `c3` (`c4` promoted).

## next

1. Run daily tasks via plain `phi` / `phi -l` across active repos to stress-test `c1` (isolated REPL
   stability/latency) and `c2` (CLI plan-bridge ergonomics) and collect real evidence to promote or
   refute them.
