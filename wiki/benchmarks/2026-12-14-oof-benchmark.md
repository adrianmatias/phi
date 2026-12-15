# OOF Cross-Harness Benchmark — Two-Round Learning Study (2026-12-14)

Bounded, fractional held-out evaluation across **234 live runs** comparing `phi` against all five
comparators named in `c5`: **`dsh`** (`github.com/deepseek-ai/deepseek-harness`, v0.2.3a3 native
SDK runtime), **`pi`** (v1.4.0), **`freehand`** (v0.1.2), **`hermes`** (v0.23.5), and **`jaz`**
on **DeepSeek-V4.1-Flash-1214** (`deepseek-flash`) and **MiniMax M4** (`openrouter:minimax/minimax-m4`).

Protocol:
- **Round 1 (Learning Stage — 154 runs):** 15 unseen OOF tasks (3 per daily-work category: apps,
  DS, ML/OOF, agentic dev, applied SWE) + cross-model MiniMax M4 slice + repeatability (`k=3`) +
  effort sensitivity + `dsh` source architecture study.
- **Implement Stage-1 Learnings:** extract only lean, portable, non-overfitting structural fixes
  (`1214` snapshot badge discovery, `8K -> 4K/2K` asymmetric observation pruning, 20-var cap,
  advisory repeat-loop guard, concise write+verify batching).
- **Round 2 (Generalization Stage — 80 runs):** re-measure `phi` v2 on Round 1 (before/after),
  then evaluate **all 5 working harnesses (`phi` v2, `dsh`, `pi`, `freehand`, `hermes`)** on a
  **brand-new unseen 10-task Round-2 OOF fold** (2 per category, never inspected during Stage 1)
  on **DeepSeek-V4.1-Flash-1214** AND on **MiniMax M4 @ `low`** (cross-model generalization).

Standardized API rates (USD / 1M tokens):
- `deepseek-flash` (DeepSeek-V4.1-Flash-1214): `$0.15` uncached in, `$0.015` cached in (`$0.003`
  actual 1214 cache rate also noted below), `$0.60` out.
- `openrouter:minimax/minimax-m4`: `$0.80` uncached in, `$0.05` cached in, `$3.10` out.

---

## Round 1 — Learning Stage (154 runs)

### Slice A: `c5` Anchor — 15 Held-Out OOF Tasks × All 6 Harnesses (`DeepSeek-V4.1-Flash-1214` @ `high`, n=90)

| Harness | Pass (95% Wilson CI) | Crashes/TO | Turns | Total Tok | Uncached In | Cache % | Out Tok | Std Cost | Med Wall (IQR) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`phi` (v1)** | **15/15 (100%, [79.6–100%])** | **0/0** | **80** | **843,209** | 154,739 | 76.0% | 197,974 | $0.1494 | 34.4s (19.2–59.8s) |
| **`dsh`** | **15/15 (100%, [79.6–100%])** | 1/1 | 124+ | 2,707,383+ | 114,185+ | **95.5%** | 183,726+ | $0.1635+ | 57.3s (24.8–84.0s) |
| **`pi`** | **15/15 (100%, [79.6–100%])** | **0/0** | 87 | 1,020,029 | **57,645** | 93.7% | **104,016** | **$0.0839** | **20.5s (14.3–22.8s)** |
| **`freehand`** | **15/15 (100%, [79.6–100%])** | **0/0** | 112 | 1,828,309 | 91,456 | 94.3% | 214,165 | $0.1651 | 51.4s (14.5–97.5s) |
| **`hermes`** | 14/15 (93.3%, [70.2–98.8%]) | 1/1 | 171 | 3,943,827 | 224,121 | 94.0% | 181,018 | $0.1953 | 54.9s (38.8–98.5s) |
| **`jaz`** | 7/15 (46.7%, [24.8–69.9%]) | 8/0 | 109 | — | — | — | — | $0.0980* | 0.3s* (0.2–72.8s) |

Notes:
- `phi` v1 already beat DeepSeek's own official `dsh` on turns (`80` vs `124+`), total tokens
  (`843k` vs `2.71M+`, `-69%`), wall clock (`34.4s` vs `57.3s`, `-40%`), cost (`$0.1494` vs `$0.1635+`),
  and crash rate (`0` vs `1` 180s timeout on `app_02`).
