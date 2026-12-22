# learnings

One imperative rule per line with the evidence that bought it, grouped by the class of failure it
prevents; newest evidence folds into its section. A project appends its own; one that holds in
another project goes up to ini (`skills/harvest`). Budget 160 lines (harness gate).

## 1. Boundaries own the defects

- **Name every seam with its shape, its invariant and the gate that keeps it.** A defect reached a
  buyer twice through a boundary nobody owned (2026-09).
- **Wire every predicate through the real entry point, then test the wiring.** A key check existed
  and silently dropped the nine items it found (2026-09-21).
- **Test the check, not the clean tree.** A release needle spelled «gmail..com» was green by
  construction until it was fixed and fired on its first run.
- **Parse a ship-blocking artifact by its contract.** A hand-written check accepted five of six
  corruptions — `must_fix: "none"` iterates per character.
- **Derive the gate scope from the repository, not from a sentence.** A second package passed every
  gate for weeks because no gate looked at it (2026-11-05).
- **A gate that reads string literals reads a bare string statement as prose.** Field docstrings
  are docstrings too: 684 of them counted as product copy in Python until the rule said so
  (2026-11-18).
- **A diagram is a claim; render it from the code.** A hand-drawn package map kept two edges for
  weeks after both were gone (2026-11-11).
- **Re-price downstream thresholds when a domain constant moves.** A frozen script kept an old-era
  cutoff and silently misclassified new orders until moved into typed core code (2026-11-20).
- **External state outlives an internal switch.** Turning off an offer in the repo leaves live
  external payment links active until deactivated and verified in the external system (2026-11-20).
- **Verify vendor CLI flag grammar against the binary, not `--help` prose.** Putting `agy --print`
  ahead of `--output-format json` made `--print` swallow `--output-format` and exit 2 on first live
  run; attach `--print=<prompt>` after all other flags (2026-12-08).
- **Clip inline ANSI overlays to terminal width and bound CLI argv below `MAX_ARG_STRLEN`.** Wrapped
  suggestion/picker lines break relative `\x1b[nA` cursor-up redraws on narrow panes, and unbounded
  REPL stdout pushed `agy --print=<prompt>` past Linux's 128 KiB per-arg limit (`E2BIG`) (2026-12-09).
- **Never share wire-protocol stdio fds with untrusted child code or trigger hotkeys on raw `0x1b`.**
  An unread OS `stderr=PIPE` deadlocks at 64 KiB, an inherited OS `stdin` pipe hangs any child
  command waiting for EOF (`wc -l`, `cat`) until the 300s timeout (and raw fd 1 writes corrupt the
  protocol), and un-drained `0x1b` turns focus/scroll sequences into phantom pauses; detach wire
  pipes onto `O_CLOEXEC` fds and point OS fd 0/1/2 at `/dev/null` (2026-12-09).
- **Treat `DECSTBM` scroll-margin updates as cursor-homing, signal-unsafe, and reflow-sensitive.**
  Writing `\x1b[1;bottomr` inside `SIGWINCH` without `\x1b7…\x1b8`, leaving old panel rows unwiped
  on zoom-out, and padding reverse-video bars with `.ljust(width)` stamped repeated ghost bars
  across scrollback; defer resize in `SIGWINCH`, wipe old rows first, clamp/restore cursor inside
  synchronized output (`\x1b[?2026h/l`), serialize all TTY writes on one lock, and omit trailing
  space padding (2026-12-10).
- **Intercept model-native tool markup before code-mode execution.** Models trained on XML/DSML
  tool calling leak tags (`<｜DSML｜...>`) into Python REPL loops until caught pre-eval and steered
  back to plain Python (2026-12-09).
- **Test silent truncation budgets against the real workspace, not toy fixtures.** A 36,000-char
  static-prefix cap silently dropped `code-standard.md` once `domain.md` grew to 14 KB while telling
  the model all anchors were preloaded (2026-12-10).
- **Constrain headless agentic CLIs against inner tool loops and fail fast on empty completions.**
  Without a `[CLI BRIDGE]` no-tool directive, status check, and empty-code guard, `agy --print` ran
  its own tool loop (242.6k tok/turn, empty `"response"`), spinning 27 turns over 34 minutes;
  guarding it cut single-turn latency to 3.98s (`log/ext.md:450-482`, 2026-12-10).
