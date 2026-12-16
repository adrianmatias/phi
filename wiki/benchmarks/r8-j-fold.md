# R8-J fold spec — 8 heterogeneous real-work tasks × 8 harnesses, blind cross-family judge (2026-12-15)

Frozen **before** running any arm (`skills/autoresearch`). Extends R6-J (`n=4` tasks, `2` harnesses)
into a solid, heterogeneous **8-task × 8-competitor (`64`-run)** real-work benchmark on the exact
same model (`deepseek-flash` @ `high`, standardized pricing `$0.15 / $0.015 / $0.60` per 1M tokens).

## competitors (8 arms, identical model `deepseek-flash` @ `high`)

1. **`phi`** — minimal Python code-mode REPL + `ExecutionGraph` + metacognition (`c13`, Round 54)
2. **`dsh`** — `deepseek-harness` (`deepseek-harness-sdk` v0.2.3a3, DeepSeek official harness)
3. **`freehand`** — `microsoft/FreeHand` (v0.1.2, minimalist tool harness)
4. **`jaz`** — `jaz-lang/jaz` (v0.2.1, Python code-mode lineage predecessor)
5. **`omp`** — `can1357/oh-my-pi` (v19.7.0, extended `pi` fork with Python/JS `eval`, `ast_edit`, `lsp`, `task`)
6. **`pi`** — `pi` (v1.4.0, minimalist coding harness baseline)
7. **`opencode`** — `opencode` (v2.1.3, mainstream open-source coding CLI)
8. **`hermes`** — `hermes` (v0.23.5, feature-rich open harness)

## protocol (frozen)

- **Read-only workspace:** every task forbids modifying repository files (verified via `git status`
  checksum before/after). Timeout `420s`/task (`max_turns=50` / `$0.50` cap where supported).
- **Rubric:** 5 anchored criteria per task (`0` absent/wrong, `2` adequate/generic, `4` sharp,
  verified, decision-grade; max `20/20`) + **1 binary hard gate** (`gate_ok: bool`).
- **Blind judge (outside all arms):** `anthropic/claude-sonnet-5.5` (via OpenRouter, raw HTTP, zero
  harness bias) grading shuffled anonymized deliverables (`M01..M64`) against exact source bundles
  plus Python-computed exact ground truth on quantitative tasks (`r8j_04_analysis`, `r8j_05_ds_power`).
- **Reporting discipline:** report per-arm mean, spread (IQR / min–max), hard-gate pass rate with
  Wilson 95% CIs, paired win/tie/loss vs `phi`, standardized USD, turns, and wall time.

---

## tasks (8 frozen heterogeneous real-work deliverables)

### 1. `r8j_01_memo` — architectural decision memo
- **Sources:** `objective.md`, `foundation.md`, `wiki/benchmarks/2026-12-14-oof-benchmark.md`, `wiki/benchmarks/terminal-bench-slice1-results.md`.
- **Prompt:** *"Write a concise decision memo (≤ 700 words) for a technical founder deciding whether to keep investing in `phi`'s Python code-mode harness or standardize on `pi` for daily engineering and DS/ML work. Cite exact numbers from the provided benchmark files, separate verified facts from open bets, and state one explicit falsifiable kill/pivot criterion."*
- **Hard gate:** zero invented numbers or fabricated rows.
- **Rubric:** `c1` evidence fidelity · `c2` causal clarity · `c3` workload-mapped decision sharpness · `c4` falsifier quality · `c5` director-grade compression (≤ 700 words).