- `jaz -c` crashed in `0.2s` on all 8 prompts containing `{...}` JSON schemas (unescaped Python
  3.14 `t"..."` literal); it passed 7/7 on prompts without braces.

### Slice B & C (Round 1): MiniMax M4 @ `high` (n=25), Repeatability `k=3` (n=30), Effort Sweep (n=9)

- **MiniMax M4 @ `high` (5 stratified R1 tasks, 120s cap):** `phi` `4/5` (fastest `93.0s` median,
  zero workarounds), `pi` `4/5` (`118.7s`, needed `--api-key`), `freehand` `3/5` (`120.0s`),
  `hermes` `5/5` (`109.8s`, 2 timeouts after writing outputs), `jaz` `1/5`.
- **Repeatability (`k=3`, 5 tasks on `deepseek-flash` @ `high`, n=15/harness):** `phi` `14/15`
  (`5.2s` within-task wall SD, 3× tighter than `freehand` `15.9s`, 1 timeout at 120s cap on `ml_01`
  r3, 0 wrong answers); `pi` `15/15` (`4.3s` SD); `freehand` `15/15` (`15.9s` SD).
- **MiniMax M4 effort curve (`phi`, 3 tasks):** `low` `3/3` in **`36.0s`** (`$0.0472`) vs `xhigh`
  `3/3` in `147.3s` (`$0.0818`) — **4.1× faster** with identical accuracy.

### Stage-1 Learnings Extracted & Implemented (Zero Frontier Overfitting)

1. **`DeepSeek-V4.1-Flash-1214` snapshot badge discovery (`http.py`, `registry.py`):** surface
   `client_metadata.*.badge.text` (`1214`) automatically from `/models` and catalog
   `openrouter:deepseek/deepseek-v4.1-flash-1214` (`$0.003/M` cache).
2. **Hysteretic asymmetric observation pruning + 20-var cap (`engine.py`):** adapted `dsh`'s
   `compaction-tool-result-pruner` concept (`> 8K` triggers `4K head + 2K tail` instead of `12K`
   symmetric) and capped `variables:` at 20 names (`+N more`) — fixing the ~2K-token stdout dump
   observed in Round-1 traces.
3. **Advisory repeat-loop guard (`engine.py`):** adapted `dsh`'s `repeat-tool-reminder` concept
   as a 15-line provider-agnostic advisory nudge on repeated identical code (`>= 2`) or errors
   (`>= 3`) without blocking execution.
4. **Concise batching without rushing `done()` (`engine.py`):** Round-2A pilot cut tokens `-47%`
   and cost `-26%`, while catching one subtle regression (`ag_03` rushed `done()` before inspecting
   stdout); refined wording preserved verification integrity while keeping concise summaries.
5. **What we rejected from `dsh`:** Cordis 443-package IoC plugin tree, `190 MB` native runtime
   overhead, and DeepSeek-specific `reasoning_content` replay (live test proved DeepSeek's OpenAI
   endpoint strips `reasoning_content` across user turns identically with/without replay).

---

## Round 2 — Generalization Stage (80 runs)

### Round 2A: Before vs After on Round-1 Tasks (`phi` v1 vs `phi` v2, `DeepSeek-V4.1-Flash-1214`, n=15)

| Version | Pass | Turns | Med Wall | Sum Wall | Total Tok | Uncached In | Out Tok | Std Cost |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `phi` v1 (pre-learnings) | 15/15 | 80 | 34.4s | 695.2s | 843,209 | 154,739 | 197,974 | $0.1494 |
| `phi` v2 (pilot, before `done()` fix) | 13/15* | **62 (−22.5%)** | **27.8s (−19.2%)** | **572.5s (−17.6%)** | **445,642 (−47.1%)** | **104,871 (−32.2%)** | **153,123 (−22.7%)** | **$0.1104 (−26.1%)** |

`*` Diagnosed `ag_03` premature `done()` before inspecting stdout; fixed `SYSTEM_PROMPT` before
running the unseen Round-2B & Round-2C folds below.

### Round 2B: Brand-New Unseen 10-Task OOF Fold (`DeepSeek-V4.1-Flash-1214` @ `high`, n=50)

10 completely fresh tasks (2 per category: `r2_app_01..02`, `r2_ds_01..02`, `r2_ml_01..02`,
`r2_ag_01..02`, `r2_swe_01..02`), never seen during Stage 1.

