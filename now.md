# now

What is true today; rewritten every round.

## state

- 2026-12-22 (round 62, phase: compress): anchors harvested from ini — `foundation.md` `## writing`
  (**Verify before writing; write by genre**), Rule 9 back to engineering, 2026-12 roles table
  (`gemini/gemini-helium`, `gemini/gemini-4-neon`, `deepseek/deepseek-flash` at `max` as main
  critic when not author), `wiki/learnings.md` §2 verification-vs-display line. Gates 13/13;
  committed and pushed.
- 2026-12-21 (round 61, phase: compress): **TUI input/navigation fluidity fixed — `/session` and `/nav` pickers now window and scroll long lists, bracketed paste submits as one event, and the launch intro shows `phi v<version>`.**
  - **Scrollable picker (`TerminalPicker`):** bounded viewport sized to terminal rows minus the pinned `FlightPanel` rows (`PANEL_HEIGHT`), incremental cursor-follow windowing with `[start-end/total]` title, `PgUp`/`PgDn`/`Home`/`End` (plus arrows, `j`/`k`), and exact per-line clearing (no `ED0`/`ESC[J` wipe, no panel refresh per key) so the list never disappears when navigating above/below the fold.
  - **Fast paste (`KeyReader`/`LineEditor`):** bracketed paste (`\x1b[?2004h`/`l`) decoded as one `KeyEvent(PASTE)` over fd chunks and pipe streams; burst input coalesced via non-blocking pending check + pushback; pasted newlines collapse to spaces so one paste stays one prompt line; line rendering no longer clears the panel or re-flows the screen per key; long lines horizontally window around the cursor; `/session` completion caches parsed sessions keyed by directory file stamps instead of reparsing JSON per keystroke.
  - **Launch intro version:** `TuiRenderer.phi_version()` reads installed `phi` metadata (fallback `dev`) and renders `φ phi v0.1.0` in wide and narrow banners.
  - **Navigator decision:** rejected a persistent antigravity-style left panel as bloat for the near-native scrollback TUI; `/nav` + `/session` scrollable pickers cover active, delegations, and saved sessions without an alternate screen.
  - **Proof:** `uv run python -m ci domain --write`; `uv run python -m ci gates` **`13/13` green**; `--prove` **`13/13` rejected**; `uv run pytest` **`69` passed** (3 new TUI tests: real-PTY bracketed paste/burst, TuiApp paste, and 30-session viewport navigation on an 80×12 TTY).

## next

1. Next structural bet (`c18`): sanctioned CLI auth-readiness probes in `src/phi/backends/cli.py` in isolated worktree `../phi-exp-c18`.
2. Preprint `v0.2` & Zenodo DOI fold-in (`c17`/`c19` already staged in working tree paper files; needs commit/DOI decision).
3. Feed the 4 `~/pro/wit` feedback items into `~/pro/wit`.