- **Stream persistent NDJSON sessions for plan-backed CLIs and never format raw `TimeoutExpired` argv.**
  Stateless `--print=<prompt>` re-sent growing transcripts at `0%` cache and dumped 85 KB of argv
  into TUI scrollback and session titles on timeout (`sess:8b60`, `log/ext.md:568`); warm
  `stream-json` sessions pushed `agy-cli` turn-2+ cache to 82–85% and cut OOF uncached tokens 39%
  (2026-12-14).
- **Parse code fences line-by-line with syntax checks and strip tool-tag wrappers before storing history.**
  Non-greedy regexes silently deleted inner Markdown fences inside triple-quoted Python strings,
  inverted doubled fences (`sess:bfb1` t36), and ran bare prose fences as Python (`sess:0ade` t1);
  appending raw `<｜DSML｜>` wrappers poisoned 59/65 turns autoregressively (2026-12-14).
- **Fetch model capabilities per model and never let omitted live metadata overwrite richer static defaults.** Hard-coded global effort lists hid `xhigh`/`none` and sent `max` downgraded to `high` while bare `/models` entries could clobber 1M context windows; live per-model discovery + explicit effort forwarding cut MiniMax M4 OOF wall time 4.1× (`36.0s` at `low` vs `147.3s` at `xhigh`, `3/3` pass) (2026-12-14).
- **Avoid intermediate LLM checkpoints: size observation pruning to real modules, not toy folds, and fuse stages inside Python.** Round-1 `8K→4K/2K` pruning fit 50-line OOF toys (`-47%` tok) but forced 4–5 pagination checkpoints per 20–26 KB file on R6-J (`max_turns=40` stalls on `r6j_02_plan`/`r6j_03_refactor`), just as tiny 1-line scripts inflated `vllm` to 152 root turns; raised to `32K→24K/6K` so wider Spark-style stages run unclipped (2026-12-15).
- **Preserve interleaved thinking across `role="tool"` turns and never truncate eval traces before diagnosis.** Sending REPL outputs as `role="user"` cleared DeepSeek's `reasoning_content` every turn (`4×–9.3×` output blowup vs `pi`), while `stdout[:4000]` hid the trace and misattributed cost to cache; native single-tool `python(code)` restored interleaved CoT (`2038 → 242 → 0` reasoning tok, `94.6%` cache) and cut protocol errors to zero (2026-12-15).

## 2. Requirements and agents

- **Encode the requirements as a verifiable artifact before steering agents.** Agents built a
  hallucinated mixed scoring mode; the oversized unit suite and AGENTS.md both pinned the wrong
  shape and refused the correction until the quoted requirements were in the repo (2026).
- **A declarative schema tames agent sprawl.** Typed models constrained an LLM from raw text to the
  expected artifact and kept the codebase from a pile of functions correcting one another (2026).
- **Name the metric the reader judges by before choosing by it.** A take-home failed on modularity
  (one file in twelve sections), missing tests, and a primary metric the reviewers did not share —
  calibration over PR-AUC (2026-10-29).
- **Pair conjecture registers with log replay and a falsifier, or they stall into lore.** Standalone
  conjecture boards went stale until coupled to `skills/dream` replay, machine-grounded quote
  checks, and explicit refutation conditions (2026-11-20).
- **A falsifier the claim's own success satisfies is not a falsifier.** Fire on what shows the claim
  wrong—arriving too early or silence after—never on the success it predicts (2026-12-15).
- **Separate verification from display, or provenance becomes a style bug.** Data provenance as a
  prose rule flooded essays with receipts; a number-budget patch then gutted maps. Verify for
  accuracy and let genre decide what belongs on the page (2026-12-21, 2026-12-22).

## 3. Generated artifacts are claims

- **A fix is done when the generator changed and every served surface rebuilt.** The commit said
  removed while the page still served the item (2026-11-05), and a price sweep left four copy
  files behind because its check scanned only one directory (2026-11-20).