| Harness | Pass (95% Wilson CI) | Crashes | Turns | Total Tok | Uncached In | Cache % | Out Tok | Std Cost (1214 Cost) | Med Wall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`phi` (v2)** | **10/10 (100%, [72.2–100%])** | **0** | **45** | **248,363** | 57,441 | 62.9% | 93,386 | **$0.0661 ($0.0649)** | 32.2s |
| **`dsh`** | **10/10 (100%, [72.2–100%])** | **0** | 66 | 1,264,552 | 44,427 | **96.1%** | 115,229 | $0.0924 ($0.0791) | 29.5s |
| **`pi`** | **10/10 (100%, [72.2–100%])** | **0** | **45** | 393,855 | 27,437 | 91.8% | **58,450** | **$0.0438 ($0.0401)** | **17.3s** |
| **`freehand`** | **10/10 (100%, [72.2–100%])** | 1 | 50 | 468,226 | **24,439** | 93.7% | 79,755 | $0.0570 ($0.0526) | 26.8s |
| **`hermes`** | **10/10 (100%, [72.2–100%])** | **0** | 98 | 2,362,265 | 148,842 | 93.4% | 105,007 | $0.1170 ($0.0917) | 24.0s |

On unseen Round-2 tasks with `DeepSeek-V4.1-Flash-1214`:
- `phi` v2 hit **10/10 (100%, 0 crashes)**, tied #1 fewest turns (**45**), **#1 lowest total
  tokens (248k: 5.1× leaner than `dsh`, 9.5× leaner than `hermes`, −37% vs `pi`, −47% vs
  `freehand`)**, and **−28.5% cheaper than DeepSeek's official `dsh`** (`$0.0661` vs `$0.0924`).

### Round 2C: Cross-Model Generalization on Unseen Round-2 Tasks (`openrouter:minimax/minimax-m4` @ `low`, n=15)

5 stratified unseen Round-2 tasks (1 per category: `r2_app_01`, `r2_ds_01`, `r2_ml_01`, `r2_ag_01`, `r2_swe_01`).

| Harness | Pass (95% CI) | Crashes | Turns | Total Tok | Uncached In | Out Tok | Std Cost | Med Wall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`phi` (v2)** | **5/5 (100%, [56.6–100%])** | **0** | **13** | **48,233** | **11,882** | **23,711** | **$0.0836** | 35.9s |
| **`freehand`** | 5/5 (100%, [56.6–100%]) | 0 | 33 | 253,591 | 14,624 | 29,839 | $0.1147 | 40.5s |
| **`pi`** | 5/5 (100%, [56.6–100%]) | 0 | 31 | 299,931 | 25,577 | 26,582 | $0.1153 | **27.8s** |

On **MiniMax M4 @ `low`** (where every harness runs the exact same reasoning effort!), **`phi` v2
won #1 across turns (−58%), total tokens (6.2× leaner than `pi`), uncached input (−54% vs `pi`),
and total USD cost (−27.5% cheaper than both `pi` and `freehand`)** at 5/5 = 100% and 0 crashes.

---

## Slice D — Lean, Sovereign, Portable & Modular Architecture Audit (All 6 Harnesses)

| Dimension | `phi` | `dsh` | `freehand` | `pi` | `hermes` | `jaz` |
|---|---|---|---|---|---|---|
| Runtime deps | **2** (`pydantic`, `rich`) | Native Node/Cordis binary + 443 pkgs | ~15+ (`anthropic`, `httpx2`, …) | Node/TS bundle | Multi-service + gateway | ~77 venv dists (`litellm`, `boto3`) |
| Footprint | **1.9 MB src** (`1,874` kernel LOC) | 190 MB SDK venv | 46 MB tool venv | 110 MB install | 1.2 GB agent tree | 365 MB tool venv |
| Cold start (`--help`) | 166 ms | 140 ms | **46 ms** | 456 ms | 374 ms | 211 ms |
| Isolation | **Subprocess REPL** (`O_CLOEXEC`, `/dev/null` stdio) | Persistent shell / sandbox | Host bash | Host bash/file tools | Host bash + gateway | In-process/LiteLLM REPL |
| Provider parity | **HTTP (open-first) + 4 official CLIs (`agy`, `gemini`, `claude`, `codex`)** | DeepSeek-first (+ pi-ai plugin) | HTTP + Copilot | Multi-provider (catalog drift) | Multi-provider (heavy prompt) | LiteLLM / Copilot / SGLang |
| Per-model efforts | **Live `/models` + CLI family parsing** | DeepSeek `/models` | Static 5-level flag | Static + catalog | Static flag | None |

