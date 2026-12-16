# R6-J results — open-ended real work: `phi` vs `pi`, blind cross-family judges (2026-12-15)

First non-coding, real-work benchmark fold (`wiki/benchmarks/r6-j-fold.md`), frozen in Round 51
before any arm ran. Three arms on the same model (`deepseek:deepseek-flash`, `max_turns=40` for
`phi`, `max_usd=0.35`, standardized pricing `$0.15 / $0.015 / $0.60`), anonymized as `D01..D12`
and scored blindly by two independent external model families:

- **Judge 1 (all 12 deliverables, with live repo/Python verification):** `gemini-4-neon-high` via `agy-cli`
- **Judge 2 (frozen 2-task agreement sample: `memo` & `analysis`, 6 deliverables, zero-tool HTTP):** `anthropic/claude-sonnet-5.5` via OpenRouter (`claude-cli` was unauthenticated on host)

Raw rows: `wiki/benchmarks/r6-j-results.jsonl`.

## per-task results

| task | arm | turns | out (reas) | std USD | wall | **G4 blind** | **G4 gate** | **C5.5 blind** | **C5.5 gate** | note |
|---|---|---:|---:|---:|---:|---:|:---:|---:|:---:|---|
| `r6j_01_memo` | `pi-high` | 3 | 2.7k (0.9k) | $0.0042 | 12.6s | **15/20** | PASS | **14/20** | PASS | tie with `phi-high` on both judges |
| `r6j_01_memo` | **`phi-high`** | 8 | 6.0k (3.3k) | $0.0070 | 24.9s | **15/20** | PASS | **14/20** | PASS | exact tie (`3/3/2/4/3` G4) |
| `r6j_01_memo` | `phi-low` | 10 | 4.9k (1.3k) | $0.0086 | 21.9s | 14/20 | PASS | 13/20 | PASS | |
| `r6j_02_plan` | **`pi-high`** | 8 | 29.2k (21.3k) | $0.0302 | 121.9s | **19/20** | PASS | — | — | `4/4/4/4/3` |
| `r6j_02_plan` | `phi-low` | 32 | 27.1k (16.4k) | $0.0343 | 126.2s | 17/20 | FAIL | — | — | 1 wrong enum (`InterruptLevel.CONTINUE` vs `NONE`) |
| `r6j_02_plan` | `phi-high` | **40** | 13.7k (10.0k) | $0.0329 | 82.1s | **0/20** | FAIL | — | — | hit `max_turns=40` (`8K` read clipping) |
| `r6j_03_refactor` | **`phi-high`** | 34 | 33.2k (19.7k) | $0.0627 | 147.0s | **18/20** | PASS | — | — | **beat `pi-high`** (`100+` verified citations, `c5=4`) |
| `r6j_03_refactor` | `pi-high` | 18 | 26.7k (17.8k) | $0.0437 | 112.2s | 17/20 | PASS | — | — | 4 minor line offsets + `watcher.stop()` misread |
| `r6j_03_refactor` | `phi-low` | **40** | 15.7k (9.7k) | $0.0516 | 88.7s | **0/20** | FAIL | — | — | hit `max_turns=40` (`8K` read clipping) |
| `r6j_04_analysis` | **`phi-high`** | 18 | 37.6k (16.2k) | $0.0353 | 128.4s | **15/20** | FAIL | **19/20** | PASS | **highest score on both judges** (`c2=4`); 4 micro-slips caught by G4 Python audit |
| `r6j_04_analysis` | `phi-low` | 21 | 22.5k (7.1k) | $0.0227 | 86.3s | 14/20 | FAIL | 15/20 | FAIL | `c2=4`; `176k` vs `107k` tok/turn mismatch |
| `r6j_04_analysis` | `pi-high` | 10 | 27.2k (13.2k) | $0.0251 | 95.9s | 14/20 | FAIL | 13/20 | FAIL | `c1=1`; reported `1/19` passes (actual `2/19`), `50.7%` vs `47.4%` cache |

## arm aggregates (Gemini-4-Neon-High blind judge)

