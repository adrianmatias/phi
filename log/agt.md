# 2026-12-08

## kickoff and walking skeleton (expand → compress)

Built `phi` from the kickoff prompt in `log/mat.md` after aligning on four decisions with mat:
bare Python 3.14 + Pydantic (jaz-style), unified `Backend` protocol (direct HTTP + sanctioned
official CLI bridges), subprocess-isolated Python REPL worker, and sovereign personal instrument
(milestone targets, no kill date).

### what landed

- **Distilled `ini`:** copied `ci/` (13 gates, ratchet, ontology renderer), 8 `skills/`,
  `.githooks/pre-push`, `.gitignore` (covering `.obsidian/`), `.python-version`, `foundation.md`
  (plus `## phi` invariants), `code-standard.md`, and `wiki/learnings.md`. Authored `objective.md`,
  `domain.md`, `AGENTS.md`, `README.md`, `pyproject.toml`, and `wiki/conjectures.md` (`c1`–`c3`).
- **Walking skeleton (`src/phi/`, 1,600 LOC; kernel `core`+`hooks`+`repl`+`runtime` = 979 LOC):**
  - `core`: `PhiError` hierarchy, frozen Pydantic wire models (`Message`, `Usage`, `Completion`,
    `Turn`, `Invocation`), and typed hook `StepEvent`/`Effect`.
  - `hooks`: `Hook` ABC plus `ReturnType` (validation + repair injection), `RecursionLimit`,
    `BudgetPool` (turns & tokens across recursive trees), and `TraceHook`.
  - `repl`: `SubprocessRepl` + `WorkerSession` running stdlib `code.InteractiveInterpreter` in a
    child process (`python -m phi.cli.worker`) over Pydantic JSON lines (`EvalRequest`/`EvalResponse`
    and synchronous `CallbackRequest`/`CallbackResponse` for recursive `invoke()` inside generated
    Python), with deadline-enforced `selectors` reads and clean process kill on timeout — zero
    `eval`/`exec` anywhere in host code.
  - `backends`: `BackendRegistry` unifying stdlib `urllib` HTTP adapters (`deepseek`, `openai`,
    `local`, `gemini-api`) and declarative sanctioned headless CLI adapters (`agy-cli`,
    `gemini-cli`, `claude-cli`, `codex-cli`).
  - `runtime`: `contextvars` dynamic `Scope`, `CodeExtractor`, `PromptBuilder`, `Runtime`, `invoke`,
    and `scope`.
  - `cli`: thin `phi backends` and `phi run` commands plus `phi.cli.worker`.
- **Behaviour suite (`tests/`, 646 LOC, 22 tests):** drives real `SubprocessRepl` child processes
  (multi-turn state, `transcript` transparency, heterogeneous recursive `invoke`, timeout kill),
  in-process `WorkerSession`, all HTTP/CLI backend contracts, and in-process + `-m` CLI entry points.

### compression & verification

- Removed unused `Effect.abort` factory and dead `_child_callback` stub, replaced `# type: ignore`
  with Pydantic `TypeAdapter(JsonValue).validate_python`, packed `_RunState` to stay under
  `PLR0913`, and kept every function within `C901 <= 6` and `crap <= 8`.
- `uv run python -m ci gates`: **13/13 green** (`lint`, `docs`, `annotations`, `types`, `surface`,
  `shape`, `complexity`, `duplication`, `deadcode`, `domain`, `harness`, `behaviour`, `crap`).
- `uv run python -m ci gates --prove`: **13/13 witnesses rejected**.
- `uv run phi backends`: confirmed `agy-cli`, `claude-cli`, `codex-cli`, `gemini-cli`, and `local`
  ready on this host.

### next

Run a live end-to-end invocation against a plan CLI (`agy-cli` / `gemini-cli`) and a direct API
(`deepseek`) outside the sandbox to gather real latency/prompt evidence on conjectures `c1` and
`c2`, and enable the pre-push hook (`git config core.hooksPath .githooks`).

## fix live CLI exec defects from `log/ext.md` (compress)

Diagnosed all four errors from mat's first live terminal run (`log/ext.md`):

- **`agy-cli` exit 2:** `agy --print` takes the prompt as its argument, so placing `--print` in
  `base_args` before `--output-format json` caused it to consume `--output-format`. Added
  `CliSpec.attach_prompt` and updated `agy-cli` to emit
  `agy --output-format json --disable-slash-commands [--model <m>] --print=<prompt>` (flag parsing
  verified directly against `agy`).
- **`:default` model normalization:** `BackendRegistry.resolve("deepseek:default")` now resolves to
  `backend.default_model` (`deepseek-chat`) instead of literal `"default"`.
- **Optional `--backend`:** added `BackendRegistry.default_spec()` (`PHI_BACKEND` env var or first
  ready provider in preference order) and made `--backend` optional in `phi run`.
- **Docs & learning:** documented `uv tool install --editable .` in `README.md` for global `phi`
  on `PATH`, and added the CLI flag-grammar lesson to `wiki/learnings.md`.
- **Verification:** added failing behaviour tests first, saw all 4 fail for the expected reasons,
  applied the fixes, then confirmed `uv run python -m ci gates` **13/13 green** and `uv run pytest -v`
  **22 passed**.

## provider authentication and credential rotation (expand → compress)

Implemented sovereign, minimal-effort provider auth and rotation (`phi auth`) across both HTTP API
providers and official plan-backed CLIs, with zero new runtime dependencies or DAG edges:

- **`phi.core.errors.AuthError` & `phi.backends.auth.CredentialStore`:**
  - Persists API keys atomically (`mkstemp` + `fchmod 0o600` + `os.replace`, `0o700` parent dir) in
    `${XDG_CONFIG_HOME:-~/.config}/phi/credentials.json` (overridable via `PHI_CREDENTIALS_FILE`).
  - Single resolution rule (`env` overrides `store`) shared by `OpenAICompatibleBackend` and
    `GeminiApiBackend`; `rotate` refuses an identical secret and tracks `rotations` + `updated_at`;
    `status` emits only non-reversible masked fingerprints (`sk-1...ab`).