## next round

The frozen fold for the next `autoresearch` round lives in `wiki/benchmarks/round-3-fold.md`
(written before any arm runs); the scorer is `skills/autoresearch/scripts/oof_score.py` and the
loop is `skills/autoresearch/SKILL.md`. The bets it attacks are `c8` (lean harness absorbs model
gains better) and `c9` (context-window-derived compaction keeps cache hits above 90%).

## Round 3 — the next frozen fold, run (50 runs)

`wiki/benchmarks/round-3-results.md`: 10 new tasks × 5 harnesses on `DeepSeek-V4.1-Flash-1214` @
`high`. **Every arm passed 10/10** — the fold is below the accuracy ceiling — so the deltas are all
cost: `phi` **38 turns / 91,589 tokens** (`hermes` 10.95×, `dsh` 8.12×, `pi` 2.85×, `freehand` 1.81×),
`pi` cheapest in USD (`$0.0167` vs `phi` `$0.0211`, both far below `hermes` `$0.0437`). Cache is a
function of prompt size here (`phi` 56.5% on 1.7k-token turns) while a real TUI session recorded
**99.2%** over 30.5M input tokens.

## Round 4 — planted-defect fold (50 runs)

`wiki/benchmarks/round-4-results.md`: eight planted-defect modules + two clean controls × 5
harnesses on `DeepSeek-V4.1-Flash-1214` @ `high`. **Every arm caught 8/8 defects and left both
controls clean**, so the fold saturates on accuracy too; on cost `freehand` was leanest (`83.3k`
tokens, `$0.0090`) with `phi` at `108.2k` / `$0.0168` (ratio **0.77×**, the first fold where `phi`
spends more), and `phi` vs `hermes` `7.13×`, `dsh` `4.20×`, `pi` `3.64×`.

## Round 5 — compositional planted defects (35 runs)

`wiki/benchmarks/round-5-results.md`: 5 compositional defects (bug only visible across two methods
of a 110–140 LOC module) + 2 clean controls × 5 harnesses. **All five arms 7/7** — the fold
saturated again, and the cost ranking inverted: `freehand` 119k tokens (`0.35×` `phi`) vs `phi`
346k / `$0.0442` (most expensive arm), because `phi` writes and re-runs its own verification
(`settings_ini` 15 turns, `kv_cache` 11, the clean `path_norm` control 10).

## Round 6 — long-horizon builds (15 runs)

`wiki/benchmarks/round-6-results.md` + `round-6-fold.md`: three multi-module packages (`mini_expr`
4 modules/17 checks, `mini_router` 4/20, `mini_migrate` 3/13) × 5 harnesses on
`DeepSeek-V4.1-Flash-1214` @ `high`, 480 s cap. **All five arms 3/3 — 50/50 checks — so no cost
comparison is recorded** (mat's rule: compare cost only once the accuracy band is below perfect).
Six folds in a row saturate; the cost question is answered in `wiki/cost-anatomy.md`.

## Round 7 — repo-level / agentic repos (15 runs, generated by gemini-4-neon-xhigh)

`wiki/benchmarks/round-7-results.md` + `round-7-fold.md`: three 12-13-file repos generated by
**gemini-4-neon-xhigh** (`minitmpl` pipe filters, `jobloom` interacting lease/DAG bugs, `stockpile`
symptom-driven integrity hunt), 11-40 hidden checks each, all five harnesses, `DeepSeek-V4.1-Flash-1214`
@ `high`, 600 s cap. **All five arms 3/3** — seventh fold in a row saturating on accuracy, so no cost
comparison is recorded. `phi` spent the most turns (59) and USD ($0.0463) here; cost shape per
`wiki/cost-anatomy.md` §2b.

## the public yardstick (2026-12-15)

`wiki/benchmarks/terminal-bench.md` + `public-benchmarks.md`: the public boards are **not saturated**
(Terminal-Bench 4.1 spans 71.2%→0%) but they rank *models*; a `PhiAgent` Harbor adapter now runs
`phi` on the public task set under **rootless Docker** (no sudo). Local smoke task reward **1.0**;
first real Terminal-Bench task (`vllm-deepseek-streaming`) reward **0.0 — `max_turns=60` exhausted**,
not a crash.
