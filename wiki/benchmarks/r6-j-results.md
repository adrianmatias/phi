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