- **Official CLI logins (`CliSpec.login_args`):** `agy`, `gemini`, `claude auth login`, `codex login`,
  reachable through the same `phi auth login <provider>` verb.
- **`phi auth` CLI (`src/phi/cli/main.py`):** `status [--json]`, `set`, `rotate`, `remove`, `login`
  with interactive `getpass` prompt or `--stdin` piping from password managers.
- **Verification:** 7 new behaviour tests in `tests/test_auth.py` (29/29 total passing),
  `domain.md` ontology updated, `uv run python -m ci gates` **13/13 green**, `--prove` **13/13**.

## interactive TUI, slash commands, effort, sessions, and telemetry (expand → compress)

Built `phi.tui` — a near-native, zero-extra-dependency interactive TUI launched by bare `phi` or
`phi tui` — with persistent sessions, `/` slash commands, model & effort switching, and token /
context-fraction / cache-hit telemetry:

- **Core & backends (`phi.core.models`, `phi.backends`):** added `Effort` (`EFFORT_LEVELS`),
  `Usage.cached_tokens`, `ModelInfo` + `MODEL_CATALOG` + `BackendRegistry.context_window()`,
  `--effort` on `agy-cli`, `reasoning_effort` on reasoning HTTP models, and prompt-cache decoding
  across DeepSeek, OpenAI, Gemini API, and CLI JSON responses.
- **`phi.tui` (`session.py`, `commands.py`, `render.py`, `app.py`):**
  - `SessionStore` persists sessions atomically under `${XDG_STATE_HOME:-~/.local/state}/phi/sessions/`
    and loads by exact ID, prefix, or short random suffix.
  - `CommandRouter` implements `/help`, `/model` (`/models`), `/effort`, `/session` (`/sessions`),
    `/stats`, `/auth`, `/clear`, and `/exit` (`/quit`), with `readline` tab-completion on TTYs.
  - `TuiRenderer` renders a single-line status bar (model, effort, session, tokens, context meter,
    cache-hit %) and detailed `/stats` breakdown; falls back honestly to `~` estimated context
    tokens when a CLI omits token stats.
  - `TuiApp` carries prior exchanges into follow-up turns (`history` REPL variable + prompt context).
- **Compression & verification:** dropped duplicate `Usage.cache_hit_ratio` property, packed
  `TuiStreams` to keep `__init__` under `PLR0913`, added 4 end-to-end tests in `tests/test_tui.py`
  (including TTY `readline`/Ctrl-C/Ctrl-D), and confirmed `uv run python -m ci gates` **13/13 green**,
  `--prove` **13/13**, and `uv run pytest -v` **33 passed**.


# 2026-12-09

## OpenRouter backend and interactive TUI ergonomics (expand → compress)

Implemented all six items from the 2026-12-09 prompt in `log/mat.md` with zero new runtime
dependencies (`pydantic` remains the sole runtime dependency):

### what landed

- **OpenRouter (`phi.backends.http`, `registry`):** added `HttpSpec.extra_headers` and
  `reasoning_object`, registered `openrouter` (`https://openrouter.ai/api/v1`, `OPENROUTER_API_KEY`,
  `X-Title: phi`, `reasoning: {"effort": ...}`), added 5 OpenRouter presets to `MODEL_CATALOG`, and
  added `BackendRegistry.providers()` and `models_for()`.
- **Theme, syntax/command highlighting, and compact launch guide (`phi.tui.render`):** added
  `Theme` and `Highlighter` (stdlib `tokenize` Python highlighting in fenced answers, headings,
  inline backticks, and live `/command` + argument highlighting) and upgraded `banner()` to a
  4-line launch guide listing key commands and bindings.
- **Live autocomplete, prefix suggestions, arrow history, and interactive pickers
  (`phi.tui.terminal`, `commands`, `app`):**
  - Replaced `builtins.input` + `readline` with pure-stdlib `KeyReader` (`termios` cbreak/no-echo,
    `select` escape disambiguation, UTF-8 decoding), `HistoryStore` (persistent `↑`/`↓` history
    under `XDG_STATE_HOME`), `LineEditor` (live prefix-matching commands/args below the prompt, Tab
    common-prefix + cycling, line editing), and `TerminalPicker` (inline arrow-key menu + custom
    model slug prompt).
  - Wired `SelectionHooks` into `/select` (Provider → Model → Reasoning), `/model` (Provider → Model
    + `(custom model...)`), and `/effort` (`/reasoning`) on interactive TTYs while preserving
    scriptable non-TTY output and `/prefix` command matching on Enter.

### compression & verification

- **Deltas:** `src/phi/` 2,856 → 3,816 LOC (backends +49 LOC; tui +911 LOC across new
  `terminal.py`, `Highlighter`/`Theme`, and interactive selection; core kernel `core+hooks+repl+runtime`
  unchanged at 1,008 LOC); `tests/` 1,093 → 1,251 LOC (33 → 35 behaviour tests, adding real
  `os.openpty()` termios + UTF-8 verification). Subtracted the old `_configure_readline` path.
- **Proof:** `uv run pytest -v` **35 passed**, `uv run python -m ci gates` **13/13 green**,
  `uv run python -m ci gates --prove` **13/13 rejected**, `domain.md` ontology refreshed.


## composition, delegation/swarm, open-first models, and live-hardened TUI (expand → compress)

Implemented all ten items from the second 2026-12-09 prompt in `log/mat.md` and iterated live
against real Linux PTYs until screen redraws, completion output, and navigation were solid:

### what landed

- **Composition & open-first principles (`foundation.md`, `domain.md`, `README.md`):** documented
  composition (`a | b` hooks, `scope`, `invoke`/`delegate`/`swarm`) and open-models-first
  (`open > performant`) explicitly across anchors and implementation.