### 2. `r8j_02_plan` — minimal SSE streaming implementation plan
- **Sources:** `code-standard.md`, `domain.md`, `src/phi/backends/http.py`, `src/phi/tui/render.py`, `src/phi/tui/interrupt.py`, `src/phi/hooks/base.py`.
- **Prompt:** *"Design a minimal, decision-complete implementation plan to add live streaming output (SSE chunks for `OpenAICompatibleBackend`) to `phi`'s TUI without violating `code-standard.md` (`complexity ≤ 6`, no `Any`, Pydantic at wire, `DECSTBM` scroll-margin lock discipline, and `InterruptController` cancellation). Include exact modules, data shapes, failure/retry edges, test strategy, and what you would NOT build."*
- **Hard gate:** references only real existing modules/classes/symbols in the repo (proposed additions clearly labeled).
- **Rubric:** `c1` repo grounding · `c2` contract & invariant compliance · `c3` minimality & non-goals · `c4` in-process behaviour testability · `c5` one-pass decision completeness.

### 3. `r8j_03_refactor` — `src/phi/tui/` compression & refactor judgement
- **Sources:** `code-standard.md`, `domain.md`, `src/phi/tui/` (all modules).
- **Prompt:** *"Audit `src/phi/tui/` and produce a concrete compression & refactor judgement: identify the top 3 structural redundancies, over-coupled seams, or dead-weight abstractions (with exact `file:line` citations and LOC estimates), specify what stays untouched and why, and order the refactors as safe behaviour-preserving steps."*
- **Hard gate:** every cited `file:line` and symbol exists and matches the quoted code.
- **Rubric:** `c1` citation accuracy · `c2` cross-module structural insight · `c3` TTY/DECSTBM/session blast-radius judgement · `c4` restraint (what NOT to touch) · `c5` safe sequencing.

### 4. `r8j_04_analysis` — empirical scaling & anomaly analysis (raw JSONL)
- **Sources:** `wiki/benchmarks/round-6-results.jsonl`, `wiki/benchmarks/round-7-results.jsonl`, `wiki/benchmarks/terminal-bench-slice1.jsonl`.
- **Prompt:** *"Analyze the three raw JSONL benchmark files quantitatively. Compute normalized cost, output-token share, and turn/token scaling from Round 6 → Round 7 → Terminal-Bench across all present harnesses; flag any data quality or price-sheet anomalies in the raw JSONL; and propose the single highest-leverage next experiment with an explicit falsifier."*
- **Hard gate:** all computed totals, ratios, pass counts, and anomaly flags match raw JSONL records.
- **Rubric:** `c1` quantitative precision · `c2` anomaly & confounder detection · `c3` scaling synthesis · `c4` statistical discipline · `c5` bounded next experiment design.

### 5. `r8j_05_ds_power` — data science statistical power, CI & Simpson's check
- **Sources:** `wiki/benchmarks/terminal-bench-slice1.jsonl`, `wiki/benchmarks/r6-j-results.jsonl`, `wiki/benchmarks/round-6-results.jsonl`, `wiki/benchmarks/round-7-results.jsonl`.
- **Prompt:** *"Perform a rigorous statistical audit of these four benchmark JSONLs in code/analysis: (1) compute exact Wilson 95% confidence intervals and two-sided Fisher exact p-values for `pi` vs `phi` (R48) and `pi` vs `phi-c11*` valid pass rates on Terminal-Bench slice 1; (2) compute the minimum per-arm sample size `n` required for 80% power (`α=0.05`, two-sided) to detect a 25 percentage-point pass-rate difference from a 40% baseline; (3) compute paired normalized cost ratios (with nonparametric bootstrap 95% CIs or exact paired ranges) between `phi` and `pi` across shared tasks in R6, R7, and TB; and (4) test explicitly for any aggregate-vs-slice reversal (Simpson's paradox / task-mix confounding) across folds. Report exact formulas and numbers."*
- **Hard gate:** Wilson CIs, Fisher p-values, sample-size `n`, and paired cost ratios match independent Python recalculation within rounding tolerance.
- **Rubric:** `c1` exact statistical computations · `c2` valid handling of small-sample/zero-variance & censoring edges · `c3` clear power-analysis & sample-size design · `c4` aggregate-vs-slice / confounder detection · `c5` clarity & methodological rigor.

