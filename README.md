# phi

Minimal, near-native, malleable AI harness in Python 3.14 + Pydantic.

One recursive primitive — `invoke` — over a subprocess-isolated Python REPL, dynamic `scope`,
composable typed-effect `Hook`s, and a unified `Backend` protocol spanning direct HTTP APIs and
sanctioned subscription-backed CLIs (`agy`, `gemini`, `claude`, `codex`).

## quickstart

Install once so plain `phi` is available on `PATH` from any repository:

```bash
uv sync
uv tool install --editable .   # puts `phi` on PATH globally
```

Configure at least one provider (open-weight models lead by default):

```bash
phi auth                       # show all providers, active sources, and <unset> slots
phi auth set deepseek          # stores key in ~/.config/phi/credentials.json (0600)
phi auth set openrouter        # or pipe: pass show openrouter/api | phi auth set openrouter --stdin
phi auth login agy-cli         # run official vendor CLI login (also: claude-cli, codex-cli, gemini-cli)
```

Launch the interactive TUI from any directory with plain `phi`:

```bash
phi                            # start a fresh TUI session (open models first)
phi -l                         # resume the most recent saved session with tail preview
phi --session prev             # resume by alias (`last`, `prev`, `-`, `#`), ID, dir, branch, or title
phi --backend deepseek:deepseek-flash --effort high
```

> Environment variables (`DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY`, `GEMINI_API_KEY`,
> `OPENAI_API_KEY`) override `~/.config/phi/credentials.json`. Set `PHI_BACKEND=provider[:model]`
> to pin your default startup model.

## interactive TUI guide (`phi`)

### pinned flight panel

On a TTY, `phi` pins a live single-line status bar to the bottom row (via VT100 scroll margins,
automatically resizing with your terminal):

```text
 ⠋ ◈ thinking t2 1.8s [normal] │ phi (main) │ deepseek:deepseek-flash │ medium │ tok 14.2k │ ctx 1.4% [----------] │ cache 98% │ #a3f1