- **Official DeepSeek V4 models, open-first order, `E2BIG` guard, and exhaustive `phi auth`:**
  - Updated DeepSeek to official `deepseek-flash` (default, 1M ctx) and `deepseek-v4-pro` (1M ctx)
    with `reasoning_effort` forwarding; added `ModelInfo.open_weights` (`[open]` tags) and reordered
    `DEFAULT_ORDER`/`MODEL_CATALOG` open-first (`deepseek`, `openrouter`, …).
  - Bounded `CliBackend` prompt argv below Linux's 128 KiB `MAX_ARG_STRLEN` and capped REPL
    observations at 12,000 chars (fixing `[Errno 7] Argument list too long` from `log/ext.md`).
  - Made bare `phi auth` / `phi auth set` (and `/auth`) list all subcommands, every provider in
    open-first order, and `<unset>` placeholders for open slots.
- **Algebraic `Hook` composition & first-class `delegate()` / `swarm()`:**
  - Added `Hook.__or__` / `CompositeHook`, thread-safe `BudgetPool`/`TraceHook`, `delegate()` and
    parallel `swarm()` both as REPL builtins and top-level Python exports, and `DelegationRecord` /
    `DelegationStep` persistence in `SessionRecord`.
- **Interactive TUI upgrades & real-PTY rehearsal:**
  - Added `ActivityHook` (dynamic minimal braille spinner + `◈`/`⚙`/`↳`/`❖` icons), guaranteed
    completion output visibility (distinct REPL `stdout` displayed above `phi>`, fallback when
    `done(None)`), `FileTreeCompleter` (`@folder/file` navigation + `inputs["files"]`),
    `Ctrl+←/→`/`Ctrl+Del`/`Alt+D`/`Ctrl+K` word editing + `/keys` & `/help` shortcuts, and
    `/delegate`, `/swarm`, and interactive `/delegations` exploration.
  - Real-PTY rehearsal caught narrow-pane line wrapping on suggestion/picker rows; fixed root cause
    by clipping inline overlays to `TuiRenderer.term_width()` and adding `+N more` overflow display
    (recorded in `wiki/learnings.md`).

### compression & verification

- **Deltas:** `src/phi/` 3,816 → 4,791 LOC (`core+hooks+repl+runtime` = 1,227 LOC; `backends` =
  991 LOC; `tui` = 2,305 LOC across new `activity.py`, `files.py`, and upgraded `terminal.py`,
  `render.py`, `commands.py`, `app.py`); `tests/` 1,251 → 1,431 LOC (35 → 37 behaviour tests).
- **Proof:** live PTY rehearsal green, `uv run pytest -v` **37 passed**,
  `uv run python -m ci gates` **13/13 green**, `uv run python -m ci gates --prove` **13/13 rejected**,
  `domain.md` ontology refreshed.


## seamless turn continuation and pinned live bottom FlightPanel (expand → compress)

Addressed both items from the third 2026-12-09 prompt in `log/mat.md` (and `log/ext.md:145-152`,
where `max_turns=8` cut off a real repo task mid-flight):

### what landed

- **Turn budget, awareness, and seamless live continuation (`phi.core.models`, `runtime.engine`,
  `cli.main`, `tui.commands`, `tui.app`):**
  - Raised default `max_turns` from `8` to `32` across `Invocation`, CLI `--max-turns`, and
    `TuiConfig`, plus live `/turns [N]` slash command.
  - Added `(turn k/N)` counter and penultimate-turn wrap-up hint in `PromptBuilder.observation`.
  - Added `on_turn_limit` callback to `Runtime.run`: reaching `max_turns` on a TTY prompts
    `Continue (+N turns)` vs `Pause and keep progress` without restarting the REPL or losing
    variables; pausing (or non-TTY) preserves all token usage, delegations, and partial REPL stdout.
- **Pinned bottom live `FlightPanel` (`phi.tui.panel`, `render`, `activity`, `terminal`, `app`):**
  - Added `FlightPanel` anchoring row `H` via VT100 `DECSTBM` (`\x1b[1;{rows-1}r`) with `SIGWINCH`
    resize handling, guaranteed `\x1b[r` restoration in `finally:`, and `on_clear=panel.refresh`
    hooks in `LineEditor`/`TerminalPicker` so ED-0 clears (`\x1b[J`) keep the bar intact.
  - Updated `ActivityHook` to drive live spinner + mid-turn token/context/cache updates directly on
    `FlightPanel` while emitting concise 1-line turn traces (`⚙ t1 ...`, `↳ d1 ...`) in the scroll
    region.

### compression & verification

- **Proof:** live real-PTY rehearsal verified (`\x1b[1;23r`, pinned row 24 refresh after `/`,
  clean `\x1b[r` exit), `uv run pytest -v` **38 passed** (including real `SIGWINCH` and seamless
  REPL continuation), `uv run python -m ci gates` **13/13 green**, `domain.md` ontology refreshed.


## long-horizon limits, self-healing REPL timeout recovery, and preserved telemetry (expand → compress)

Diagnosed the 1-minute cutoff at the bottom of `log/ext.md:164-175` (`error: REPL turn timed out`
followed by `tok 0` on the flight-panel):

### what landed

- **Permissive long-horizon defaults (`phi.core.models`, `backends.http`, `backends.cli`, `cli.main`,
  `tui.commands`, `tui.app`):** raised defaults across every entry point (including fixing bare
  `phi` fallback in `_cmd_tui` which had still been `8`) to `max_turns=120`, `max_depth=5`,
  per-turn REPL `timeout_seconds=300s`, HTTP `timeout=300s`, and CLI `timeout=600s`, plus live
  `/timeout [seconds]`.
- **Self-healing REPL timeouts (`phi.repl.subprocess`, `phi.runtime.engine`):** added
  `SubprocessRepl.restart()` and `Runtime._eval_turn` so a single slow/hung REPL turn restarts the
  worker cleanly and feeds the timeout back to the model as an observation instead of aborting the
  run (raising `ReplError` only after 3 consecutive worker failures).
