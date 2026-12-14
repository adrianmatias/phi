# now

What is true today; rewritten every round.

## state

- 2026-12-14 (round 30, phase: compress): delivered mat's requested insight (`log/mat.md:224-226`)
  on today's round (29) and phi's current capabilities, verified against the tree (`ci gates 13/13`,
  `--prove 13/13`, `pytest 53/53`, `phi backends`, `phi auth status`, live `phi run` smoke).
  - **Today's round 29:** forensic debug + autoresearch loop over 36 mature sessions and a frozen
    unseen OOF fold (`n=6`, 19 checks). 4 Pareto-kept fixes: line-aware syntax-checked
    `CodeExtractor` + DSML history sanitization + batched-block `SYSTEM_PROMPT`; warm `stream-json`
    CLI sessions (accurate cache accounting, transient HTTP retry, per-thread `cancel()`);
    $O(1)$ incremental REPL transcript IPC (`7,120.8 KB → 6.1 KB` over 60 turns); bounded TUI
    error/title hygiene. Tier A replay `3/14 → 14/14`; OOF `19/19` pass, `0.0%` error turns,
    uncached tokens `-27.8%` (deepseek-flash) / `-39.4%` (agy-cli), cache `42.0% → 60.8%` /
    `0.0% → 34.1%`; live `TuiApp` `c2` proof on `agy-cli:gemini-4-hydrogen-high` in `15.23s`
    (`85.1%` turn-2 cache, `0` errors); cross-family critic 2 accepted / 3 rejected; promoted
    `c1` + `c2` (only `c5` open).
  - **Capabilities snapshot:** `src/phi/` 8,233 LOC (kernel `core+hooks+repl+runtime` 1,801;
    backends 1,477; cli 345; TUI 4,504); 9 registered backends — 7 ready here (`deepseek`,
    `openrouter`, `agy-cli`, `gemini-cli`, `claude-cli`, `codex-cli`, `local`), `gemini-api` and
    `openai` `<unset>`; 21 slash commands + live hotkeys (pause/steer/stop/kill, `Ctrl+T`
    delegation inspector, `Ctrl+O` zoom, Markdown render); enriched sessions (`title`, `pwd`,
    `branch`, `status`, `files_touched`, `stats`, `delegations`), 39 stored (`22` with content);
    `tests/` 2,996 LOC / 53 passing; `wiki/learnings.md` 145/160; README 234 LOC.
  - **Honest caveats:** OOF `n=6` is a generalization signal, not statistical proof (deepseek OOF
    total wall `69.1s → 107.9s` on two long-thinking turns while median fell `9.7s → 8.1s`);
    rounds 25–29 remain uncommitted (34 files, `+1,958/-457`); `c5` comparator benchmark not run.

## next

1. **Commit/push rounds 25–29 when mat approves, then execute the `c5` held-out harness benchmark:**
   assemble ≥ 15 held-out tasks (≥ 3 each: apps, DS, ML, agentic dev, applied SWE — never tuned on
   `phi`/`ini`) comparing `phi` against `hermes`, `pi`, `dsh`, `freehand`, and `jaz` on pass rate
   (with spread), cost (uncached + total tokens), and wall-clock time.