| arm | raw total (/80) | completed mean (/20) | hard-gate pass | total turns | total std USD | total wall |
|---|---:|---:|---:|---:|---:|---:|
| **`pi-high`** | **65 / 80** | 16.25 (4/4 done) | **3 / 4** | **39** | **$0.1032** | **342.6s** |
| `phi-high` | 48 / 80 | **16.00** (3/4 done) | 2 / 4 | 100 | $0.1379 | 382.4s |
| `phi-low` | 45 / 80 | 15.00 (3/4 done) | 1 / 4 | 103 | $0.1172 | 323.1s |

## cross-family judge agreement (`Gemini-4-Neon-High` vs `Claude-Sonnet-5.5`)

On the 6 deliverables in the frozen agreement sample (`r6j_01_memo` + `r6j_04_analysis`, 30 criterion scores):
- **Within `±1` criterion agreement:** **`29 / 30` (`96.7%`)**
- **Hard-gate agreement:** **`5 / 6` (`83.3%`)**
- **Total-score deltas (`Claude − Gemini`):** `[-1, -1, -1, +1, -1, +4]`, mean `|Δ| = 1.50 / 20`
- **The 1 divergence (`D08`, `r6j_04_analysis` `phi-high`):** Claude-5.5 (text-only with ground-truth summary) gave `19/20, gate=True`; Gemini-4 (with live Python verification in the repo) caught 4 subtle slips (`0.019` 8-row vs `0.023` 14-row median, mixed raw+std USD in `A6`, `phi/gsea` labeled `pi/gsea` in `A5`, and calling `$0.3044` cheapest over normalized `$0.2823`) → `15/20, gate=False`. **Lesson:** a rubric judge with executable verification catches arithmetic drift that text-only judges miss.

## what R6-J uncovered (two high-leverage findings)

1. **Quality parity / lead when completed, destroyed by an `8 KB` observation-clipping bug:**
   On every task `phi-high` finished within `max_turns=40`, it **tied or beat `pi-high`**
   (`memo` `15 vs 15`, `refactor` **`18 vs 17`**, `analysis` **`15/19 vs 14/13`**). Yet `phi`
   spent **`2.6×` as many turns** (`100` vs `39`) and hit `max_turns=40` on `r6j_02_plan`
   (`phi-high`) and `r6j_03_refactor` (`phi-low`).
   **Root cause (`src/phi/runtime/engine.py:51-53`):** `MAX_OBSERVATION_CHARS = 8_000` (`4K head +
   2K tail = 6 KB`, tuned in Round 1 on 50-line OOF toys — classic `wit` `[[memory-decay]]` small-fold
   overfitting!) truncated every real 14–26 KB repo file (`http.py` 22 KB, `render.py` 24 KB,
   `app.py` 26 KB, `domain.md` 14 KB) into 6 KB chunks, directly contradicting `TOOL_SYSTEM_PROMPT`'s
   instruction to batch file reads and forcing 4–5 pagination turns per file (`pi`'s `read` allows
   ~50 KB / 2,000 lines per call). **Fixed post-fold:** raised to `MAX_OBSERVATION_CHARS = 32_000`
   (`24K head / 6K tail`, fitting full 600-line modules in one turn while staying `< 0.8%` of a 1M
   context window).
2. **Code-mode under-used on quantitative prose (`r6j_04_analysis`, `0/3` gate pass under G4):**
   All three arms computed numbers in Python/bash and then **hand-transcribed prose summaries**
   into Markdown, introducing arithmetic/labeling slips (`pi` reported `1/19` passes instead of
   `2/19` and `50.7%` cache instead of `47.4%`; `phi-low` divided 14-row tokens by 8-row turns;
   `phi-high` had 4 smaller slips). Building final tables/assertions programmatically inside the
   REPL before `done()` is an untapped structural advantage of code-mode.

---

## Run 2 — post-`c13` + `c14` symbolic grounding (2026-12-15, round 54)

Re-ran all 4 frozen R6-J tasks on `phi-high` (`deepseek:deepseek-flash`, same `max_turns=40`,
`max_usd=0.35`) after landing **`c13`** (`ExecutionGraph` → `phi_graph` + typed `CallbackKind` +
zero-loss `transcript[idx]` observation provenance + honest `WorkspaceContext` manifest + `32K` +
Spark prompt), plus a 5th controlled **`c14`** ablation on `r6j_04_analysis` (compute & assert all
tables in Python before `done()`). Because Gemini Neon plan quota was exhausted, all 5 new `phi-c13`
deliverables and all 4 Run-1 `pi-high` deliverables were anonymized (`E01..E09`) and shuffled
together under the **same third-family blind judge (`anthropic/claude-sonnet-5.5`)** + exact Python
ground-truth verification on `r6j_04_analysis`:

