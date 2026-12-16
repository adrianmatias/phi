# the naked-harness bet

The interpretation behind `phi`, recorded so the next rounds can attack it rather than re-derive it.
It joins two threads — the **malleable REPL** and the **ontology** — into one falsifiable claim:
harnesses are temporary scaffolding, and lean scaffolding absorbs model gains better.

## the claim

Jack Dorsey said a harness is a temporary solution to the incipient capabilities of current LLMs.
mat's bet is the same: the *naked* harness — the one that does not carry its own multi-tool
domain schema, agent workflow graph, memory layer, or compaction heuristics (while still honouring
provider-required wire transport parity such as one native `python(code)` tool envelope and
`reasoning_content` replay) — benefits more from each model upgrade.

The 234-run OOF benchmark (`wiki/benchmarks/2026-12-14-oof-benchmark.md`) is the first evidence:

- `hermes` was ahead of `claude-code` on mat's use cases in early 2026. On the 2026-12-14 fold it
  needed **3.9M tokens** (Round 1) and **2.36M** (Round 2) where `phi` needed **843k** and **248k**:
  a harness that packs more behaviour pays more context for the same pass rate, and that tax grows
  as the model gets smarter and could do the work itself.
- `dsh` (DeepSeek's own harness) carries a 443-package Cordis IoC tree and a 190 MB runtime; it
  passed 15/15 and 10/10 but spent **5.1×** `phi`'s tokens on the unseen Round-2 fold.
- The lean harness wins on **tokens and crash-free turns**; the feature-rich harnesses do not win
  on accuracy at all.

Falsifier (`wiki/conjectures.md` `c8`): on the next unseen fold with a newer model, `hermes` gains
at least as many pass points and tokens as `phi` does.

## the malleable REPL (dsh modes vs phi's one primitive)

dsh's `minimal` / `standard` / `ptc` / `cordis` / `creator` are Cordis plugin bundles selected by a
profile patch: `minimal` is a trimmed toolset, `ptc` mounts the programmatic-tool-calling runtime,
`cordis`/`creator` add plugin management and runtime inspection. Composition happens **outside** the
model, in the plugin graph.

`phi` has exactly one composition primitive: the model writes Python in a persistent
`code.InteractiveInterpreter` subprocess. Tools are library code, composition is *written in the
notebook*, recursion is a Python call (`invoke`, `delegate`, `swarm`). This is the Jupyter parallel
Jeremy Howard points at — a cell that keeps state (`variables:` echoed every turn) — with one extra
move: a cell may call back into the harness. `phi` is not a smaller Cordis; it is the same claim as
`minimal` taken to its limit: nothing is installed, everything is written.

## the Spark principle: avoid intermediate checkpoints

mat's Spark lesson (`log/mat.md`, 2026-12-15) names the deeper reason a malleable REPL beats
fixed tool lists — and also names the exact failure mode when a REPL harness gets in its own way:

> In Apache Spark, writing intermediate checkpoints (`.collect()`, eager disk writes) inserts a
> barrier that prevents Catalyst from optimizing across the full DAG. Chaining transformations
> into one lazy command gives the optimizer a wider piece of the full task.

In an LLM harness, **every LLM turn boundary is a Spark action barrier**:

- **Premature checkpoints destroy code-mode's advantage.** On Terminal-Bench `vllm-deepseek-streaming`,
  `66%` (`100/152`) of `phi`'s root turns were tiny `≤ 3`-line shell wrappers — paying quadratic
  `O(T²)` cached-prefix replay and extra CoT turns per line. Worse, on open-ended R6-J
  (`wiki/benchmarks/r6-j-results.md`), an `8 KB` observation cap tuned on 50-line OOF toys forced
  4–5 serial checkpoints just to read one 24 KB repo module, causing two `max_turns=40` stalls even
  though `phi-high` tied or beat `pi-high` on every task it finished (`15/15`, `18/17`, `15/14`
  Gemini 4 / `19/13` Claude 5.5). And on `r6j_04_analysis`, all three arms materialized numbers to
  stdout and hand-transcribed Markdown prose, introducing arithmetic slips that fused
  compute→assert→render Python stages eliminate.
- **Wide fused stages + metacognition unlock the win.** Once wire-level CoT amnesia was fixed
  (`c11`: single native `python(code)` tool + preserved `reasoning_content`, cutting output `3.46×`
  and wall `2.67×`) and hidden Python-3.14 indirection removed (`phi_host_python`), `phi` cleared
  `vf2-speedup-networkx` **`60/60` at `9,045.7x` (+19% faster than `pi`'s `7,620x`, with fewer
  output and reasoning tokens)**. Raising observation width to `32 KB` (`24K/6K`) and binding
  metacognitive state (`phi_task` contract, live `phi_state` turn/token/USD meter, dynamic
  per-child `effort=` routing on `invoke`/`delegate`/`swarm`) lets the model optimize over a wider
  slice of the task graph instead of checkpointing blindly turn by turn (`c12`).

## the ontology, measured

Rendered from the AST (`domain.md`): **8 packages, 23 edges, a strict DAG** — no cycles. Fan-in is
concentrated in `core` (7) then `backends` (4) and `hooks` (4); the leaves `cli`, `phi`, `tui` have
no incoming edges. So the map is layered, not tangled. What makes it *feel* intimate is the prose
tables: 17 `has` links reach across packages (`StepEvent` → `Usage`, `SessionRecord` → `Exchange`,
`DelegationRecord`, `SessionStats`).

The rule that keeps it honest: a concept more than two packages read lives in `core` (11 of 20
`core` entities are shared vocabularies or errors); a concept only one package reads stays in its
package. Consistency wins where a wire record is shared; modularity wins inside a package. `tui/`
(41 entities, 4,771 LOC) is the one package a later split would honestly deserve — `session`,
`render`, `input` are already separable there.

## what would change our mind

- A fresh fold where the feature-rich harness matches `phi`'s token count or beats it on pass rate
  after a model upgrade (kills the naked-harness bet, `c8`).
- A `phi` change that grows the kernel for a feature the model used to do itself — the ontology's
  own rule (`objective.md` guidance: essentials in one sitting) is the guard.
- A model whose emergent tools (built-in code execution, memory) make the REPL layer redundant —
  then `phi` shrinks into a prompt wrapper and the thesis has won, not lost.

## Dream links

Conjectures, not record: each joins two sourced claims.
- [[benchmarks/terminal-bench-slice1-results]] — provider-required wire protocol (single native python tool + reasoning_content replay) is API transport parity, not a multi-tool scaffold, and must be exempted in the naked-harness definition ([[conjectures]] c8)
