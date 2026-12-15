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

- **Code is the action space — avoid intermediate checkpoints.** The model runs plain Python inside
  a subprocess worker (`code.InteractiveInterpreter` on private `O_CLOEXEC` JSON-line pipes — zero
  `eval`/`exec` in the host process), exposed over HTTP APIs as a single native `python(code)` tool
  preserving interleaved thinking (with markdown fallback on CLI backends), and finishes with
  `done(value)`. Like Spark avoiding eager intermediate checkpoints so the optimizer sees a wider
  query plan, chaining reads, transforms, assertions, and formatting into one Python stage avoids
  unnecessary LLM turn barriers.
- **Recursion replaces orchestration.** `delegate(..., effort=...)` and parallel
  `swarm(..., effort=...)` are just recursive `invoke` calls inside the same REPL, inheriting
  dynamic `scope` bindings, hooks, and metacognitive state (`phi_task` contract, live `phi_state`
  turn/token/USD meter, `phi_host_python`, `phi_backends`) so the model can route low effort to
  bulk fan-out and high effort or a second model family to verification.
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
    parts = swarm(["Audit module A", "Audit module B"], effort="low", max_workers=2)
    summary = delegate("Synthesize findings", effort="high", inputs={"parts": parts})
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
    prefix, and it self-compacts only once it nears the model's context window; `PHI_NO_ANCHOR_CACHE=1`
    opts out).
  - **Persistent workspace-aware sessions & deterministic gates:** sessions save atomically under
    `${XDG_STATE_HOME:-~/.local/state}/phi/sessions/` (`PHI_SESSIONS_DIR` to override) with working
    directory, git branch, descriptive title, status, `@files`, and full execution traces; `phi`
    itself is guarded by `ini`'s 13 deterministic gates, including AST-rendered
    [domain.md](domain.md) ontology and `--prove` mutation witnesses.

---

## the naked-harness bet & held-out evidence

A harness is a temporary scaffold: whatever the current model cannot do alone, the harness must do
for it, and each model upgrade deletes part of that job. So the bet behind `phi` is that a **lean**
harness absorbs model gains better than a feature-rich one — the same arc [Omarchy](https://omarchy.org/)
makes for software, and the one Jack Dorsey named when he called harnesses a temporary solution to
incipient model capabilities.

We tested it on a **234-run held-out benchmark** (never tuned on) against the five harnesses mat uses
— DeepSeek's own `dsh`, `pi`, `freehand`, `hermes`, `jaz` — on real work (apps, data science,
ML/OOF, agentic dev, applied SWE), full report in
[`wiki/benchmarks/2026-12-14-oof-benchmark.md`](wiki/benchmarks/2026-12-14-oof-benchmark.md):