```

It shows live activity and zoom level, current `dir (branch)`, active `provider:model`, reasoning
effort, cumulative tokens, context-window fill, KV-cache hit rate, delegated run count, and short
session ID.

### slash commands

Type `/` for live prefix-matching suggestions and press `Tab` to complete or cycle.

| command | aliases | what it does |
|---|---|---|
| `/select` | `/pick` | Interactive picker for provider (open-first), model (or custom slug), and effort |
| `/model [provider[:model]]` | `/models` | Pick or switch active model immediately |
| `/effort [low\|medium\|high\|max]` | `/reasoning` | Pick or change reasoning effort |
| `/nav [sessions\|delegations]` | `/agents`, `/browse` | Jump across the active session, delegated child runs, and saved sessions |
| `/session [last\|prev\|new\|query]` | `/sessions` | Pick, search (by title, dir, branch, file, or ID), resume, or start a fresh session |
| `/title [text]` | — | Show or pin a descriptive session title (auto-derived otherwise) |
| `/tail [N]` | — | Show the last `N` exchanges of the current session (default `3`) |
| `/trace [turn#]` | `/inspect`, `/obs` | Zoomable hierarchical execution tree of root turns and delegations |
| `/zoom [compact\|normal\|verbose]` | — | Set live execution detail (`0`/`1`/`2`); also toggled live with `Ctrl+O` |
| `/delegate <task>` | — | Run one scoped child invocation and record it in the session |
| `/swarm <t1> ; <t2> [; ...]` | — | Run independent child tasks in parallel and record every child |
| `/delegations [id\|#]` | `/tree`, `/children` | List or interactively inspect delegated and swarm child runs |
| `/turns [N]` | — | Show or set max REPL turns per prompt (default `120`; prompts to continue at limit) |
| `/timeout [seconds]` | — | Show or set per-turn REPL timeout in seconds (default `300`) |
| `/stats` | — | Show title, workspace, tokens, context fraction, cache hit (overall + last turn), and files |
| `/auth` | — | Show exhaustive provider auth status and `<unset>` slots |
| `/compact` | — | Clear the raw KV-cache message prefix while keeping exchange summaries |
| `/clear` | — | Reset exchanges, delegations, and stats in the current session |
| `/help`, `/keys` | — | Print slash commands, editor shortcuts, and interrupt hotkeys |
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
| `Ctrl+C` / `Ctrl+D` | prompt | Cancel current input line / exit `phi` on an empty line |
| `Ctrl+O` | running | Cycle live observability zoom (`compact` → `normal` → `verbose`) |
| `Ctrl+P` or bare `Esc` | running | Pause or resume the active run cleanly (`r` / `Enter` also resumes) |
| `Ctrl+X` | running | Cancel delegated / swarm children while keeping the root session alive |
| `Ctrl+C` | running | Stop the current turn cleanly and preserve partial telemetry |
| `Ctrl+C` ×2 or `Ctrl+\` | running | Emergency hard-kill all active REPL processes immediately |

### prompt caching & session persistence

- **97–99% KV-cache hits:** `phi` loads byte-invariant static workspace anchors (`AGENTS.md`,
  `objective.md`, `foundation.md`, `domain.md`, `code-standard.md`) into the system prefix and
  preserves `SessionRecord.messages` strictly append-only across turns, follow-up prompts, resumes,
  and child delegations. Use `/compact` to reset the prefix, or set `PHI_NO_ANCHOR_CACHE=1` to
  disable anchor preloading.
- **Sessions:** stored atomically under `${XDG_STATE_HOME:-~/.local/state}/phi/sessions/` (override
  with `PHI_SESSIONS_DIR`), tagged with working directory, git branch, descriptive title, status,
  referenced `@files`, and full turn/delegation traces.

## non-interactive CLI & auth

```bash
phi backends                                 # list HTTP and CLI backends in open-first order (--json)
phi auth status --json                       # machine-readable auth status (never prints secrets)
phi auth rotate deepseek                     # rotate a stored key (refuses an identical secret)
phi auth remove openai                       # delete a stored key
phi run "Compute the 12th Fibonacci number" --backend deepseek:deepseek-flash --json
```

## Python SDK

```python
from phi import BudgetPool, RecursionLimit, ReturnType, TraceHook, delegate, invoke, scope, swarm
from phi.backends import BackendRegistry

backend, model = BackendRegistry().resolve("deepseek:deepseek-flash")
guards = RecursionLimit(3) | BudgetPool(max_turns=12) | TraceHook()
with scope(backend=backend, model=model, hooks=(guards,)):
    answer = invoke(
        "Compute the factorial of 10 in Python and pass it to done().",
        hooks=(ReturnType(int),),
    )
    parts = swarm(["Summarize file A", "Summarize file B"], max_workers=2)
    review = delegate("Synthesize the summaries", inputs={"parts": parts})
```

## principles

- **Composition over frameworks:** orthogonal primitives (`invoke`, `scope`, `Hook` with `|`,
  `Backend`, `delegate`, `swarm`) compose without graph DSLs or plugin trees.
- **Fractal recursion:** `delegate` and parallel `swarm` are first-class REPL builtins built on
  recursive `invoke(...)`, with inspectable child sessions (`/delegations`, `/trace`).
- **Open models first (`open > performant`):** open-weight models (`deepseek-flash`,
  `deepseek-v4-pro`, OpenRouter open models, local Ollama/vLLM) lead the default catalog;
  proprietary APIs and official CLIs swap in cleanly via the same protocol.
- **Clean process isolation:** LLM-generated Python runs in a child worker
  (`code.InteractiveInterpreter`) over typed Pydantic JSON lines — zero `eval`/`exec` in the host
  process, killable on timeout or interrupt.
- **State transparency:** inputs, scoped bindings, turn `transcript`, and delegated child runs are
  first-class and inspectable.

## development & quality gates

```bash
uv run python -m ci gates          # all 13 deterministic gates
uv run python -m ci gates --prove  # verify every gate rejects its planted defect
uv run python -m ci domain --write # re-render domain.md ontology from AST
uv run pytest                      # behaviour test suite alone
```