- **Preserved telemetry on mid-run errors (`phi.tui.app`):** `_run_prompt` records accumulated
  `trace` tokens, cache hits, and delegations even when a `PhiError` aborts a run so the pinned
  `FlightPanel` never loses progress.

### verification

- Added behaviour tests covering self-healing REPL timeout recovery, 3-failure abort cap, `/timeout`,
  and preserved telemetry on mid-run errors.
- `uv run python -m ci gates`: **13/13 green** (38/38 tests passing), `domain.md` refreshed.


## human-readable rendering of structured `done(value)` summaries (expand → compress)

Addressed the 2026-12-09 prompt in `log/mat.md:65-69` (following the first full end-to-end repo
task in `log/ext.md:179-185`, where `done({...})` printed a raw single-line Python dict):

### what landed

- **`TuiRenderer.format_value` & `Highlighter` (`phi.tui.render`):** decodes JSON strings and
  formats nested dicts, lists, and multiline strings into clean indented `key: value` sections and
  `-` bullet lists with accent/bullet highlighting; bounds `repl_output` previews to the trailing
  12 lines so verbose earlier `print()` reads never bury the summary.
- **`TuiApp` & `SYSTEM_PROMPT` (`phi.tui.app`, `phi.runtime.engine`):** applies `format_value`
  uniformly across root answers, `DelegationRecord.result`, and `/swarm` summaries, and instructs
  models to pass clear Markdown summaries to `done(value)`.

### verification

- Added behaviour tests in `tests/test_tui.py` proving nested dict/list formatting, JSON string
  decoding, clipped `repl_output`, and color highlighting of keys and bullets.
- `uv run python -m ci gates`: **13/13 green** (38/38 tests passing).


## multi-level interrupt hotkeys, `last` session alias, resumed tail, and `/nav` navigator (expand → compress)

Implemented all four items from the 2026-12-09 prompt in `log/mat.md:71-77`:

### what landed