| harness | pass | turns | total tokens | USD |
|---|---:|---:|---:|---:|
| **`phi`** (Round 2, unseen 10 tasks) | **10/10** | **45** | **248k** | **$0.0661** |
| `dsh` (DeepSeek's harness, 443-package Cordis tree) | 10/10 | 66 | 1.26M | $0.0924 |
| `pi` | 10/10 | 45 | 394k | $0.0438 |
| `freehand` | 10/10 | 50 | 468k | $0.0570 |
| `hermes` | 10/10 | 98 | 2.36M | $0.1170 |

The lean harness wins on **tokens and clean turns** — `5.1×` fewer tokens than `dsh`, `9.5×` fewer
than `hermes` — and no harness wins on accuracy at all: the extra machinery costs context, not
correctness. A **second frozen fold** (10 more tasks, run after this one) told the same story
from the other side: every arm hit `10/10`, so accuracy was at the ceiling and the only signal
left was cost — `phi` needed **38 turns / 91.6k tokens** against `hermes` `1.0M` (`10.95×`) and
`dsh` `744k` (`8.12×`), while a real multi-turn TUI session recorded a **99.2% KV-cache hit**
over 30.5M input tokens ([`wiki/benchmarks/round-3-results.md`](wiki/benchmarks/round-3-results.md)).
A **third fold** answered the saturation complaint with a new design — **planted defects**: eight
modules with exactly one subtle semantic bug, two clean controls, every variant passing lint,
type-check and the visible tests. All five harnesses caught **8/8 defects and left both controls
untouched** ([`wiki/benchmarks/round-4-results.md`](wiki/benchmarks/round-4-results.md)) — the eval,
not the harness, is the limiting factor now, and the next fold has to be compositional or
LLM-judged.
A **fourth fold** raised the bar to **compositional** defects (a bug visible only when two
methods of a 110–140 line module are used together) and got the same answer: every arm
7/7 ([`wiki/benchmarks/round-5-results.md`](wiki/benchmarks/round-5-results.md)). What moved
was cost — `freehand` spent `0.35×` `phi`'s tokens because `phi` verifies its own fix
(15 turns on one task, 10 on a control with nothing wrong). A **fifth fold** went long-horizon — three multi-module packages built from a written spec
(a tiny expression language, an HTTP request router, a sqlite migration runner; 50 checks
total) — and every harness still passed 3/3, so no cost comparison is recorded from it
(`wiki/benchmarks/round-6-results.md`). Six folds in a row saturate on accuracy; the next one
is LLM-judged on work that has no ground truth
([`wiki/benchmarks/eval-design.md`](wiki/benchmarks/eval-design.md)).
Why fewer tokens and a 99% cache can still cost more — output is $0.60/M against $0.015/M
cached, and `phi`'s batched turns are wide (`2,207` output tokens/turn in Round 6) — is worked
out with the numbers in [`wiki/cost-anatomy.md`](wiki/cost-anatomy.md).
A **sixth fold** raised the class again — repo-level and agentic repos (12-13 files each,
generated by a *different* model family, `gemini-4-neon-xhigh`): still **3/3 for every
harness** (`wiki/benchmarks/round-7-results.md`). Seven folds saturate; the deterministic
code axis is exhausted within this model generation, which is the measurement, not a
failure of the harness.
The public boards are **not** saturated — Terminal-Bench 4.1 spreads 71.2%→0% and OpenRouter's
τ²-Bench Airline 80%→12% — but they rank **models**, not harnesses: no model on the board appears
under two different agents ([`wiki/benchmarks/public-benchmarks.md`](wiki/benchmarks/public-benchmarks.md)).
To compare harnesses on non-saturated work, we plugged `phi` into **Harbor** under rootless Docker
and paired it with a frozen open-ended real-work benchmark (**R6-J**).

### the eval climb: Terminal-Bench, CoT amnesia, R6-J & the Spark principle

Four rounds of error inspection on non-saturated tasks (all on the same model,
`deepseek:deepseek-flash`, standardized `$0.15 / $0.015 / $0.60` per 1M tokens) overturned our
first hypothesis and clarified where code-mode wins and where it leaks:

| milestone | task / fold | comparator (`pi` high) | `phi` | what changed & why |
|---|---|---:|---:|---|
| 1. First real split | TB Slice 1 (`n=3`) | **1/3** (`vf2` `7,620x`, `$0.282`) | 0/3 (`$0.725`, `4×–9.3×` out) | `phi` had **98.5%–98.8% cache hit** — not a cache bug; `role="user"` cleared DeepSeek `reasoning_content` every turn (CoT amnesia) |
| 2. Native `python(code)` (`c11`) | TB Slice 1 (`n=3`) | `$0.51` total | **`-71%` out (`3.46×`), `-63%` wall (`2.67×`)** | Single native `python(code)` tool + `Role.TOOL` + replayed `reasoning_content`; `gsea` beat `pi` (`$0.022` vs `$0.025`, `11/16` vs `10/16`); `vf2` speed passed (`5,911x`) |
| 3. Host Python ABI (`phi_host_python`) | TB `vf2-speedup-networkx` | `60/60`, `7,620x`, `199.5k` out, `$0.282` | **`60/60`, `9,046x` (+19%), `198.3k` out, `$0.304`** | Exposed host Python 3.12 beneath `uv tool`'s isolated Python 3.14; fewer output & reasoning tokens than `pi`; `effort=low` hit **`9,974x` for `$0.177`** (`52/60`) |
| 4. Open-ended real work (R6-J) | 4 tasks, 2 blind families | **65/80** (`3/4` gate, `39` turns) | 48/80 (`2/4` gate, `100` turns) | `phi-high` **tied or beat `pi-high` on all 3 completed tasks** (`15/15`, **`18/17`**, **`15/14` G4 / `19/13` C5.5**); two `max_turns=40` stalls exposed `8 KB` read clipping overfit to 50-line OOF toys (`→ 32 KB`) |

Key lessons that now shape `phi`'s core ([`wiki/harness-decay.md`](wiki/harness-decay.md),
[`wiki/cost-anatomy.md`](wiki/cost-anatomy.md), [`wiki/conjectures.md`](wiki/conjectures.md)):

