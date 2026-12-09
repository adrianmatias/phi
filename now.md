# now

What is true today; rewritten every round.

## state

- 2026-12-09 (round 20, phase: compressed): closed `log/mat.md:133-135` — commit, push, and the
  Gödelian footnote:
  - `phi` wrote its own README (rounds 17–19) from inside `phi`: low-friction install, the code
    thesis, and the explicit lineage (JAZ, Freehand, DHH/Omarchy, ini + sovereign decoupling).
  - `README.md` states it as an aside under its opening claim — the thesis, TUI section and lineage
    below were written by `phi` running in `phi`'s own repository: *the account it gives is always
    shorter than the account.*
- Working tree carried rounds 17–20 and is committed and pushed to `main` in this round:
  - `src/phi/cli/worker.py`: wire protocol detached onto `O_CLOEXEC` fds; OS fd 0/1/2 pointed at
    `/dev/null`, so a child command reading stdin (`wc -l`, `cat`) gets EOF instead of a 300 s hang
    and a raw `os.write(1, ...)` cannot corrupt the JSON-line wire (regression test in
    `tests/test_repl.py`).
  - `src/phi/tui/{render,activity,commands}.py`: `TuiRenderer.code_preview` skips leading
    imports/comments for turn previews; live signal/pass detection moved to anchored regexes so
    `errors.py` and prose like "turned five gates red" no longer masquerade as failures
    (regression test in `tests/test_tui.py`).
  - `assets/`: TUI walkthrough GIF and two screenshots, referenced by `README.md`.
- Proved: `uv run python -m ci gates` **13/13 green** (44/44 behaviour tests passing).
- `phi backends` on this machine: `deepseek`, `openrouter`, `local` HTTP ready; `agy-cli`,
  `gemini-cli`, `claude-cli`, `codex-cli` ready; `gemini-api`, `openai` unset.
- Open conjectures in `wiki/conjectures.md`: `c1`, `c2`, `c3` (`c4` promoted, 98% KV-cache hit).

## next

1. Daily `phi` / `phi -l` runs to test open conjectures `c1` (recursive REPL latency/serialisation)
   and `c2` (headless CLI bridges as REPL step drivers).
2. Next director prompt.
