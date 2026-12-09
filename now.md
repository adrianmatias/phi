# now

What is true today; rewritten every round.

## state

- 2026-12-09 (round 15, phase: compressed): diagnosed and fixed all five root causes behind the
  two hung sessions in `log/ext.md:194-338`, and promoted conjecture `c4` after live proof of 97–98%
  DeepSeek KV-cache hit rates:
  - **Eliminated 64 KiB `stderr=PIPE` REPL deadlock (`phi.repl.subprocess`):** switched worker OS
    fd 2 from an unread `subprocess.PIPE` to `subprocess.DEVNULL` (Python `sys.stderr` remains
    captured in-process), stopping noisy child subprocesses from blocking forever on `write(2)`.
  - **Eliminated phantom pauses from terminal escape sequences (`phi.tui.interrupt`):**
    `InterruptWatcher` now drains multi-byte ANSI focus/scroll/arrow sequences (`\x1b[I`, `\x1b[O`,
    `\x1b[A`, `\x1b[<64;...`) instead of treating their leading `0x1b` as bare-Esc pause, and
    ignores pause requests once `STOP_TURN` or `EMERGENCY_KILL` is active.
  - **Child visibility & bounds (`phi.tui.activity`, `phi.runtime.engine`):**
    - Streamed concise indented delegated child turns (`d{depth}·t{turn}`) and `thinking d1·tN`
      live at `NORMAL` zoom so multi-turn delegations never appear hung.
    - Capped child invocations at `CHILD_MAX_TURNS = 40` (instead of inheriting 120 turns).
  - **DSML markup interception & `SYSTEM_PROMPT` clarity (`phi.runtime.engine`):**
    - Intercepted DeepSeek V4 `<｜DSML｜...>` markup cleanly before REPL execution with explicit
      Python-only steering, and documented `model='provider:model'` (or `''` to inherit).
  - **Bottom flight-panel wrap guard (`phi.tui.panel`):** clipped bar width to `cols - 1` so VT100
    right-margin auto-wrap never duplicates row `H`.
  - **Conjecture `c4` promoted (`wiki/conjectures.md`):** live DeepSeek runs hit **98% overall**
    (`log/ext.md:319`) and **97% by turn 3** (`log/ext.md:333`).
  - **Learnings (`wiki/learnings.md`):** recorded unread `stderr=PIPE` deadlock and raw `0x1b`
    escape-drain failure classes.
- Proved: 43/43 behaviour tests passing (including 200 KiB child fd-2 write regression, live PTY
  focus/scroll/arrow drain test, and DSML recovery), `uv run python -m ci gates` 13/13 green.
- Open conjectures in `wiki/conjectures.md`: `c1`, `c2`, `c3` (`c4` promoted).

## next

1. Re-run the multi-repo `ini` / `sys` tasks in `phi tui` to verify zero hangs on window focus
   switches, noisy subprocesses, and multi-turn delegations.