1. **Wire protocol matters more than tool count (`c11`, promoted):** keeping the REPL as **one**
   native `python(code)` tool preserves interleaved CoT across `role="tool"` turns without turning
   `phi` into a 20-tool framework.
2. **Small-dataset overfitting cuts both ways:** `8 KB` observation pruning saved 47% on 50-line
   OOF scripts, then quietly sabotaged 24 KB repo files by forcing 4–5 pagination turns per file.
   Blind cross-family judging on R6-J (`gemini-4-neon-high` + `anthropic/claude-sonnet-5.5`,
   **`96.7%` within-`±1` agreement**) exposed the bottleneck immediately — and showed why judges
   with executable verification catch subtle arithmetic drift text-only judges miss.
3. **The Spark principle — avoid intermediate LLM checkpoints (`c12`, active):** in Apache Spark,
   intermediate checkpoints insert barriers that block whole-query optimization. In an agent
   harness, **every LLM turn is a checkpoint barrier**: tiny 1-line scripts or narrow stdout caps
   force eager materialization, drop cross-step fusion, and pay quadratic `O(T²)` cached-prefix
   replay. Raising observation width to `32 KB` (`24K/6K`), exposing live metacognitive state
   (`phi_task`, `phi_state`, `phi_host_python`), and routing per-child `effort=` let the model fuse
   read → transform → verify → render stages inside Python. Slice 1 (`n=3`) is retired as a tuning
   target; `c12`'s two-sided falsifier is now tested on an unseen 10-task Terminal-Bench Slice 2
   ([`wiki/benchmarks/terminal-bench-slice2-fold.md`](wiki/benchmarks/terminal-bench-slice2-fold.md))
   and post-`32K` R6-J ([`wiki/benchmarks/r6-j-results.md`](wiki/benchmarks/r6-j-results.md)).

Full evidence ledger:
[`terminal-bench-slice1-results.md`](wiki/benchmarks/terminal-bench-slice1-results.md) ·
[`r6-j-results.md`](wiki/benchmarks/r6-j-results.md) ·
[`terminal-bench-slice2-fold.md`](wiki/benchmarks/terminal-bench-slice2-fold.md) ·
[`wiki/harness-decay.md`](wiki/harness-decay.md) ·
[`wiki/cost-anatomy.md`](wiki/cost-anatomy.md).

The loop that produces those numbers is reproducible: `skills/autoresearch/SKILL.md` (one change per
round, one frozen fold, keep only what the numbers keep) with
`skills/autoresearch/scripts/oof_score.py` (pass rate with its Wilson interval, tokens, cost, paired
deltas).

---

## CLI flags & development

```bash
phi -l                                       # resume latest saved session
phi --session prev                           # resume by alias (`last`, `prev`, `-`, `#`), ID, dir, branch, or title
phi --backend deepseek:deepseek-flash --effort high
phi backends                                 # list HTTP and CLI backends in open-first order (--json)
phi auth                                     # show all auth options, active sources, and <unset> slots
phi auth rotate deepseek                     # rotate stored key (also supports --stdin piping)
phi run "Compute the 12th Fibonacci number" --json --max-usd 0.25 --progress-file /tmp/phi.jsonl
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
