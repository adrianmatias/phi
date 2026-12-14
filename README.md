![phi — golden spiral recursive AI harness](assets/phi-banner.svg)

# phi

> *The `phi` that can be fully stated in a README is not the full `phi`.*

A near-native Python harness built around one recursive primitive — `invoke` — named for the golden
ratio (`φ = 1 + 1/φ`), where one self-referential rule generates the fractal geometry of the golden
spiral. `pydantic` and `rich` are its only runtime dependencies; built with and works naturally alongside
[ini](https://github.com/adrianmatias/ini).

*The thesis, the TUI section and the lineage below were written by `phi` running in `phi`'s own
repository — the nearest witness a system can offer about itself: the account it gives is always
shorter than the account.*

---

## start in 10 seconds

```bash
uv tool install git+https://github.com/adrianmatias/phi   # installs `phi` globally (uv fetches Python 3.14 automatically)
phi                                                        # launches the TUI right away
```

Want to try it without installing?

```bash
uvx --from git+https://github.com/adrianmatias/phi phi
```

`phi` auto-detects any existing API key (`DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY`, `GEMINI_API_KEY`,
`OPENAI_API_KEY`), installed official CLI (`agy`, `gemini`, `claude`, `codex`), or local
Ollama/vLLM server — open-weight models first. To store a key once (0600,
`~/.config/phi/credentials.json`):

```bash
phi auth set deepseek          # or: phi auth set openrouter / phi auth login agy-cli
```

<details>
<summary>Don't have <code>uv</code> yet, or hacking on a local clone?</summary>

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh            # install uv once
git clone https://github.com/adrianmatias/phi && cd phi
uv tool install -e .                                       # editable global `phi`
```

</details>

---

## the code thesis

Most agent harnesses grow into frameworks: JSON tool-calling schemas, graph DSLs, plugin registries,
and opaque memory layers. Standing directly on the minimalist turn opened by
[JAZ](https://jaz-lang.ai/) and [Freehand](https://github.com/microsoft/FreeHand), `phi` bets on
**one recursive primitive (`invoke`) driving an isolated Python REPL** — and takes minimization one
step further into **sovereign decoupling**.

- **Code is the action space.** The model writes plain Python inside a subprocess worker
  (`code.InteractiveInterpreter` on private `O_CLOEXEC` JSON-line pipes — zero `eval`/`exec` in the
  host process) and finishes with `done(value)`.
- **Recursion replaces orchestration.** `delegate(...)` and parallel `swarm(...)` are just recursive
  `invoke` calls inside the same REPL, inheriting dynamic `scope` bindings and hooks.
- **Constraints compose algebraically.** Depth limits, shared budgets, typed return validation,
  tracing, and multi-level interrupts are plain `Hook`s combined with `|`.
- **One backend protocol, open models first.** Direct HTTP APIs (`deepseek`, `openrouter`, `local`,
  `gemini-api`, `openai`) and official subscription CLIs (`agy-cli`, `gemini-cli`, `claude-cli`,
  `codex-cli`) swap through a single `complete()` interface.

![phi golden-spiral self-referential architecture](assets/phi-architecture.svg)

```python
from phi import BudgetPool, RecursionLimit, ReturnType, TraceHook, delegate, invoke, scope, swarm
from phi.backends import BackendRegistry

backend, model = BackendRegistry().resolve("deepseek:deepseek-flash")
guards = RecursionLimit(3) | BudgetPool(max_turns=12) | TraceHook()

with scope(backend=backend, model=model, hooks=(guards,)):
    answer = invoke("Compute 10! in Python and call done().", hooks=(ReturnType(int),))
    parts = swarm(["Audit module A", "Audit module B"], max_workers=2)
    summary = delegate("Synthesize findings", inputs={"parts": parts})
```

---

## the TUI (`phi`)

Open plain `phi` in any directory to launch into the golden-spiral intro (`φ = 1 + 1/φ`) and
interactive loop — or `phi -l` to pick up your last session with a tail preview.

![phi interactive TUI walkthrough](assets/phi-tui-demo.gif)

### live execution, delegation, and Markdown

Every prompt prints an immediate start-of-run verification block (task, active model/effort, and
latest-section previews for any `@file` references like `@log/mat.md`) before turn 1 begins.
Root turns and delegated children stream into a live indented tree you can zoom mid-run with
`Ctrl+O` (`compact` → `normal` → `verbose`), inspect live while running with `Ctrl+T` (`d` when
paused), steer live with `Ctrl+S`, or browse afterward with `/trace` and `/delegations`.
The bottom two rows stay pinned via VT100 scroll margins (`DECSTBM`), resizing cleanly with your
terminal: the telemetry bar shows live activity, `dir (branch)`, `provider:model`, effort, tokens,
context-window fill, KV-cache hit rate, delegation count (`deleg`), and short session ID (`sess:`),
while the action bar underneath displays live execution hotkeys (`Ctrl+S` steer, `Ctrl+T` inspect,
`Esc`/`Ctrl+P` pause, `Ctrl+O` zoom, `Ctrl+X` kill kids, `Ctrl+C`/`Ctrl+\` stop/kill).

![phi live trace, delegation, Markdown rendering, and pinned flight panel](assets/phi-tui-live.png)

### open-first model switching & `@` file completion

Type `/` for live prefix-matching commands, `/select` to walk provider → model → effort with arrow
keys (open-weight models first, plus custom slugs), and `@folder/file` anywhere in a prompt to
complete workspace paths and attach them to the turn.

![phi open-first /select model picker and live @folder/file completion](assets/phi-tui-picker.png)

### slash commands

| command | aliases | what it does |
|---|---|---|
| `/select` | `/pick` | Interactive picker for provider (open-first), model (or custom slug), and effort |
| `/model [provider[:model]]` | `/models` | Pick or switch active model immediately |
| `/effort [low\|medium\|high\|max]` | `/reasoning` | Pick or change reasoning effort |
| `/nav [sessions\|delegations]` | `/agents`, `/browse` | Jump across active session, delegated child runs, and saved sessions |
| `/session [last\|prev\|new\|query]` | `/sessions` | Pick, search (title, dir, branch, file, or ID), resume, or start fresh |
| `/title [text]` | — | Show or pin a descriptive session title (auto-derived otherwise) |
| `/tail [N]` | — | Show the last `N` exchanges of the current session (default `3`) |
| `/trace [turn#]` | `/inspect`, `/obs` | Zoomable hierarchical trace of root turns and delegated children |
| `/zoom [compact\|normal\|verbose]` | — | Set live observability level (`0`/`1`/`2`); also toggled live via `Ctrl+O` |
| `/delegate <task>` | — | Delegate one scoped child task and record it in the session |
| `/swarm <t1> ; <t2> [; ...]` | — | Run independent child tasks in parallel and record every child |
| `/delegations [id\|#]` | `/tree`, `/children` | List or interactively explore delegated and swarm child runs |
| `/turns [N]` | — | Show or set max REPL turns per prompt (default `120`; prompts to continue) |
| `/timeout [seconds]` | — | Show or set per-turn REPL timeout in seconds (default `300`) |
| `/stats` | — | Show title, workspace, tokens, context meter, cache hit (overall + last turn), files |
| `/auth` | — | Show exhaustive provider auth status and `<unset>` slots |
| `/compact` | — | Clear raw KV-cache message prefix while keeping exchange summaries |
| `/clear` | — | Reset exchanges, delegations, and stats in the current session |
| `/help`, `/keys` | — | Print slash commands, editor shortcuts, and live hotkeys |
| `/exit` | `/quit` | Save session and exit the TUI |

### editor shortcuts & live hotkeys

| key | when | action |
|---|---|---|
| `/` and `@folder/file` | prompt | Live prefix completion for slash commands, arguments, and workspace files |
| `Tab` | prompt | Autocomplete shared prefix or cycle matches |
| `↑` / `↓` | prompt | Navigate persistent history (`~/.local/state/phi/history`) |
| `Ctrl+←` / `Ctrl+→` (`Alt+B`/`F`) | prompt | Jump cursor one word left / right |
| `Home` / `End` (`Ctrl+A`/`E`) | prompt | Jump to start / end of line |
| `Ctrl+W` / `Alt+Bksp` | prompt | Delete word left of cursor |
| `Ctrl+Del` / `Alt+D` | prompt | Delete word right of cursor |
| `Ctrl+U` / `Ctrl+K` | prompt | Clear line before / after cursor |
| `Ctrl+C` / `Ctrl+D` | prompt | Cancel current line / exit `phi` on an empty line |
| `Ctrl+O` | running | Cycle live observability zoom (`compact` → `normal` → `verbose`) |
| `Ctrl+T` (or `d` paused) | running | Open live inspector for running/completed delegated sessions and root turns |
| `Ctrl+S` (or `s` paused) | running | Steer the active run live without aborting (queued as `[User steering]`) |
| `Ctrl+P` or bare `Esc` | running | Pause or resume the active run cleanly (`r` / `Enter` also resumes) |
| `Ctrl+X` | running | Cancel delegated / swarm children while keeping the root session alive |
| `Ctrl+C` | running | Stop the current turn cleanly and preserve partial telemetry |
| `Ctrl+C` ×2 or `Ctrl+\` | running | Emergency hard-kill all active REPL processes immediately |

---

## lineage: minimization, malleable tools & sovereign decoupling

`phi` stands on the shoulders of an explicit lineage — an arc of **minimization**, **malleable
software**, and **sovereign decoupling**:

- **[JAZ](https://jaz-lang.ai/)** (*"Harness as a Language: A Minimalist Agent Framework With
  Maximal Expressivity"*) — showed that a full agent harness collapses into a single recursive
  `invoke` primitive inside a Python REPL with first-class variables, inspectable execution history,
  typed returns, and composable hooks. `phi`'s core loop (`invoke`, `scope`, `Hook`, `transcript`,
  `done(value)`) comes directly from this insight.
- **[Freehand](https://github.com/microsoft/FreeHand)** ([project page](https://microsoft.github.io/FreeHand/),
  *"Freehand: The Bitter Lesson Comes to Agent Harnesses"*,
  [arXiv:2612.02442](https://arxiv.org/abs/2612.02442)) — proved the bitter lesson for harnesses:
  heavy system prompts, dozens of specialized tools, and hidden compaction turn from crutches into
  cages as models improve. Give the model a lean execution surface, transparent state, and a live
  meter (tokens, context, cache, elapsed time), and get out of its way.
- **DHH & [Omarchy](https://omarchy.org/)** — the inspiration for **malleable AI tools**: software
  curated and lean enough that you own it completely and reshape it in place with your agents,
  instead of waiting on a vendor roadmap or fighting an opaque monolith.
- **Sovereign decoupling & [ini](https://github.com/adrianmatias/ini)** — `phi` carries that arc
  one step further by decoupling the loop from any single vendor, proprietary harness, or host
  process:
  - **Open models first, sanctioned plans swappable:** open-weight endpoints (`deepseek`,
    `openrouter`, local Ollama/vLLM) lead by default, while official vendor CLIs (`agy`, `gemini`,
    `claude`, `codex`) and direct APIs swap cleanly behind one `Backend` protocol.
  - **Zero-config static anchor KV caching (`97–99%` hit rate):** built with and works naturally
    alongside [ini](https://github.com/adrianmatias/ini) — in any `ini` workspace, `phi` preloads
    byte-invariant anchors (`AGENTS.md`, `objective.md`, `foundation.md`, `domain.md`,
    `code-standard.md`) once into the system prefix and preserves `SessionRecord.messages` strictly
    append-only across turns, follow-ups, `phi -l` resumes, and delegations (`/compact` resets the
    prefix; `PHI_NO_ANCHOR_CACHE=1` opts out).
  - **Persistent workspace-aware sessions & deterministic gates:** sessions save atomically under
    `${XDG_STATE_HOME:-~/.local/state}/phi/sessions/` (`PHI_SESSIONS_DIR` to override) with working
    directory, git branch, descriptive title, status, `@files`, and full execution traces; `phi`
    itself is guarded by `ini`'s 13 deterministic gates, including AST-rendered
    [domain.md](domain.md) ontology and `--prove` mutation witnesses.

---

## CLI flags & development

```bash
phi -l                                       # resume latest saved session
phi --session prev                           # resume by alias (`last`, `prev`, `-`, `#`), ID, dir, branch, or title
phi --backend deepseek:deepseek-flash --effort high
phi backends                                 # list HTTP and CLI backends in open-first order (--json)
phi auth                                     # show all auth options, active sources, and <unset> slots
phi auth rotate deepseek                     # rotate stored key (also supports --stdin piping)
phi run "Compute the 12th Fibonacci number" --json
```

```bash
uv run python -m ci gates          # all 13 deterministic gates
uv run python -m ci gates --prove  # verify every gate rejects its planted defect
uv run python -m ci domain --write # re-render domain.md ontology from AST
uv run pytest                      # behaviour test suite alone
```

## visual identity

All visual marks derive from one rule: a golden rectangle (`φ : 1`) cut into the largest square it
will hold, repeated. Each square contributes a quarter circle, and because every arc turns about the
corner the previous one stopped on, the arcs form a single continuous spiral — no drawn curve, just
the cascade (`src/phi/tui/spiral.py` in the TUI, SVG/PNG in `assets/`):

| asset | use |
|---|---|
| [`assets/phi-mark.svg`](assets/phi-mark.svg) · [`phi-icon.png`](assets/phi-icon.png) · [`phi-icon-64.png`](assets/phi-icon-64.png) | App icon, repo avatar, Omarchy/desktop launcher, favicon |
| [`assets/phi-icon-mono.svg`](assets/phi-icon-mono.svg) | Transparent golden-spiral vector mark for bars, badges, and docs |
| [`assets/phi-banner.svg`](assets/phi-banner.svg) · [`phi-architecture.svg`](assets/phi-architecture.svg) | Hero header and self-referential fractal architecture diagram |