| task | `pi-high` (R1, C5.5) | **`phi-high` (`c13`, C5.5)** | Δ | `phi` turns (root + child) | `phi` DAG (`disc / edges`) | `phi` USD | note |
|---|---:|---:|---:|---:|---|---:|---|
| `r6j_01_memo` | 13/20 PASS | **13/20 PASS** | `0` | **7** (R1: 8, `pi`: 3) | `1 / 8` | $0.0072 | tie on blind score |
| `r6j_02_plan` | 15/20 PASS | **16/20 PASS** | **+1** | **34** (R1: 40 FAIL, `pi`: 8) | **`2 / 89`** | $0.0687 | `clips=0`; completed cleanly & beat `pi` |
| `r6j_03_refactor` | 13/20 PASS | **16/20 PASS** | **+3** | **25** root + 36 child (R1: 34) | `10 / 79` (`5` child edges) | $0.1750* | autonomously delegated cross-family critique to `claude-sonnet-4.5` & `agy-cli`! |
| `r6j_04_analysis` | 13/20 FAIL | **18/20 PASS** | **+5** | **13** (R1: 18, `pi`: 10) | **`1 / 76`** | **$0.0256** | **cost parity with `pi` (`$0.0251`)**, +5 pts & exact-match PASS! |
| **4-task total** | **54 / 80 (`3/4` gate)** | **63 / 80 (`4/4` gate)** | **+9** | **79 root** (+36 child) | | $0.2765* | **4/4 completed, 4/4 hard gates PASS** |
| `r6j_04_analysis_c14` | 13/20 FAIL | **18/20 PASS** | **+5** | 33 | **`0 / 282`** | $0.0456 | `disc=0`, exact `Fraction` solver, `c4=4, c5=4` |

\*`$0.1750` on `r6j_03_refactor` includes `36` cross-family child turns; without the extra cross-family review delegation, root-only USD across the other 3 tasks totaled `$0.1015`.

### Honest falsifier readout (`c13` & `c14`)

- **What won decisively:** completion jumped **`3/4 → 4/4`**, hard-gate pass jumped **`2/4 → 4/4`**,
  blind quality on the exact same third-family judge jumped to **`63/80` vs `pi-high` `54/80` (`+9`
  points; tied 1, beat `pi` on 3)**, `r6j_04_analysis` hit exact cost parity (`$0.0256` vs `$0.0251`)
  and flipped from FAIL → **`18/20 PASS`** (confirmed by independent Python arithmetic checks: exact
  `$4.1834`, `137,011,318`, `2` passes, `0.30/0.006/1.20`, zero `176,107` or `1/19` errors), and
  `r6j_04_analysis_c14` achieved **`disc=0, edges=282`** (100%-connected symbolic DAG).
- **What did NOT clear `c13`'s turn target (and why — exposed immediately by `ExecutionGraph`):**
  root turns fell `100 → 79` (**`-21%`**, short of `c13`'s pre-registered `-40%` / `≤ 60` turn
  target). Two exact structural causes stood out in the traces:
  1. `r6j_02_plan` (`34` turns, `0` clips) still read 6 repo files **1 file per turn sequentially**
     instead of looping over them in one fused Python turn (`pi` issues parallel `read` calls).
  2. `r6j_03_refactor` autonomously tried cross-family delegation via `phi_backends`, hitting 3
     wasted failures (`claude-cli`, `gemini-cli`, `codex-cli`) because `phi_backends` marks CLIs
     `available=True` when the binary exists on `PATH` even when unauthenticated/broken, before
     succeeding on `openrouter:anthropic/claude-sonnet-4.5` and `agy-cli`. That single trace caught
     a concrete auth-readiness gap in `CliBackend.status()`.

## Dream links

Conjectures, not record: each joins two sourced claims.
- [[cost-anatomy]] — raising MAX_OBSERVATION_CHARS from 8K to 32K is still parametric overfitting to R6-J file sizes; zero-loss provenance pointing to unclipped transcript[-1]['stdout'] plus structural line outlines removes the data-loss cliff ([[conjectures]] c13)