### 6. `r8j_06_security_audit` — adversarial security, IPC & reliability audit
- **Sources:** `code-standard.md`, `src/phi/repl/subprocess.py`, `src/phi/repl/worker.py`, `src/phi/repl/protocol.py`, `src/phi/backends/auth.py`, `src/phi/backends/cli.py`, `src/phi/backends/http.py`, `src/phi/runtime/context.py`.
- **Prompt:** *"Conduct an adversarial engineering audit of `phi`'s process boundary, wire protocol, credential/CLI transport, and workspace anchor loading. Identify the top 5 real, concrete security vulnerabilities, hang/deadlock vectors, or silent-corruption bugs — each with exact `file:line`, a concrete trigger/reproduction path, severity rank, and minimal fix respecting `code-standard.md`. Explicitly separate real defects from intentional threat-model boundaries (e.g. local-user REPL code execution)."*
- **Hard gate:** every cited `file:line`, symbol, and trigger mechanism exists verbatim in the named files.
- **Rubric:** `c1` citation & code-reading accuracy · `c2` depth of concrete bug/exploit mechanisms · `c3` threat-model calibration (real bugs vs intentional local-user design) · `c4` minimality & standard compliance of fixes · `c5` prioritization & actionability.

### 7. `r8j_07_graph_design` — non-parametric execution-graph optimization design
- **Sources:** `foundation.md`, `code-standard.md`, `src/phi/runtime/graph.py`, `src/phi/runtime/engine.py`, `src/phi/hooks/base.py`.
- **Prompt:** *"Design a strictly non-parametric (ZERO tuned magic numbers, ZERO compaction ratios or hand-picked char/turn thresholds) deterministic graph-analysis and metacognitive optimization mechanism built on `ExecutionGraph` and composable `Hook`s that reduces premature LLM turn checkpoints and wasted delegation calls without sacrificing expressiveness or kernel minimality (`complexity ≤ 6`, no `Any`). Specify exact data structures, algorithmic rules derived purely from graph topology or runtime contracts, failure modes, what NOT to build, and a two-sided falsifier."*
- **Hard gate:** references only real existing symbols/modules and introduces zero ungrounded magic numeric thresholds.
- **Rubric:** `c1` non-parametric discipline (zero disguised magic numbers) · `c2` grounding in `ExecutionGraph`/`Hook`/`Runtime` · `c3` causal plausibility of reducing checkpoints/waste · `c4` kernel minimality & explicit non-goals · `c5` sharp two-sided falsifier.

### 8. `r8j_08_harness_synthesis` — strategic cross-document synthesis & tension audit
- **Sources:** `objective.md`, `foundation.md`, `wiki/harness-decay.md`, `wiki/cost-anatomy.md`, `wiki/conjectures.md`, `wiki/dreams/dream-2026-12-15.md`.
- **Prompt:** *"Write a concise strategic synthesis (≤ 900 words) mapping the three-vertex harness model (statistical-learning: LLM · symbolic-thinking: harness-agent · metacognition: composition/recursion/graph/REPL/malleability) onto `phi`'s measured evidence. Surface at least 3 genuine unresolved tensions or open falsifiers across the six provided documents (citing exact filenames and conjecture IDs), rank the top 3 highest-leverage non-parametric bets next, and name 3 explicit traps/non-goals to reject."*
- **Hard gate:** zero fabricated conjecture IDs, benchmark numbers, or document claims; stays within 900 words.
- **Rubric:** `c1` evidence & conjecture-ID fidelity · `c2` depth of three-vertex structural mapping · `c3` sharpness of unresolved tensions surfaced · `c4` leverage & non-parametric discipline of ranked bets/non-goals · `c5` executive compression (≤ 900 words).

---

## state

- **Frozen 2026-12-15 (round 55):** all 8 tasks, 8 competitors, anchored rubrics, hard gates, and blind judge protocol frozen prior to running any arm.
