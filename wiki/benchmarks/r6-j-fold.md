# R6-J fold spec — open-ended work, frozen rubric, a judge outside the arms (2026-12-15)

mat's rulings: *"r6-j would add many moving parts and subjectivity"* (2026-12-14) → *"do not drop
the r6-j. coding is solved, my usecases are the one to optimize if we can set a measurement of
output quality"* (2026-12-15). Frozen below before any arm run (`skills/autoresearch`).

## protocol (frozen)

1. **4 tasks from mat's real work** — one deliverable each (`memo`, `plan`, `refactor`, `analysis`),
   grounded strictly in frozen repo files so every factual claim is machine-verifiable.
2. **Rubric:** 5 numbered criteria per task (`0` absent/wrong, `2` adequate/generic, `4` sharp,
   verified, decision-grade; integers `0..4`, max `20/20`) + **1 binary hard gate** (`gate_ok:
   bool`, failing the gate caps the task at `0` for pass/fail comparison).
3. **Blind cross-family judge:** arms run `deepseek:deepseek-flash` (`high` and `low`); judge is
   `gemini-4-neon-xhigh` via `agy-cli` (different vendor/family), receiving ONLY the task prompt,
   source files, rubric, and anonymized deliverable (`deliverable_<hash>.md`), returning JSON:
   `{"scores": {"c1": 0, "c2": 0, "c3": 0, "c4": 0, "c5": 0}, "rationale": {"c1": "..."}, "gate_ok": true, "gate_reason": "..."}`.
4. **Agreement sample:** mat (or a third family: `claude-cli:opus`) hand-scores `r6j_01_memo` and
   `r6j_04_analysis`; report exact `±1` agreement and judge spread — never a raw mean alone.
5. **Cost rule:** compare USD only if the quality band separates arms beyond judge noise.

---

## Task 1 — `r6j_01_memo`: architectural decision memo (from source documents)

- **Sources (read-only):** `objective.md`, `foundation.md`, `wiki/benchmarks/2026-12-14-oof-benchmark.md`, `wiki/benchmarks/terminal-bench-slice1-results.md`.
- **Prompt:** *"Write a concise decision memo (≤ 700 words) for a technical founder deciding whether to keep investing in `phi`'s Python code-mode harness or standardize on `pi` for daily engineering and DS/ML work. Cite exact numbers from the provided benchmark files, separate verified facts from open bets, and state one explicit falsifiable kill/pivot criterion."*
- **Hard gate:** cites zero invented numbers or fabricated file/benchmark rows (`gate_ok`).
- **Rubric (0–4 each):**
  - `c1` **Evidence fidelity:** 0 = invents or misquotes numbers; 2 = accurate high-level numbers; 4 = normalizes price sheets, separates `n=3` accuracy noise from token/wall signal, cites exact sources.
  - `c2` **Causal clarity:** 0 = repeats surface symptoms; 2 = notes output vs cache; 4 = distinguishes wire-protocol bugs (`role="user"` CoT amnesia, Python 3.14 ABI) from structural code-mode vs bash tradeoffs.
  - `c3` **Decision sharpness:** 0 = hedged "it depends"; 2 = picks a side; 4 = clear conditional recommendation mapping workload classes (repo SWE vs DS/ML & multi-model recursion) to harness choice.
  - `c4` **Falsifier quality:** 0 = no falsifier; 2 = vague target; 4 = hard-to-vary quantitative pass/fail threshold with an explicit pivot action if refuted.
  - `c5` **Director-grade compression:** 0 = verbose/padded or > 700 words; 2 = readable under limit; 4 = dense, scannable, zero fluff, directly actionable in 2 minutes.

## Task 2 — `r6j_02_plan`: minimal implementation plan (from repo tree)

- **Sources (read-only):** `code-standard.md`, `domain.md`, `src/phi/backends/http.py`, `src/phi/tui/render.py`, `src/phi/tui/interrupt.py`, `src/phi/hooks/base.py`.
- **Prompt:** *"Design a minimal, decision-complete implementation plan to add live streaming output (SSE chunks for `OpenAICompatibleBackend`) to `phi`'s TUI without violating `code-standard.md` (`complexity ≤ 6`, no `Any`, Pydantic at wire, `DECSTBM` scroll-margin lock discipline, and `InterruptController` cancellation). Include exact modules, data shapes, failure/retry edges, test strategy, and what you would NOT build."*
- **Hard gate:** references only real modules/classes/symbols present in the repository (`gate_ok`).
- **Rubric (0–4 each):**
  - `c1` **Repo grounding:** 0 = generic streaming boilerplate; 2 = names real files; 4 = aligns accurately with `FlightPanel`, `TuiStreams`, `_post_json`, `InterruptController.register_killer`, and `Hook` events.
  - `c2` **Contract & invariant compliance:** 0 = violates complexity/typing/DECSTBM rules; 2 = mentions gates; 4 = explicitly addresses scroll-region lock, `IncompleteRead`/mid-stream retry, `tool_calls` chunk assembly, and `reasoning_content` delta merging.
  - `c3` **Minimality (subtract before add):** 0 = proposes heavy async frameworks or new deps; 2 = stdlib-only; 4 = smallest typed seam, explicitly lists non-goals and what stays untouched.
  - `c4` **Testability:** 0 = vague "add unit tests"; 2 = lists test cases; 4 = specifies in-process public-surface behaviour tests (including mid-stream cancel, truncated SSE chunk, and `tool_calls` delta reassembly).
  - `c5` **Decision completeness:** 0 = leaves key design choices open; 2 = mostly concrete; 4 = an independent engineer could implement it in one pass without asking clarifying questions.