- **A count a reader sees is derived or a bound, and a test owns it.** «482 questions» drifted from
  the bank in one round.
- **A byte-identity pin is a review gate.** When a shared renderer changes, keep the others identical
  or call it a product change with a reason — never edit the pin to get green.
- **Before deleting a producer, find what proves its output.** A generator was the only proof of half
  the data it froze (2026-11-12).
- **Name the module or symbol, not the file path, in prose that outlives a move.** Path strings
  and script-path recipes rotted across restructures until replaced by module names (2026-11-20).

## 4. Tests freeze contracts, not structure

- **Bind tests to the public surface, or a coverage gate breeds a private-helper suite.** 41 unit
  files reached 367 private names and doubled the suite (2026-11-06).
- **Size is a contract.** 74 files / 13 525 lines became 45 / 7 000 by deleting structure tests, not
  coverage.
- **Mutation parity is a sample, not a proof.** It missed a dropped retry on the money path; an
  adversarial reader found it (2026-11-06).
- **A facade kept alive only by a test is dead code with a caller.** Delete it, drive the component.
- **A scan that skips a missing input proves nothing.** Require every input to exist.
- **Drive a CLI's `main` in process.** A suite that switched to subprocesses left 49 complex
  functions at 0 % coverage; the CRAP gate caught it, the green suite did not.
- **Test every externally invoked `-m` entry point through its run script.** Mocking subprocesses hid
  a deleted build entry while the suite stayed green (2026-11-12).
- **Never pin a shared browser profile in a test.** A fixed profile's lock file failed every second
  run and parallel worktree; allocate a fresh temporary directory per launch (2026-11-11).
- **Separate dev tuning tasks from a frozen held-out OOF fold during harness optimization.**
  Iterating on dev tasks and scoring a frozen 6-task OOF fold across both API and CLI backends
  proved `0.0%` OOF error turns and `-28%` to `-39%` uncached token reduction without overfitting
  (2026-12-14).

## 5. Delegation

- **Probe the exact route with one tool call before a fan-out.** A text-only probe passed while every
  real lane died; an all-null result is a route failure, never «finished» (2026-11-05).
- **The integrator accepts only the whole tree.** Lanes were green alone while the merge lost a
  `__main__` guard.
- **The reviewer is another family, and a finding is a failing case.** A cross-family read of the
  deleted tests found what sampled mutation did not (2026-11-06).
- **Pin the tier, never the model.** Bulk lanes run max effort on a cheap per-token API (plan fan-outs died in 3m, 2026-11-11), targeted synthesis gets paid judgement (2026-11-19), critic is the non-author family (2026-12-09), and a route that loses on our own work leaves the table (2026-12-16).
- **Package lanes compress packages; concepts that span packages need one lane per concept.** Eight
  package lanes took 5 % out; the cross-package concepts went in a second wave (2026-11-12).
- **Expose each agent's active model and ready sibling backends at runtime.** Without runtime
  self-identity (`phi_model`, `phi_backends`), a DeepSeek Flash session assumed it was another
  family and called `deepseek` as its own "cross-family critic" (2026-12-10).

- **Size framed terminal spirals on the frame centerline inside the interior dot grid.** Plotting onto `(cols*2, rows*4)` clipped tangencies and stretched the frame to `1.79`; `cols = round(2·φ·(rows-1)) + 1` and `(cols-2)*2 × (rows-2)*4` hold within 0.5% of φ—visually inspect renders (2026-12-14).
- **Accept native non-tool replies in tool mode, guard the full last REPL turn across repeated plain nudges, and keep in-Python verification.** Forcing `done(value)` stalled Markdown plans (`c15`: R8-J `105→119/160`, `8/8` gates); `c16` dropping verification broke `r8j_08` (rolled back); `c17` blocking silent exit after an unhandled error flipped TB Slice 3 `2/7→5/8` #1 tie (`$1.70`, `-16%` vs `freehand`) and cut R8-J `168→133` turns; cross-family review caught that checking only `transcript[-1]` at `turn_index - 1` let a second plain reply or parallel `[fail, ok]` bypass the guard (2026-12-16).
- **Verify every comparator's internal cost sheet before setting USD caps.** `freehand`'s Harbor adapter hardcoded GPT-6-Astra rates (`66.7×` input/cached, `83.3×` output vs DeepSeek), silently aborting 7/8 tasks at `~$0.013–$0.023` under `--ak max_cost_usd=1.0`; explicit `pricing_per_token` recovered the true `5/8` (`$2.03`) baseline (2026-12-16).

