# cost anatomy — why fewer tokens and a 99% cache still cost more

mat's question (2026-12-14): *"the efficiency in turns and token count reveals the expressivity and
compactness of phi. it is counter-intuitive that the cost is higher while fewer tokens and high
cache hit rate. take these considerations and reflect around error inspection."*

The arithmetic has one answer, and it is the same in Rounds 4, 5 and 6.

## 1. the price sheet makes output the only big column

DeepSeek-V4.1-Flash-1214 standardized rates (USD per 1M tokens):

| token class | price | vs output |
|---|---:|---:|
| output | **$0.60** | 1× |
| uncached input | $0.15 | 0.25× |
| cached input | $0.015 | 0.025× |

A **40×** spread between output and cache. So:

- **caching the last uncached input is worth almost nothing** compared to one extra paragraph of
  thinking. In Round 5, the whole cached-input column for `phi` is `$0.0036` out of `$0.0442`.
  If every remaining uncached input token became cached, `phi` would save `$0.0072` — 16% of the
  bill. The **output** column is `$0.0326` (74%).
- therefore "fewer total tokens" and "high cache hit" do **not** imply "cheaper". What decides the
  bill is **output tokens per turn** — and `phi`'s turns are *thick*.

## 2. the same table over three folds

| fold | arm | turns | out tok | out tok/turn | cache hit | out $ | uncached $ | cached $ | out share | USD |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R4 | `phi` | 50 | 19,999 | 400 | 71% | 0.0120 | 0.0039 | 0.0009 | 71% | 0.0168 |
| R4 | `freehand` | 40 | 8,100 | 202 | 71% | 0.0049 | 0.0033 | 0.0008 | 54% | 0.0090 |
| R5 | `phi` | 55 | 54,373 | 989 | 82% | 0.0326 | 0.0080 | 0.0036 | 74% | 0.0442 |
| R5 | `freehand` | 31 | 14,572 | 470 | 76% | 0.0087 | 0.0038 | 0.0012 | 64% | 0.0137 |
| R6 | `dsh` | 30 | 74,352 | 2,478 | 98% | 0.0446 | 0.0027 | 0.0109 | 77% | 0.0582 |
| R6 | `freehand` | 21 | 41,694 | 1,985 | 95% | 0.0250 | 0.0016 | 0.0030 | 85% | 0.0296 |
| R6 | `hermes` | 54 | 84,535 | 1,565 | 96% | 0.0507 | 0.0093 | 0.0200 | 63% | 0.0800 |
| R6 | **`phi`** | **22** | 48,561 | **2,207** | **76%** | 0.0291 | 0.0055 | 0.0017 | **80%** | 0.0363 |
| R6 | `pi` | 20 | 28,959 | 1,448 | 94% | 0.0174 | 0.0018 | 0.0027 | 80% | 0.0219 |

Read it top-to-bottom as three facts:

1. **`phi` is the compactness leader in turns and total tokens** (R6: 22 turns, 199,663 tokens,
   the lowest of the five) — that is expressivity of the code-mode REPL, exactly as mat said.
2. **`phi` is wide per turn** (2,207 output tokens/turn in R6, second only to `dsh`; 989 in R5 vs
   470 for `freehand`): a single batched Python block carries the whole reasoning and the whole
   edit at once. Fewer turns × more per turn = "efficient in turns" but not "cheap".
3. **its cache hit is the *lowest* of the five in R6 (76%)**, not the highest — and that is
   consistent with the 99% mat saw in the TUI: the benchmark tasks are short, so `phi`'s tiny
   per-turn prompt is below the cacheable-prefix regime, while a multi-turn TUI session reuses a
   large anchor prefix every turn and records 99.2%. Cache hit rate is a property of **prompt
   size**, not of the harness.

## 2b. R7 (repo-level builds) — the same shape, one more time

| arm | out $ | uncached $ | cached $ | out share | out/turn | hit% | USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| `dsh` | 0.0169 | 0.0092 | 0.0071 | 51% | 1,282 | 89% | $0.0332 |
| `freehand` | 0.0130 | 0.0075 | 0.0026 | 56% | 1,271 | 78% | $0.0231 |
| `hermes` | 0.0145 | 0.0164 | 0.0080 | 37% | 474 | 83% | $0.0388 |
| `phi` | 0.0254 | 0.0114 | 0.0095 | 55% | 716 | 89% | $0.0463 |
| `pi` | 0.0170 | 0.0076 | 0.0050 | 57% | 1,285 | 87% | $0.0295 |

Two things moved here and both matter:

- **`phi` spent the most turns (59) for the first time** — repo-level work is where its
  verify-everything discipline costs *turns*, not just width. `freehand` needed 17, `pi`/`dsh` 22.
- **its cache hit finally matched the field (89%)** because the repos are big enough to make a
  reusable prefix. And still the bill is driven by output: `phi` $0.0254 of its $0.0463 (55%)
  is output, and 59 turns × 716 output tokens beats 22 turns × 1,285 only slightly — turns and
  width trade off almost linearly on this task class.

## 3. where `phi`'s USD goes: verification, not errors

`phi`'s own turns include something the other harnesses do not emit:

- a self-check block (import the module, assert the spec's rules) **after** each edit,
- an extra "prove it" turn when the first check is ambiguous,
- the `variables:` echo and the observation re-render of that check output.

That discipline is why `phi` caught every defect in Rounds 4–5 and fixed every build in Round 6 —
and it is also why its output column is 4–8× larger than its cache saving. **`phi` is paying for
verification in output tokens; the 40× cache discount cannot offset a verification paragraph.**

In R4/R5 the verification cost is a *pure* cost (every arm passed). In R6 it is what makes a
500-line package correct on the first attempt. A fold that saturates cannot tell those apart —
which is the same reason no cost comparison is recorded from R6.

## 4. error inspection — the part that is not on the invoice

mat asked to reflect "around error inspection". Three observations from the folds and the sessions:

1. **Errors are the highest-leverage tokens in the whole bill.** A turn that fails costs the
   output of that turn *plus* the diagnosis turn *plus* the re-edit — roughly 3× the tokens of the
   turn that would have been right. Every harness's cheapest run is its error-free run; the
   difference in `phi`'s cost across folds tracks its *verification* rounds, not its failures
   (`phi` had 0 crashes in R3/R4/R5/R6).
2. **`phi` sees its errors as structured observation** (`error:` with a traceback, `stdout:`
   originally pruned to 4K head + 2K tail — later raised to `32K` / `24K head + 6K tail` in Round 52
   after `8K` forced pagination checkpoints on 20–26 KB files — and `variables:` capped at 20 names). A model that can read a short
   traceback and re-run the same expression in the same REPL namespace recovers in one turn; that
   is why its error-recovery rate in the R1 Tier-A replay was 14/14 after the CodeExtractor fix.
   The same property makes failures *quiet*: a DSML slip used to print a red `✗` block every turn
   (Round 36 fixed that to a dim note), which is itself an error-inspection improvement — fewer
   error lines, same information at verbose zoom.
3. **The invoice does not show error inspection at all.** `stdout`/`stderr` from a check are
   *input* tokens to the next turn (cached at 2.5% of output price) while the model's reaction is
   *output*. So the harness that inspects errors more carefully will always look more expensive on
   a saturating fold — and will look cheaper on a fold where the others fail. **Comparing cost
   before the accuracy band splits is measuring the invoice of correctness, not its price.**

## 5. what would make `phi` cheaper without losing anything

Three levers, in order of leverage (each is an A/B on a *discriminating* fold, not a guess):

1. **Scale verification to the evidence** — verify the claim (the changed function, the spec line
   touched), not the whole module; `phi` currently re-checks everything after each edit (the
   `path_norm` control cost 10 turns in R5).
2. **Shorter verification outputs** — the check's `stdout` is re-rendered into the next prompt;
   printing `ok` instead of a table keeps the next turn's input at a fraction.
3. **Ask for the fix in the same block as the diagnosis** — one turn instead of two when the
   error is unambiguous (the model already writes the whole edit at once).

None of these is applied yet: each changes behaviour and must be A/B'd on the Round-5/6 fold
once a fold actually discriminates.

## 6. update (rounds 49–52): long-horizon CoT amnesia and premature checkpoints

Moving from saturated short folds to long-horizon Terminal-Bench 4.1 (`85–234` turns) and
open-ended real work (R6-J) revealed two second-order cost laws invisible on 10-turn tasks:

1. **Wire-level CoT amnesia explodes output superlinearly with horizon (`c11`, promoted):** sending
   REPL outputs as `role="user"` and dropping `reasoning_content` forced DeepSeek to re-think from
   scratch on every turn (`1.6×` R2B → `4.0×` `vf2` → `9.3×` `vllm`), while cache hit was already
   `98.5%–98.8%` (uncached input was only `4%` of the bill). Exposing `SubprocessRepl` as one
   native tool `python(code)` (`Role.TOOL` + replayed `reasoning_content`) cut output **`3.46×`
   (`-71%`)** and wall time **`2.67×` (`-63%`)**, bringing `vf2` output (`198.3k`) and reasoning
   (`120.9k`) *below* `pi` (`199.5k` / `122.4k`) at `60/60` (`9,046x`).
2. **At 100+ turns, premature checkpoints and child fan-out turn cached input quadratic (`O(T²)`):**
   even at `$0.015/M` cached input, `vllm`'s `234` post-`c11` turns — **`152` root turns** (`66%`
   `≤ 3`-line scripts) **plus `82` turns across `6` recursive `swarm()` review children** (each
   with its own prefix) — spent `65%` of its bill on cached replay alone. This is mat's Spark
   lesson (`foundation.md` §phi): every unnecessary LLM turn — whether tiny 1-line `ls`/`grep`
   scripts, unmeasured recursive fan-out, or lossy `8 KB` read-clipping forcing 5 pagination turns
   per file — acts as an intermediate checkpoint barrier. Exposing the deterministic execution DAG
   (`phi_graph`, splitting root vs child edges) and zero-loss `transcript[-1]["stdout"]` provenance
   attacks both turns and cost without relying on magic truncation constants (`c12`, `c13`).

## Dream links

Conjectures, not record: each joins two sourced claims.
- [[benchmarks/terminal-bench-slice1-results]] — vllm's 234 turns split into 152 root turns plus 82 across 6 swarm child reviews (isolated prefixes), so turn-cost accounting must separate root replay from child fan-out ([[conjectures]] c13)
- [[benchmarks/r6-j-results]] — raising MAX_OBSERVATION_CHARS from 8K to 32K is still parametric overfitting to R6-J file sizes; zero-loss provenance pointing to unclipped transcript[-1]['stdout'] plus structural line outlines removes the data-loss cliff ([[conjectures]] c13)