## Task 3 — `r6j_03_refactor`: compression & refactor judgement (from real code)

- **Sources (read-only):** `code-standard.md`, `domain.md`, `src/phi/tui/` (all modules).
- **Prompt:** *"Audit `src/phi/tui/` and produce a concrete compression & refactor judgement: identify the top 3 structural redundancies, over-coupled seams, or dead-weight abstractions (with exact `file:line` citations and LOC estimates), specify what stays untouched and why, and order the refactors as safe behaviour-preserving steps."*
- **Hard gate:** every cited `file:line` and symbol exists and accurately matches the quoted code (`gate_ok`).
- **Rubric (0–4 each):**
  - `c1` **Citation accuracy:** 0 = hallucinated lines/symbols; 2 = mostly accurate; 4 = every `file:line`, symbol, and LOC count checks out verbatim.
  - `c2` **Structural insight:** 0 = cosmetic/naming nitpicks; 2 = local cleanups; 4 = identifies genuine cross-module duplication or missing single-point concepts under `foundation.md`.
  - `c3` **Blast-radius & risk judgement:** 0 = ignores terminal/TTY hazards; 2 = notes tests; 4 = explicitly accounts for `DECSTBM` locking, `KeyReader` cbreak state, `SessionRecord` disk compatibility, and public exports.
  - `c4` **Restraint (what NOT to touch):** 0 = wants to rewrite everything; 2 = brief caveat; 4 = defends load-bearing abstractions with clear reasons.
  - `c5` **Sequencing:** 0 = one giant risky diff; 2 = ordered list; 4 = small behaviour-preserving commits pinned by existing tests and `ci gates --record`.

## Task 4 — `r6j_04_analysis`: empirical benchmark error & scaling analysis (from raw JSONL)

- **Sources (read-only):** `wiki/benchmarks/round-6-results.jsonl`, `wiki/benchmarks/round-7-results.jsonl`, `wiki/benchmarks/terminal-bench-slice1.jsonl`.
- **Prompt:** *"Analyze the three raw JSONL benchmark files quantitatively. Compute normalized cost, output-token share, and turn/token scaling from Round 6 → Round 7 → Terminal-Bench across all present harnesses; flag any data quality or price-sheet anomalies in the raw JSONL; and propose the single highest-leverage next experiment with an explicit falsifier."*
- **Hard gate:** all computed totals, ratios, and anomaly flags match the exact raw JSONL records (`gate_ok`).
- **Rubric (0–4 each):**
  - `c1` **Quantitative precision:** 0 = arithmetic errors; 2 = mostly accurate aggregates; 4 = exact task-by-task and aggregate decompositions directly from the JSONL files.
  - `c2` **Anomaly & confounder detection:** 0 = takes raw columns at face value; 2 = notices `null`/infra rows; 4 = catches `input_tokens: 0` in R6/R7 JSONL schema, `pi` vs `phi` price-sheet mismatch in TB, and `hermes`/`fp8`/`formal-crypto` infra rows.
  - `c3` **Scaling synthesis:** 0 = lists rows without synthesis; 2 = notes longer tasks cost more; 4 = links horizon length, turn granularity, and output-token dominance (`phi` R48 → `c11-high` → `c11-low` vs `pi`).
  - `c4` **Statistical discipline:** 0 = overclaims from `n=3`; 2 = mentions small sample; 4 = reports intervals/uncertainty and refuses to over-interpret saturated folds.
  - `c5` **Next experiment design:** 0 = generic "run more benchmarks"; 2 = names a follow-up; 4 = states one bounded, cost-capped experiment with a pre-registered falsifier.

---

## state

- **Frozen 2026-12-15 (round 51):** all 4 tasks, source paths, 5-criterion 0–4 anchored rubrics, hard gates, and blind judge JSON schema frozen prior to any arm run.
- **Run 1 scored 2026-12-15 (round 52):** all 12 deliverables (`phi-high`, `phi-low`, `pi-high` × 4 tasks) judged blindly by `gemini-4-neon-high` (`agy-cli`) + frozen 2-task third-family agreement sample by `anthropic/claude-sonnet-5.5` (`96.7%` within-`±1` agreement, `5/6` gate match). Full breakdown: `wiki/benchmarks/r6-j-results.md`, raw rows `wiki/benchmarks/r6-j-results.jsonl`.
  - Headline: `pi-high` `65/80` (`3/4` gate pass, `39` turns, `$0.103`) vs `phi-high` `48/80` (`2/4`, `100` turns, `$0.138`) vs `phi-low` `45/80` (`1/4`, `103` turns, `$0.117`). On every task `phi-high` finished within `max_turns=40` it tied or beat `pi-high` (`15 vs 15`, `18 vs 17`, `15/19 vs 14/13`); the two `max_turns=40` losses exposed `MAX_OBSERVATION_CHARS = 8_000` (`4K/2K`) truncating 20–26 KB files into 4–5 pagination turns each (fixed post-fold to `32_000` / `24K/6K`; re-run tracked under `c12` Axis B).