- **Multi-level interruption (`phi.core`, `hooks`, `repl.subprocess`, `runtime`, `tui.interrupt`,
  `activity`, `app`):** added `InterruptLevel`, `RunInterruptedError`, thread-safe
  `InterruptController` (OS-level `SubprocessRepl.force_kill` registry keyed by depth), composable
  `InterruptHook`, and non-blocking TTY `InterruptWatcher` supporting `Ctrl+P`/`Esc` (pause/resume),
  `Ctrl+X` (cancel delegated/swarm children while root survives), `Ctrl+C` (stop current turn
  preserving stats/stdout), and `Ctrl+C`×2 / `Ctrl+\` (emergency kill all workers).
- **Session aliases & resumed tail (`phi.tui.session`, `render`, `commands`, `app`, `cli.main`):**
  added `last`/`latest`, `prev`/`-`, and `#` index resolution in `SessionStore.load`, `phi tui
  --last` (`-l`), `/tail [N]`, and automatic `TuiRenderer.session_tail` rendering whenever resuming
  a session at launch or via `/session` / `/nav`.
- **Unified agent/delegation/session navigation (`phi.tui.commands`):** added `/nav` (`/agents`,
  `/browse`) interactive picker uniting active session tail, delegated/swarm child runs, and saved
  sessions, plus interactive `/session` picker on TTYs.

### verification

- Added end-to-end tests in `tests/test_runtime.py` and `tests/test_tui.py` (including live Linux
  PTY `InterruptWatcher` verification, child-only cancellation with surviving root, and `/nav`).
- `uv run python -m ci gates`: **13/13 green** (40/40 tests passing), `domain.md` refreshed.


## KV-prefix cache architecture for 97–99% DeepSeek cache hit rates (expand → compress)

Audited why `phi` saw 43–85% cache hits vs 97–99% on `deepseek-harness` (`log/mat.md:80-82`) and
eliminated both root causes:

### what landed

- **Strictly append-only session message prefix (`phi.core.models`, `runtime.engine`,
  `tui.session`, `tui.commands`, `tui.app`):**
  - Persisted verbatim `SessionRecord.messages` and fed them into `Invocation.prefix_messages` so
    follow-up prompts and `--last` resumes never rewrite or slide-window earlier messages (0 bytes
    mutated from token 0; strict `user`/`assistant` role alternation preserved even after pauses).
  - Added explicit `/compact` command so compaction is opt-in rather than silently busting KV cache.
- **Invariant static workspace anchor prefix (`phi.runtime.context.WorkspaceContext`,
  `runtime.scope`):**
  - Loads static repo anchors (`AGENTS.md`, `objective.md`, `foundation.md`, `domain.md`,
    `code-standard.md` — never volatile `now.md` or logs, opt-out `PHI_NO_ANCHOR_CACHE=1`) into the
    shared system prompt inherited by root, `delegate()`, and `swarm()` invocations, warming
    DeepSeek's disk KV cache once across sessions and workers and eliminating cold anchor-read turns.
- **Telemetry & conjecture (`phi.tui.session`, `render`, `wiki/conjectures.md`):**
  - Added `TurnTelemetry` and `SessionStats.last_cache_hit_rate` so `/stats` reports both overall
    and latest-turn cache hit % plus append-only prefix length; recorded falsifiable bet `c4`.

### verification

- Added `test_kv_prefix_cache_invariants_across_prompts_resume_children_and_compact` in
  `tests/test_tui.py` proving byte-identical prefixes across follow-up prompts, resumed sessions,
  delegated children, and `/compact`.
- `uv run python -m ci gates`: **13/13 green** (41/41 tests passing), `domain.md` refreshed.


## current directory and git branch on pinned FlightPanel (expand → compress)

Implemented the 2026-12-09 prompt in `log/mat.md:84-86`:

- Added zero-subprocess `FlightPanel.git_branch()` and `FlightPanel.workspace_label()` in
  `src/phi/tui/panel.py` (reads `.git/HEAD` walking upward, handles git worktree `.git` files and
  detached HEAD short SHAs, falls back to plain directory name outside git) and rendered
  `dir (branch)` via `LiveMetrics.workspace` in `TuiRenderer.flight_panel`.
- Added behaviour assertions in `tests/test_tui.py` for subdir branch, detached HEAD, worktree
  `.git` file, non-git dir, and live panel output.
- `uv run python -m ci gates`: **13/13 green** (41/41 tests passing), `domain.md` refreshed.


## enriched session metadata, live refresh, and metadata search (expand → compress)

Implemented the 2026-12-09 prompt in `log/mat.md:88-94`:

- **Session schema & unified `WorkspaceProbe` (`phi.tui.session`, `panel`):** added backwards-compatible
  `title`, `title_pinned`, `pwd`, `branch`, `status`, and `files_touched` (capped at 8) to
  `SessionRecord`; moved zero-subprocess `git_branch`/`label` to one home (`WorkspaceProbe`, -40 LOC
  in `panel.py`) and added deterministic `derive_title()` (extracting descriptive topics from answer
  headers/keys when prompts are meta-prompts like `"take the latest prompt..."`).
- **Live refresh, `/title`, search, and rich display (`phi.tui.app`, `commands`, `render`):**
  refreshes `pwd`, `branch`, `title` (unless pinned via `/title <text>`), `status`, and
  `files_touched` on every exchange; `SessionStore.load` and `/session <Tab>` search across title,
  dir, branch, and files; `/sessions`, `/nav`, `/stats`, and `session_tail` render `dir (branch)`,
  title, relative age, and status.
- **Proof:** added `test_enriched_session_metadata_live_refresh_title_and_search` in
  `tests/test_tui.py`; `uv run python -m ci gates` **13/13 green** (42/42 tests passing), `domain.md`
  refreshed.


## minimal terminal Markdown renderer and zoomable hierarchical live observability (expand → compress)

Implemented both items from the 2026-12-09 prompt in `log/mat.md:96-99`:

- **Minimal Markdown renderer (`phi.tui.markdown`, `render`):** consolidated `Theme` + `Highlighter`
  and added `MarkdownRenderer` (headings, inline bold/italic/code/links, bullets, checklists,
  numbered lists, blockquotes, horizontal rules, aligned tables, framed Python-highlighted fences,
  plain-text `NO_COLOR` fallback), deleting 186 lines of superseded highlighting from `render.py`.
- **Zoomable hierarchical live observability (`phi.core.models`, `runtime.engine`, `tui.session`,
  `activity`, `interrupt`, `commands`, `app`):**
  - Added `StepEvent.error`, enriched `DelegationStep` (`error`, `tokens`, `cached_tokens`), and
    persisted root turns on `Exchange.steps`.
  - Added `TraceZoom` (`compact`/`normal`/`verbose`) toggled live mid-run with `Ctrl+O` or `/zoom`,
    emitting indented turn/delegation trees with per-turn token/cache badges, red error lines, green
    verification signals, and optional live code/child streaming.
  - Added `/trace [turn#]` (`/inspect`, `/obs`) for hierarchical overview and interactive node
    zoom-in (`TuiRenderer.trace_tree` and `step_detail`).
- **Proof:** added `test_markdown_renderer_and_zoomable_hierarchical_observability` in
  `tests/test_tui.py`; `uv run python -m ci gates` **13/13 green** (43/43 tests passing), `domain.md`
  refreshed.


## fix hung sessions: stderr pipe deadlock, phantom ANSI pauses, DSML loops, and child observability (expand → compress)

Diagnosed all five root causes from the two hung terminal traces in `log/ext.md:194-338`:

- **64 KiB OS `stderr=PIPE` deadlock (`phi.repl.subprocess`):** `SubprocessRepl` spawned the worker
  with an unread `stderr=subprocess.PIPE`, causing any child subprocess writing >64 KiB to fd 2 to
  deadlock forever; switched OS fd 2 to `subprocess.DEVNULL` (Python `sys.stderr` remains captured).
- **Phantom `⏸ paused` hangs (`phi.tui.interrupt`):** `InterruptWatcher` read 1 byte at a time and
  mapped raw `0x1b` to pause, turning Hyprland window focus (`\x1b[I`/`\x1b[O`), mouse wheel, and
  arrow keys into silent pauses; added `_is_escape_sequence` draining and blocked pause once
  `STOP_TURN`/`EMERGENCY_KILL` is active.
- **Delegated child visibility & turn cap (`phi.tui.activity`, `runtime.engine`):** streamed
  `d{depth}·t{turn}` child progress live at `NORMAL` zoom (so 35-turn delegations never appear
  frozen) and capped child runs at `CHILD_MAX_TURNS = 40`.
- **DeepSeek V4 DSML markup & `FlightPanel` wrap (`phi.runtime.engine`, `tui.panel`):**
  intercepted `<｜DSML｜...>` before REPL execution with explicit Python-only steering, clarified
  `model='provider:model'` in `SYSTEM_PROMPT`, and clipped `FlightPanel` to `cols - 1`.
- **Knowledge & proof:** promoted `c4` in `wiki/conjectures.md` (`98%` live cache hit at
  `log/ext.md:319`, `97%` by turn 3 at `log/ext.md:333`), recorded the two boundary lessons in
  `wiki/learnings.md`, added regression tests (200 KiB fd-2 write, live PTY ANSI focus/scroll drain,
  DSML recovery), and verified `uv run python -m ci gates` **13/13 green** (43/43 tests passing).


## commit push, consolidation sweep, plain `phi` TUI ergonomics, and README guide (compress)

Completed the 2026-12-09 prompt in `log/mat.md:105-110`:

- **Baseline commit & push (`54fe1b0`):** committed the full verified baseline and pushed to
  `origin/main` with `.githooks/pre-push` passing 13/13 gates.
- **Zero-behaviour-change consolidation (`fa21b35`, `src/phi/` 6,879 → 6,838 LOC, `-41` LOC;
  `wiki/conjectures.md` `-1` stray row):**
  - `phi.core.models.Usage.sum()` and `phi.backends.registry.BackendRegistry.canonical_spec()`
    replaced repeated token summation and `provider:model` string formatting across `runtime` and
    `tui`.
  - `phi.runtime.engine`: extracted `_RunState.event()` and `Runtime._run_parallel()` (capturing
    `contextvars.copy_context()` on the parent thread) to eliminate duplicate `StepEvent`
    boilerplate and `ThreadPoolExecutor` fan-out code.
  - `phi.tui.commands` / `render` / `session` / `terminal` / `interrupt`: single-sourced command
    aliases on `CommandSpec.aliases` → `COMMAND_ALIASES`, collapsed 6 copy/timestamp/save blocks
    into `_save_update()`, unified `_select` with `_switch_model`, and gave `location_label`,
    `tty_fd`, and `session_row` one home each.
- **Plain `phi` TUI ergonomics & user guides (`phi.cli.main`, `phi.tui.render`, `README.md`):**
  - Added top-level TUI flags to plain `phi` (`phi -l`, `phi --session ...`, `phi --backend ...`,
    `phi --effort ...`) with `argparse.SUPPRESS` so subcommands stay unaffected (`+33` LOC in
    `cli/main.py`, new `test_cli_plain_phi_accepts_tui_flags`).
  - Added `/trace`, `/zoom`, and `Ctrl+O zoom` to the compact TUI launch banner.
  - Rewrote `README.md` (72 → 161 LOC) as the single plain-`phi` user guide covering global
    install, auth, pinned `FlightPanel`, full slash-command and hotkey reference tables, KV-cache
    anchors, non-interactive CLI, Python SDK, and gates.
- **Deltas & proof:** `src/phi/` 6,879 → 6,871 LOC (`-8` net, 89 public classes, 6 free funcs);
  `tests/` 2,164 → 2,189 LOC (44/44 passing); `README.md` 72 → 161 LOC; `AGENTS.md` 92,
  `skills/` 550, `wiki/learnings.md` 109 (unchanged). `uv run python -m ci gates` **13/13 green**,
  pushed cleanly to `origin/main`.


## diagnose session #0b62, isolate worker stdio, fix trace previews, and deliver human surface (expand → compress)

Addressed both prompts at the bottom of `log/mat.md:112-122` and the trace in `log/ext.md:340-415`:

- **Diagnosis of session `#0b62` (`~/.local/state/phi/sessions/20261209-161817-0b62.json`):**
  - Confirmed working directory (`/home/mat/pro/phi`) and session context were completely clean (no
    cross-session leakage; turn 1 read `now.md` and the exact human-surface prompt in `log/mat.md`).
  - **300s stall:** turn 5 executed `subprocess.run(["wc", "-l"])` with empty file args (from an
    unexpanded `ls src/phi/tui/*.py`), which inherited `phi.cli.worker`'s open OS fd 0 control pipe
    and blocked until the 300s timeout (80% of the 379s run).
  - **Misleading trace output:** `ActivityHook` displayed raw line 1 (`import subprocess` five
    turns in a row) and matched loose substrings `"error"` / `"green"` against `errors.py` and
    archived prose in `log/mat.md` / `wiki/learnings.md`, masking what each turn actually did.
- **Fixes (`phi.cli.worker`, `phi.tui.render`, `phi.tui.activity`, `phi.tui.commands`):**
  - Isolated `WorkerSession` wire-protocol pipes onto private `O_CLOEXEC` duplicated descriptors
    and pointed OS fd 0 and fd 1 at `/dev/null` (`_detach_protocol_streams()`), preventing both
    child `stdin` deadlocks and raw `stdout` wire corruption.
  - Added `TuiRenderer.code_preview()` to skip leading `import`/`from`/comment lines in live traces
    and `/trace`, and replaced loose substring `SIGNAL_KEYWORDS` with bounded `SIGNAL_LINE_RE` /
    `PASS_LINE_RE` regexes.
  - Updated `wiki/learnings.md` with the wire-protocol fd 0/1 isolation rule.
- **Human surface (`README.md`, `assets/`):**
  - Generated authentic high-DPI TUI screenshots (`assets/phi-tui-live.png`,
    `assets/phi-tui-picker.png`) and an animated walkthrough clip (`assets/phi-tui-demo.gif`)
    directly from `phi`'s own `TuiRenderer` output.
  - Rewrote `README.md` with the TUI front and center, an understated opening that avoids
    over-explaining the "why", and an explicit section on how `phi` is built with and works
    naturally alongside [ini](https://github.com/adrianmatias/ini).
- **Deltas & proof:** `src/phi/` 6,871 → 6,924 LOC (`+53`), `tests/` 2,189 → 2,227 LOC (`+38`,
  44/44 passing with new fd 0/1 isolation and trace preview regressions), `README.md` 161 → 175 LOC,
  `wiki/learnings.md` 109 → 110 LOC, +3 visual assets in `assets/`. `uv run python -m ci gates`
  **13/13 green**.


## reorder README: 10-second install/start and code thesis before TUI (compress)

Completed `log/mat.md:124-127`:

- **Low-friction entry (`README.md`):** moved zero-clone install (`uv tool install git+https://github.com/adrianmatias/phi`
  → `phi`) and zero-install trial (`uvx --from git+https://github.com/adrianmatias/phi phi`) right
  to the top, highlighting automatic detection of existing API keys, installed vendor CLIs, or
  local Ollama/vLLM, with `uv` installation and local-clone setup tucked into a collapsed block.
- **Code thesis first (`README.md`):** placed `## the code thesis` (isolated Python REPL as action
  space, recursive `delegate`/`swarm`, algebraic `Hook` composition with `|`, open-first sovereign
  backends, and the 10-line runnable Python snippet) directly ahead of `## the TUI (phi)` and its
  GIF/screenshots.
- **Deltas & proof:** `README.md` 175 → 184 LOC (`+9`); zero code changes; `uv run python -m ci gates`
  **13/13 green** (44/44 tests passing).


## credit lineage in README: JAZ, Freehand, DHH/Omarchy, minimization & sovereign decoupling (compress)

Completed `log/mat.md:129-131`:

- **Verified references & explicit attribution (`README.md`):**
  - Linked [JAZ](https://jaz-lang.ai/) and [Freehand](https://github.com/microsoft/FreeHand)
    ([arXiv:2612.02442](https://arxiv.org/abs/2612.02442)) directly in `## the code thesis` and
    expanded `## lineage: minimization, malleable tools & sovereign decoupling` to credit JAZ
    (single recursive `invoke` in a Python REPL), Freehand (the bitter lesson for harnesses: lean
    surface, transparent state, live meter), DHH & [Omarchy](https://omarchy.org/) (malleable AI
    tools), and [ini](https://github.com/adrianmatias/ini) + sovereign decoupling.
- **Deltas & proof:** `README.md` 184 → 207 LOC (`+23`); zero code changes; `uv run python -m ci gates`
  **13/13 green** (44/44 tests passing).

## close round 20: commit, push rounds 17–20, credit phi in its own README (compress)

Completed `log/mat.md:133-135`:

- **Committed and pushed rounds 17–20 to `main`** (GIF/screenshots + README restructure + worker
  stdio isolation + TUI trace-preview fixes), with `.githooks/pre-push` gating `main` on the exact
  pushed commit.
- **The Gödelian angle in the README:** the thesis, TUI section and lineage were written by `phi`
  running in `phi`'s own repository (rounds 17–19), and the README now says exactly that as an
  aside under its opening claim — *the account it gives is always shorter than the account* —
  stated precisely enough to be checkable in `git log`, never explained away.
- **Deltas & proof:** `README.md` 207 → 210 LOC (`+3`); `uv run python -m ci gates` **13/13 green**
  (44/44 tests passing); `now.md` rewritten; conjectures unchanged (`c1`–`c3` open, `c4` promoted).


# 2026-12-10

## live steering, flight-panel actions, runtime self-awareness, delegation hints & CLI model discovery (expand → compress)

Completed `log/mat.md:137-150` and `log/ext.md` latest entry (grounded in `/session 20261210-110813-f62c`
and live `agy models` / `gemini --list-models` probes):

- **Live steering (`src/phi/hooks/base.py`, `src/phi/runtime/engine.py`, `src/phi/tui/{terminal,interrupt,activity,app}.py`):**
  - Added thread-safe root steering queue (`steer`, `drain_steering`, `pending_steering`) to
    `InterruptController`; `InterruptHook` drains at `MODEL_ENTER` and `INVOKE_EXIT` (never
    hijacking `depth > 0` children, preserving KV-cache prefix invariance, and intercepting premature
    `done()`).
  - Disabled `termios.IXON` in `KeyReader` so `Ctrl+S` (and `s` while paused) triggers inline
    `steer> ` capture via `InterruptWatcher` and `TuiApp._prompt_steer`.
- **Two-row pinned `FlightPanel` + clear labels (`src/phi/tui/{panel,render,activity}.py`):**
  - Renamed cryptic columns next to `cache` from `del N` / `#xxxx` to `deleg N` / `sess:xxxx` (plus
    `steer:N` when queued).
  - Expanded `FlightPanel` to two DECSTBM-pinned rows: telemetry bar on `rows - 1` and a live
    action-hint bar on `rows` showing `Ctrl+S steer · Esc/Ctrl+P pause · Ctrl+O zoom · Ctrl+X kill kids · Ctrl+C stop · Ctrl+\ kill`
    during execution (and `PAUSED:` / `STEER:` / idle hints otherwise).
- **Runtime self-awareness & parallel `swarm()` guidance (`src/phi/runtime/engine.py`, `src/phi/backends/registry.py`):**
  - Bound `phi_model` and `phi_backends` into every REPL namespace and added
    `Runtime: active model = <spec> | ready backends = <list>` to initial user prompts so agents
    know their own identity and never invoke their own family as a "cross-family critic".
  - Updated `SYSTEM_PROMPT` to direct 3+ independent web/search/analysis tasks into parallel
    `swarm(tasks, max_workers=4)` / `ThreadPoolExecutor` and enforce `provider:model` (`:`) syntax.
- **Delegation inspection visibility (`src/phi/tui/{activity,render,app,commands}.py`):**
  - Live child traces now print `#run_id` plus a dedicated non-clipping
    `inspect: /delegations <id> · /nav` line.
  - Post-run completion renders `TuiRenderer.delegations_summary()` listing every recorded child
    with `#id`, depth, model, turns, tokens, task preview, and `/delegations <id|#>` / `/nav`.
- **CLI model catalog, live discovery & auth diagnostics (`src/phi/backends/{cli,registry}.py`):**
  - Populated `MODEL_CATALOG` with real `gemini-cli` (`auto`, `gemini-2.5-pro`, `gemini-3.5-flash`,
    `gemini-3.1-flash-lite`), `agy-cli` (`gemini-4-neon-high`/`xhigh`, `carbon`, `hydrogen`,
    `claude-opus-5-5-high`, `claude-sonnet-5-5-high`), `claude-cli`, and `codex-cli` presets.
  - Added `CliBackend.parse_models_output` and `discover_models` (`agy models`, `gemini --list-models`)
    merged and cached in `BackendRegistry.models_for`; fixed `agy-cli` login to `agy login`.
  - Extracted JSON `error.message` cleanly on CLI failures (no mid-JSON truncation) and appended an
    actionable `phi auth login <provider>` hint on exit-41 / auth errors.
- **Deltas & proof:** `src/phi/` 6,924 → 7,205 LOC (`+281`), `tests/` 2,227 → 2,448 LOC (`+221`,
  47/47 behaviour tests passing), `README.md` 211 → 214 LOC (`+3`), `wiki/learnings.md` 110 → 113 LOC
  (`+3`, budget 160), `domain.md` regenerated. `uv run python -m ci gates` **13/13 green**.


## fix FlightPanel zoom/resize scrambling and add Ctrl+T live delegation inspector (expand → compress)

Completed `log/mat.md:151-154` and `log/ext.md` screenshot (`Pasted image 20261210133116.png`):

- **Root-cause fix for terminal zoom/scroll render scrambling (`src/phi/tui/{panel,render,activity,app}.py`):**
  - Diagnosed three compounding VT100 bugs from the screenshot: `_on_winch` wrote `DECSTBM`
    (`\x1b[1;bottomr`) directly inside the signal handler without `\x1b7…\x1b8` (homing the cursor
    to `1;1` so output collided with prior bars), never cleared the old panel rows on zoom-out
    (stamping repeated frozen bars mid-screen), and `.ljust(width)` reverse-video padding reflowed
    into stepped half-bars on zoom-in, while `TuiApp._write` raced with spinner ticks.
  - Made `_on_winch` async-signal-safe (`_resize_pending = True`), added `_sync_geometry_locked()`
    to wipe old rows first, restore or clamp cursor cleanly across `DECSTBM`, and wrap redraws in
    Synchronized Output (`\x1b[?2026h` / `\x1b[?2026l`).
  - Removed `.ljust(width)` trailing-space padding from `flight_panel()` and `action_bar()`, and
    serialized all scrolling output through `FlightPanel.write()`.
- **Live in-flight delegation inspection (`src/phi/hooks/base.py`, `src/phi/tui/{activity,interrupt,app,render}.py`):**
  - Added thread-safe `TraceHook.snapshot()` and generalized `ActivityHook.set_modal(mode)` to
    buffer incoming live trace lines while an inline modal (`steer` or `inspect`) is open and flush
    them cleanly on exit.
  - Added `Ctrl+T` (`\x14`, or `d` while paused) via `WatcherCallbacks` / `TuiApp.inspect_live()`
    to browse and inspect currently **running** (`● running`) and **completed** (`✓ done`)
    delegated/swarm children (and recent root turns) mid-run without stopping background agents.
- **Deltas & proof:** `src/phi/` 7,205 → 7,372 LOC (`+167`), `tests/` 2,448 → 2,624 LOC (`+176`,
  48/48 behaviour tests passing), `README.md` 214 → 216 LOC (`+2`), `wiki/learnings.md` 113 → 119
  LOC (`+6`, budget 160), `domain.md` regenerated. `uv run python -m ci gates` **13/13 green**.


## golden-spiral visual identity: TUI launch intro, unified φ iconography, and README assets (expand → compress)

Completed `log/mat.md:156-163`:

- **Golden-spiral TUI intro & unified iconography (`src/phi/tui/{spiral,markdown,render,activity}.py`, `src/phi/cli/main.py`):**
  - Created `GoldenSpiral` and `Glyphs` (`src/phi/tui/spiral.py`) as the single source of truth for
    `φ = 1 + 1/φ` terminal geometry and glyphs: recursively subdivides a golden rectangle into
    tangent quarter-circle arcs rasterized onto a 2×4 Unicode Braille sub-pixel grid inside a
    golden-cut notched frame (`╭…┬…╮` / `┤` / `╰…┴…╯`).
  - Added `Theme.gold` (`\x1b[1;33m`) and upgraded `TuiRenderer.banner()` to render the framed
    golden spiral beside `φ phi`, `φ = 1 + 1/φ`, commands, keys, live hotkeys, and active session
    spec (gracefully collapsing to a compact header below 72 columns).
  - Unified TUI icons onto `GLYPHS`: quarter-circle spiral spinner `("◜", "◠", "◝", "◞", "◡", "◟")`,
    `φ ready` FlightPanel badge, `φ` thinking glyph, gold `▸ ` prompt chevron, and `φ>` answer
    prefix; refined `phi --help` description with `φ`.
- **Golden-spiral vector/raster identity & refreshed README surfaces (`assets/`, `README.md`):**
  - Built mathematically exact golden-spiral SVGs and raster icons: `assets/phi-mark.svg`,
    `assets/phi-icon.png` (512×512), `assets/phi-icon-64.png` (64×64), `assets/phi-icon-mono.svg`,
    `assets/phi-banner.svg` (hero header), and `assets/phi-architecture.svg` (self-similar golden
    subdivisions mapping `invoke` → `delegate & swarm` → `Hook | Hook` → `Backend` → `done(value)`).
  - Regenerated `assets/phi-tui-live.png`, `assets/phi-tui-picker.png`, and `assets/phi-tui-demo.gif`
    from live `TuiRenderer` output (showing the golden-spiral intro, new `φ` icons, and two-row
    pinned `FlightPanel`) while reducing total `assets/` footprint (`880 KB → 792 KB`).
  - Embedded the banner, fractal architecture diagram, and visual-identity table in `README.md`.
- **Deltas & proof:** `src/phi/` 7,372 → 7,558 LOC (`+186`, +2 public value classes `Glyphs` and
  `GoldenSpiral`), `tests/` 2,624 → 2,656 LOC (`+32`, 49/49 behaviour tests passing), `README.md`
  216 → 232 LOC (`+16`), `assets/` 880 KB → 792 KB (`-88 KB` net with +6 identity assets),
  `domain.md` regenerated. `uv run python -m ci gates` **13/13 green**.


## close round 24: commit and push rounds 21–24 (compress)

Completed `log/mat.md:165-167`:

- **Ignored local Obsidian paste captures (`.gitignore`):** added `Pasted image *.png` alongside
  `.obsidian/` so ad-hoc pasted screenshots referenced in `log/ext.md` stay local instead of
  polluting the repository root.
- **Committed and pushed rounds 21–24 to `origin/main`** (live `Ctrl+S` steering, two-row
  `FlightPanel` + resize fix, `Ctrl+T` live delegation inspector, runtime self-awareness, CLI
  model discovery, and golden-spiral visual identity + assets/README), gated by
  `.githooks/pre-push`.
- **Deltas & proof:** `.gitignore` `+1` line; `now.md` rewritten; `uv run python -m ci gates`
  **13/13 green** (49/49 behaviour tests passing); conjectures unchanged (`c1`–`c3` open, `c4`
  promoted).
