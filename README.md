![phi — golden spiral recursive AI harness](assets/phi-banner.svg)

# phi

> *The `phi` that can be fully stated in a README is not the full `phi`.*

A near-native Python harness built around one recursive primitive — `invoke` — named for the golden
ratio (`φ = 1 + 1/φ`), where one self-referential rule generates the fractal geometry of the golden
spiral. `pydantic` and `rich` are its only runtime dependencies; built with and works naturally alongside
[ini](https://github.com/adrianmatias/ini).

`phi` is built in the open — including its living engineering logs ([`log/mat.md`](log/mat.md),
[`log/agt.md`](log/agt.md)), its falsifiable conjecture ledger
([`wiki/conjectures.md`](wiki/conjectures.md)), its cross-family dream sessions
([`wiki/dreams/dream-2026-12-15.md`](wiki/dreams/dream-2026-12-15.md)), and every benchmark run
(wins, ties, and rolled-back refutations alike).

---

## start in 10 seconds

If you already have [`uv`](https://docs.astral.sh/uv/) (Linux, macOS, or Windows):

```bash
uv tool install git+https://github.com/adrianmatias/phi   # installs `phi` + Python 3.14 automatically
phi                                                        # launches the TUI right away
```

Or try it once without installing:

```bash
uvx --from git+https://github.com/adrianmatias/phi phi
```

### quick install by OS (includes `uv` bootstrap)

**Linux & macOS**
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
uv tool install git+https://github.com/adrianmatias/phi
```
*(macOS Homebrew alternative: `brew install uv && uv tool install git+https://github.com/adrianmatias/phi`)*

**Windows (PowerShell)**
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
uv tool install git+https://github.com/adrianmatias/phi
```
> **Windows note:** headless CLI (`phi run`, `phi backends`, `phi auth`) and the Python SDK work natively in PowerShell. The full interactive raw-mode TUI (`phi`) uses POSIX `termios` — run it inside **WSL2** on Windows (Linux and macOS run natively).

### authentication (open-weight models first)

`phi` auto-detects any existing API key (`DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY`, `GEMINI_API_KEY`,
`OPENAI_API_KEY`), installed official CLI (`agy`, `gemini`, `claude`, `codex`), or local
Ollama/vLLM server — open-weight models first. To store a key once (`0600`,
`~/.config/phi/credentials.json`):

```bash
phi auth set deepseek          # or: phi auth set openrouter / phi auth login agy-cli
```

<details>
<summary>Hacking on a local clone</summary>

```bash
git clone https://github.com/adrianmatias/phi && cd phi
uv tool install -e .           # editable global `phi`
```

</details>

---

## the three-vertex thesis

Most agent harnesses grow into frameworks: dozens of bespoke tools, graph DSLs, plugin registries,
and opaque memory layers. Standing on the minimalist turn opened by [JAZ](https://jaz-lang.ai/) and
[Freehand](https://github.com/microsoft/FreeHand), `phi` bets on **one recursive primitive (`invoke`)
driving an isolated Python REPL**, anchored on a three-vertex triangle:

- **Statistical learning (`LLM`)** — let the model do what neural networks do best: synthesis,
  ambiguity resolution, and judgment, over an unencumbered native wire protocol.
- **Symbolic thinking (`harness-agent`)** — offload deterministic work to code, types, AST
  ontologies ([`domain.md`](domain.md)), and 13 deterministic gates instead of prompting the model
  into fragile prose verification.
- **Metacognition (`composition · recursion · graph · REPL · malleability`)** — expose live
  execution state (`phi_state`), a deterministic AST def-use & recursion DAG (`ExecutionGraph` →
  `phi_graph`, tracking both cross-turn and intra-turn `(turn, step)` edges plus explicit
  `stop_reason`), zero-loss output provenance (`transcript[idx]`), and per-child `effort=` routing
  so the model can inspect, compose, and steer its own computation without hidden magic numbers.

How that lands in ~1,800 LOC of core/runtime kernel (~3,800 LOC including all 9 HTTP/CLI backends; measured across `src/phi/{core,runtime,backends}/`):

- **Code is the action space — avoid intermediate checkpoints.** The model runs plain Python inside
  a subprocess worker (`code.InteractiveInterpreter` on private `O_CLOEXEC` JSON-line pipes — zero
  `eval`/`exec` in the host process), exposed over HTTP APIs as a single native `python(code)` tool
  supporting `parallel_tool_calls` and interleaved thinking (with markdown fallback on CLI
  backends). When finished, it replies directly without calling a tool — guarded by a symbolic
  error-tail check that blocks silent claim-done exits after an unresolved REPL error — or calls
  `done(value)` for typed Python returns. Like Apache Spark avoiding eager checkpoints so the
  optimizer sees a wider plan, fusing reads, calculations, edits, and assertions into one Python
  stage avoids unnecessary LLM turn barriers.
- **Recursion replaces orchestration.** `delegate(..., effort=...)` and parallel
  `swarm(..., effort=...)` are just recursive `invoke` calls inside the same REPL, inheriting
  dynamic `scope` bindings, hooks, and metacognitive state (`phi_task`, `phi_state`, `phi_graph`,
  `phi_host_python`, `phi_backends`) with typed `CallbackKind` edges recorded in the live DAG.
- **Constraints compose algebraically.** Depth limits, shared budgets, typed return validation,
  tracing, and multi-level interrupts are plain `Hook`s combined with `|`.
- **One backend protocol, open models first.** Direct HTTP APIs (`deepseek`, `openrouter`, `local`,
  `gemini-api`, `openai`) and official subscription CLIs (`agy-cli`, `gemini-cli`, `claude-cli`,
  `codex-cli`) swap through a single `complete()` interface.

![phi golden-spiral self-referential architecture](assets/phi-architecture.svg)

```python
from phi import (
    BackendRegistry,
    BudgetPool,
    RecursionLimit,
    ReturnType,
    TraceHook,
    delegate,
    invoke,
    scope,
    swarm,
)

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

<details>
<summary>Slash commands, editor shortcuts, and live execution hotkeys</summary>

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

</details>

---

## evidence: Terminal-Bench 5.0 (#1 tie), 8-competitor R8-J & non-parametric autoresearch

A harness is a temporary scaffold: whatever the current model cannot do alone, the harness must do
for it, and each model upgrade deletes part of that job. Our core bet (`c8`) is that a **lean**
harness absorbs model gains better than a feature-rich one. We test that claim on frozen folds
against strong open and mainstream competitors on the **exact same model**, publish failures
alongside wins, and roll back any change that trips its pre-registered falsifier.

### 1. Terminal-Bench 5.0: #1 tie at `-16%` lower cost (5 competitors, public SWE & systems)

Public leaderboards rank models, not harnesses — no model appears twice under different agents. We
connected `phi` to **Harbor** under rootless Docker
([`skills/autoresearch/scripts/phi_harbor_agent.py`](skills/autoresearch/scripts/phi_harbor_agent.py))
and ran head-to-head trials across **8 verifier-clean CPU tasks** from `terminal-bench@5` on the
identical model (`deepseek/deepseek-flash` @ `high`, standardized at `$0.15` uncached in /
`$0.015` cached in / `$0.60` out per 1M tokens —
[`terminal-bench-slice3-results.md`](wiki/benchmarks/terminal-bench-slice3-results.md),
[`56` raw rows](wiki/benchmarks/terminal-bench-slice3.jsonl)):

![phi Terminal-Bench 5.0 5-competitor public benchmark](assets/phi-tb-benchmark.svg)

| rank | harness | category | pass `/8` | valid pass (Wilson 95% CI) | exc | out tok | **total std USD** | sum wall |
|---:|---|---|---:|---|---:|---:|---:|---:|
| **1** | **`phi` (`c17`)** | **ours (1-tool `python` + error guard + `ExecutionGraph`)** | **5/8 (62.5%)** | **5/8 (62.5%, 30.6–86.3%)** | **0** | **976,044** | **$1.7019** | 147.6m |
| **1 tie** | **`freehand`** (fair\*) | Microsoft 1-tool `bash` | **5/8 (62.5%)** | **5/8 (62.5%, 30.6–86.3%)** | **0** | 1,044,561 | **$2.0259** (`+19%`) | 132.5m |
| 3 | `pi` (Slice 1+2 ref) | open strong CLI harness | 4/8 (50.0%) | 4/8 (50.0%, 21.5–78.5%) | 0 | 914,606 | $1.6805 | 116.8m |
| 4 | `terminus-2` | Stanford / TB open reference | 3/8 (37.5%) | 3/7 (42.9%, 15.8–75.0%) | 1 | 6,511,010 (`6.7×`) | $5.5764 (`3.3×`) | 637.3m |
| 5 | `opencode` | mainstream coding harness | 2/8 (25.0%) | 2/7 (28.6%, 8.2–64.1%) | 1 | 270,294 | $1.8271 | 133.6m |
| — | `phi` (`c15` base) | ours before `c17` symbolic error-tail guard | 2/8 (25.0%) | 2/7 (28.6%, 8.2–64.1%) | 1 | 961,318 | $2.0802 | 142.4m |

*\*Fairness & scoring notes: (1) `freehand`'s Harbor adapter hardcoded GPT-6-Astra rates (`$10/$1/$50` = `66.7×` DeepSeek input/cached, `83.3×` output), causing an initial run (`freehand_cap_bug`) to abort 7/8 tasks at `~$0.013–$0.023` real cost under `--ak max_cost_usd=1.0`; re-running with explicit DeepSeek token pricing produced the fair `freehand` baseline (`5/8`, `$2.0259`) shown above. (2) The `exc` column counts invalid/unscored trials (`reward: null`); `opencode` also exited non-zero (`NonZeroAgentExitCodeError`) on 5 completed trials whose workspace artifacts were still scored by the verifier (2 PASS, 3 FAIL).*

**What the 5-competitor public benchmark proved:**
- **Minimal 1-tool harnesses win on public SWE:** **`phi` (`python`)** and Microsoft **`freehand` (`bash`)** tied for **#1 at `5/8` (`62.5%`, Wilson 95% CI `30.6–86.3%`)** with `0` exceptions. Two tasks (`gsea-proteomics`, `vllm-deepseek-streaming`) scored `0` across all 5 competitor harnesses (6 scored arms including pre-`c17` `phi`) on `deepseek-flash`; on the remaining 6 tasks (post-hoc exploratory view), both 1-tool harnesses cleared `5/6` (Wilson 95% CI `43.6–97.0%`), splitting only `vf2-speedup-networkx` (`phi` won) vs `session-window-debug` (`freehand` won).
- **`-16%` lower spend than `freehand` at the same top score:** `$1.7019` (`976k` out) vs `$2.0259` (`1,045k` out) across all 8 tasks. On the four shared passing tasks, `phi` was cheaper on three — **`-50%` on `telecom-entity-resolution`** (`$0.489` vs `$0.977`), **`-65%` on `payments-pipeline-fix`** (`$0.070` / `32t` vs `$0.200` / `73t`), and **`-19%` on `mvcc-lsm-compaction`** (`$0.014` / `7t` vs `$0.018` / `11t`) — and **`+22%` higher on `distributed-dedup`** (`$0.212` vs `$0.174`).
- **`c17` non-parametric jump (`2/7 → 5/8`, `-18%` USD, `0` exceptions):** adding the symbolic error-tail completion guard in `_step_native_reply`, aligning `PYTHON_TOOL_SPEC`, and surfacing live `ctx` + `elapsed_s` telemetry flipped `mvcc-lsm-compaction`, `distributed-dedup`, and `vf2-speedup-networkx` to `PASS` with zero magic numbers.
- **Cross-competitor proof of `c11` (CoT amnesia):** LiteLLM's missing `reasoning_content` replay forced `terminus-2` to burn **`6.51M` output tokens (`6.7×` `phi`)**, **`$5.58` (`3.3×`)**, and **`10.6h`** for only `3/7` passes (`payments-pipeline-fix` alone burned `2.01M` out / `$1.44` and failed, vs `phi` `72k` / `$0.070` PASS).

<details>
<summary>Earlier Terminal-Bench milestones (Slice 1 wire-protocol diagnosis &amp; Slice 2 unseen 10-task fold)</summary>

| milestone | fold / task | comparator (`pi` high) | `phi` | what changed & why |
|---|---|---:|---:|---|
| 1. Wire-protocol diagnosis (`c11`) | TB Slice 1 (`n=3`) | 1/3 (`vf2` `7,620x`, `$0.282`) | **-71% out (`3.46×`), -63% wall (`2.67×`)** | `role="user"` cleared DeepSeek `reasoning_content` every turn; native `python(code)` restored interleaved CoT |
| 2. Host Python ABI (`phi_host_python`) | TB `vf2-speedup-networkx` | `60/60`, `7,620x`, `199.5k` out, `$0.282` | **`60/60`, `9,046x` (+19%), `198.3k` out, `$0.304`** | Surfaced host Python 3.12 beneath `uv tool`'s isolated Python 3.14; fewer output & reasoning tokens than `pi` |
| 3. Unseen Slice 2 (`n=6` valid) | [`terminal-bench-slice2-results.md`](wiki/benchmarks/terminal-bench-slice2-results.md) | 4/6 (66.7%), `$1.511`, `780k` out | **3/6 (50.0%, Fisher `p=1.0`), `$1.744` (`1.15×`), `820k` out (`1.05×`)** | Pre-`c15` wheel reached cost/output parity (`2.57× → 1.15×`) and won `distributed-dedup`; 4 tasks failed identically for both arms due to world-writable `/tmp` verifier path checks (fixed in Slice 3 via `0700` `~/.cache/phi-tb/`) |

</details>

### 2. R8-J: 8 competitors × 8 open-ended tasks (blind third-family judge)

![phi 8-competitor R8-J benchmark & three-vertex bet](assets/phi-r8j-benchmark.svg)

After seven deterministic code folds saturated at 100% across every arm (measuring cost rather than
capability — [`2026-12-14-oof-benchmark.md`](wiki/benchmarks/2026-12-14-oof-benchmark.md) through
[`round-7-results.md`](wiki/benchmarks/round-7-results.md), where `phi` used `5.1×` fewer tokens
than `dsh` and `9.5×` fewer than `hermes` with `71–89%` KV-cache hit on coding folds (`98–99%` on long-horizon runs)), we froze an 8-task
open-ended suite ([`r8-j-fold.md`](wiki/benchmarks/r8-j-fold.md)) spanning executive synthesis,
implementation planning, refactoring, data-science power analysis, adversarial security audit,
non-parametric graph design, and cross-doc synthesis. All 8 harnesses ran on the exact same model
(`deepseek/deepseek-flash` @ `high`) and were graded blind by third-family
`anthropic/claude-sonnet-5.5` with exact Python ground truth bundled
([`r8-j-results.md`](wiki/benchmarks/r8-j-results.md)):

| rank | harness | sum `/160` | mean | min–max | hard gates (Wilson 95% CI) | turns | std USD | med wall | `phi_c15` vs arm |
|---:|---|---:|---:|---:|---|---:|---:|---:|---:|
| 1 | **`freehand`** (1-tool `bash`) | **123** | 15.38 | 13–20 | **8/8** (67.6–100.0%) | 84 | $0.2555 | 140.1s | 2W–2T–4L |
| 2 | **`opencode`** (mainstream) | **121** | 15.12 | 13–19 | 6/8 (40.9–92.9%) | 59* | $0.1717* | 174.7s | 2W–3T–3L |
| 3 | **`phi` (`c15`, kept)** | **119** | **14.88** | **13–19** | **8/8** (67.6–100.0%) | **168** | **$0.3302** | **149.1s** | — |
| 4 | `omp` (`oh-my-pi`) | 114 | 14.25 | 12–16 | 6/8 (40.9–92.9%) | 77 | $0.2410 | 140.1s | **4W–1T–3L** |
| 5 | `dsh` (`deepseek-harness`) | 113 | 14.12 | 12–18 | 6/8 (40.9–92.9%) | 70 | $0.2243 | 138.6s | **5W–2T–1L** |
| 6 | `pi` | 111 | 13.88 | 10–19 | 7/8 (52.9–97.8%) | 92 | $0.2411 | 102.7s | **5W–2T–1L** |
| 7 | `hermes` | 106 | 13.25 | 11–16 | 7/8 (52.9–97.8%) | n/a* | $0.2105 | 139.9s | **7W–0T–1L** |
| 8 | `phi` (R54 baseline) | 105 | 13.12 | 0–20 | 4/8 (21.5–78.5%) | 243 | $0.4357 | 190.6s | **5W–1T–2L** |
| 9 | `jaz` | 55 | 6.88 | 0–15 | 3/8 (13.7–69.4%) | 284 | n/a* | 146.9s | **5W–2T–1L** |

*\*Standardized at `$0.15` uncached in / `$0.015` cached in / `$0.60` out. Telemetry caveats: `opencode --format json` under-reported token summaries on 3 tasks; `hermes` omitted per-turn counts; `jaz --plain` did not emit usage JSON.*

**What the 8-competitor experiment proved:**
- **1-tool harnesses lead on hard-gate reliability:** only `freehand` (`bash`) and `phi c15`
  (`python`) cleared **8/8 (100%)** verification gates, ahead of heavier multi-tool frameworks.
- **`c15` lifted `phi` from #8 to #3 in one non-parametric iteration:** accepting native non-tool
  replies, enabling `parallel_tool_calls`, and appending a 1-line inline live telemetry +
  `ExecutionGraph` meter moved `phi` from `105 → 119/160` (`+14` pts), `4/8 → 8/8` hard gates,
  `243 → 168` turns (`-31%`), and `$0.4357 → $0.3302` (`-24%`), taking **#1 overall** on the
  adversarial security audit (`16/20`).
- **`c17` cut R8-J turns another `-21%` with zero regressions:** on the frozen R8-J non-regression
  check (`8/8` completed, `0` errors), total turns dropped **`243` (R54) → `168` (`c15`) → `133`
  (`c17`, `-45%` vs R54; `r8j_07` `32 → 11` turns `-66%`)** at `$0.3199` std USD, passing both
  strict word-limit caps (`583 ≤ 700`, `888 ≤ 900`) and exact numeric ground truth (`4.1834`,
  `62`/`59`, `0.4909`).
- **`c16` (refuted & rolled back):** dropping `c15`'s in-Python constraint-verification clause in
  favor of a bare autonomy prompt kept turns flat (`169` vs `168`) and regressed `r8j_08` from
  `PASS` to `FAIL` (~1,200 words > 900 limit). Reverted bit-for-bit to `c15` and recorded in
  [`wiki/conjectures.md`](wiki/conjectures.md).

Full evidence ledger:
[`terminal-bench-slice3-results.md`](wiki/benchmarks/terminal-bench-slice3-results.md) ·
[`r8-j-results.md`](wiki/benchmarks/r8-j-results.md) ·
[`r6-j-results.md`](wiki/benchmarks/r6-j-results.md) ·
[`terminal-bench-slice1-results.md`](wiki/benchmarks/terminal-bench-slice1-results.md) ·
[`terminal-bench-slice2-results.md`](wiki/benchmarks/terminal-bench-slice2-results.md) ·
[`wiki/harness-decay.md`](wiki/harness-decay.md) ·
[`wiki/cost-anatomy.md`](wiki/cost-anatomy.md) ·
[`wiki/conjectures.md`](wiki/conjectures.md).

---

## research preprint & citation

The empirical anatomy of `phi` — architecture, three-vertex framework, KV-cache & CoT-amnesia cost
anatomy (`c11`), 8-harness R8-J evaluation (`c15`–`c16`), completed 5-competitor Terminal-Bench 5.0
sweep (`c17`), promoted `(turn, step)` DAG (`c19`), and falsifiable conjectures — is
packaged in-repo as an open-research preprint bundle:

- **Read:** [`paper/phi-paper.pdf`](paper/phi-paper.pdf) (print-ready PDF) · [`paper/index.html`](paper/index.html) (self-contained HTML with inline vector figures)
- **Source & BibTeX:** [`paper/paper.tex`](paper/paper.tex) · [`paper/references.bib`](paper/references.bib) · [`paper/README.md`](paper/README.md) (open peer-review & Zenodo/arXiv notes)
- **Cite:** [`CITATION.cff`](CITATION.cff) (CFF v1.2.0 — GitHub's *Cite this repository* button reads this directly)

*Version note: Preprint `v0.2` (2026-12-17) is anchored at commit `c235e2c` (`2,803` kernel LOC, `587` completed live runs + `8` rolled-back `c16` trials, `357` JSONL rows + `234`-run OOF), covering the completed 5-competitor Terminal-Bench Slice 3 `5/8` #1 tie (`c17` @ `0ce1c3f`), Round 60 cross-family adversarial hardening, promoted `(turn, step)` DAG (`c19`), and open frontier (`c18`, `c20`).*

---

## the triad (ini · phi · wit)

`phi` is the execution vertex of a three-repository sovereign AI engineering triad pointed
**outward** at real production ML systems, evaluation pipelines, research builds, architecture
reviews, and hard decisions. The three repositories never import or link to each other
(`distill-dont-link`): each stays green on its own, while an agent distils lessons across them.

![the sovereign triad working outward](assets/phi-triad.svg)

| vertex | motif | repository | role |
|---|---|---|---|
| **ini** | crystal · lattice | [github.com/adrianmatias/ini](https://github.com/adrianmatias/ini) | goals and structure: entropy-reducing steering ladder, AST ontology, 13 witness-proven gates |
| **phi** | golden spiral | [github.com/adrianmatias/phi](https://github.com/adrianmatias/phi) | runtime execution: one recursive `invoke` over an isolated Python REPL, hooks, `ExecutionGraph` |
| **wit** | Orion constellation | [github.com/adrianmatias/wit](https://github.com/adrianmatias/wit) | systems and judgement: traversable claim graph (122 nodes, 356 edges, 62 tensions, pure-stdlib BM25) |

Read the dedicated interactive map & essay on the Triad as a single entity:
[The Sovereign Triad (`ini · phi · wit`)](https://taoaieng.io/pub/infog/triad/) ·
[ini: Constraining the Generative](https://taoaieng.io/pub/infog/ini/) ·
[phi: One Recursive Primitive Over a Framework](https://taoaieng.io/pub/essays/phi/).

---

## lineage: minimization, malleable tools & sovereign decoupling

`phi` stands on an explicit lineage of **minimization**, **malleable software**, and **sovereign
decoupling**:

- **[JAZ](https://jaz-lang.ai/)** (*"Harness as a Language: A Minimalist Agent Framework With
  Maximal Expressivity"*) — showed that a full agent harness collapses into a single recursive
  `invoke` primitive inside a Python REPL with first-class variables, inspectable execution history,
  typed returns, and composable hooks.
- **[Freehand](https://github.com/microsoft/FreeHand)** ([project page](https://microsoft.github.io/FreeHand/),
  *"Freehand: The Bitter Lesson Comes to Agent Harnesses"*,
  [arXiv:2612.02442](https://arxiv.org/abs/2612.02442)) — proved the bitter lesson for harnesses:
  heavy system prompts, dozens of specialized tools, and hidden compaction turn from crutches into
  cages as models improve.
- **DHH & [Omarchy](https://omarchy.org/)** — the inspiration for **malleable AI tools**: software
  curated and lean enough that you own it completely and reshape it in place with your agents.
- **Sovereign decoupling & [ini](https://github.com/adrianmatias/ini)** — open-weight endpoints
  (`deepseek`, `openrouter`, local Ollama/vLLM) lead by default while official vendor CLIs (`agy`,
  `gemini`, `claude`, `codex`) swap cleanly behind one `Backend` protocol; in any `ini` workspace,
  `phi` preloads byte-invariant anchors (`AGENTS.md`, `objective.md`, `foundation.md`, `domain.md`,
  `code-standard.md`) once for **97–99% KV-cache hits** (`PHI_NO_ANCHOR_CACHE=1` opts out), saves
  workspace-aware sessions atomically under `${XDG_STATE_HOME:-~/.local/state}/phi/sessions/`, and
  enforces 13 deterministic gates including AST-rendered [`domain.md`](domain.md) and `--prove`
  mutation witnesses.

---

## CLI, development & isolated experimentation

```bash
phi -l                                       # resume latest saved session
phi --session prev                           # resume by alias (`last`, `prev`, `-`, `#`), ID, dir, branch, or title
phi --backend deepseek:deepseek-flash --effort high
phi backends                                 # list HTTP and CLI backends in open-first order (--json)
phi auth                                     # show all auth options, active sources, and <unset> slots
phi auth rotate deepseek                     # rotate stored key (also supports --stdin piping)
phi run "Compute the 12th Fibonacci number" --json --max-usd 0.25 --progress-file /tmp/phi.jsonl
```

`phi run --json` returns the result, token usage, cost, trace events, and the deterministic
`ExecutionGraph` (`graph`, including intra-turn `(turn, step)` def-use edges and explicit
`stop_reason`).

### deterministic gates & worktree autoresearch

```bash
uv run python -m ci gates          # all 13 deterministic gates
uv run python -m ci gates --prove  # verify every gate rejects its planted defect
uv run python -m ci domain --write # re-render domain.md ontology from AST
uv run pytest                      # behaviour test suite alone
```

To iterate on harness hypotheses without polluting `main` or losing lean foundations, speculative
experiments follow [`skills/autoresearch/SKILL.md`](skills/autoresearch/SKILL.md) inside isolated
git worktrees (`git worktree add ../phi-exp-<id> -b exp/<id>`): freeze the fold, test in isolation,
merge to `main` only when the pre-registered falsifier and all 13/13 gates hold, and remove the
worktree immediately on rollback.

## visual identity

All visual marks derive from one rule: a golden rectangle (`φ : 1`) cut into the largest square it
will hold, repeated. Each square contributes a quarter circle, and because every arc turns about the
corner the previous one stopped on, the arcs form a single continuous spiral — no drawn curve, just
the cascade ([`src/phi/tui/spiral.py`](src/phi/tui/spiral.py) in the TUI, SVG/PNG in `assets/`):

| asset | use |
|---|---|
| [`assets/phi-mark.svg`](assets/phi-mark.svg) · [`phi-icon.png`](assets/phi-icon.png) · [`phi-icon-64.png`](assets/phi-icon-64.png) | App icon, repo avatar, Omarchy/desktop launcher, favicon |
| [`assets/phi-icon-mono.svg`](assets/phi-icon-mono.svg) | Transparent golden-spiral vector mark for bars, badges, and docs |
| [`assets/phi-banner.svg`](assets/phi-banner.svg) · [`phi-architecture.svg`](assets/phi-architecture.svg) | Hero header and self-referential fractal architecture diagram |
| [`assets/phi-tb-benchmark.svg`](assets/phi-tb-benchmark.svg) · [`phi-r8j-benchmark.svg`](assets/phi-r8j-benchmark.svg) | Terminal-Bench 5.0 5-competitor leaderboard & 8-competitor R8-J benchmark charts |
| [`assets/phi-triad.svg`](assets/phi-triad.svg) | Unified Triad diagram (`ini` crystal · `phi` spiral · `wit` Orion) working outward |

## license

[MITNC-1.0](LICENSE): permissive MIT-style terms for every user except Anthropic, PBC, with
text-and-data-mining rights reserved. The code, the preprint text and its figures share this
license.