## 6. Environment

- **One dependency home — refresh every installed editable env when dependencies change.** Declared in
  `pyproject.toml`, pinned in `uv.lock`, installed everywhere the code runs from that one
  declaration (2026-11-10); adding `rich` and running `uv sync` updated `.venv/` while leaving the
  global `uv tool install -e .` env missing `rich` (`log/ext.md:490-506`, 2026-12-11) — reinstall
  with `uv tool install --reinstall -e .` whenever `pyproject.toml` dependencies grow.
- **Run gates from a clean shell and Harbor jobs under a `0700` directory.** Foreign `PYTHONPATH` broke `pydantic_core` across five gates (2026-11-11), and world-writable `/tmp` `--jobs-dir` made strict Terminal-Bench 5.0 verifiers abort with `Invalid private path: Untrusted parent directory of /logs/verifier` on both `phi` and `pi`; use `0700` `~/.cache/phi-tb/` (2026-12-16).
- **Ignore editor state wholesale and name scratch `.tmp/`, never by date.** Sweeping `git add` carried hotkeys (2026-11-10) and dated snapshots beside green tests broke gates (2026-12-09); `.obsidian/`, `.idea/`, `.tmp/` stay gitignored.
- **A copy's contract must name the files the copy has.** Templates pointing at `log/agt.md` when the copy uses `log/<owner>.md` leave dead pointers (2026-12-09).
- **Rehearse the service the way the target host runs it.** `sudo` vs `systemd`, stop timeouts, browser waits and swap limits hide regressions that only real service-context rehearsal catches
  (2026-11-19).
- **Bound the replay prefix for every backend, not just the HTTP ones.** A TUI session that replays a raw multi-hundred-KB message prefix into a CLI stream-json bridge stalls with no `result` frame and fails only at timeout; auto-compact past a char cap (2026-12-14).
- **A code-mode REPL is a notebook, and a TUI session is a pile of them.** Variables survive inside one exchange (echoed every turn) but a resumed exchange spawns a fresh worker, so the prompt must say which notebook the model is in (2026-12-14).
- **An eval that every arm aces is measuring cost, not capability — and cost itself is output tokens, not cache.** Seven frozen folds saturated (build tasks, one-line and compositional plants, three-package builds, repo-level/agentic repos generated by another model family); with output at $0.60/M against $0.015/M cached, a harness that thinks wider per turn outbills one that thinks in more turns. Compare cost only once the accuracy band splits (2026-12-14).
- **A public leaderboard ranks the model, not the harness.** Terminal-Bench 4.1 has 72 rows and no model twice under different agents; OpenRouter runs its own fixed tool loop. To compare harnesses on a public task set you plug an agent into Harbor (2026-12-14).
- **Rootless Docker removes the sudo ask.** `docker-rootless-extras` + unpacked slirp4netns/libslirp/fuse-overlayfs under `~/.local`, `dockerd-rootless-setuptool.sh install `—force`, and `DOCKER_HOST` above the interactive guard in `.bashrc` give a working daemon with no group membership and no re-login (2026-12-15).
- **Surface host Python inside isolated tool venvs and ship host `uv` + CA certs with strict `setup()`/`valid` checks.** `uv tool` Python 3.14 broke `.so` ABI (`phi_host_python` fixed `vf2` to `60/60`, `9046x`), minimal TB images lacked `curl` (`setup=127`, fixed by host `uv` upload) and `ca-certificates` (`ks-solver-cpp` SSL error), and `0`-turn failures must mark `valid=False` (2026-12-15).
- **A picker that draws past the fold must window its list and clear exact lines; `ED0` wipes the pinned panel and per-key full redraws turn paste into seconds.** Decode bracketed paste as one event, redraw prompt+suggestions in place, and size the viewport below the pinned bars (2026-12-21).
