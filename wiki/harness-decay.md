# the naked-harness bet

The interpretation behind `phi`, recorded so the next rounds can attack it rather than re-derive it.
It joins two threads — the **malleable REPL** and the **ontology** — into one falsifiable claim:
harnesses are temporary scaffolding, and lean scaffolding absorbs model gains better.

## the claim

Jack Dorsey said a harness is a temporary solution to the incipient capabilities of current LLMs.
mat's bet is the same: the *naked* harness — the one that does not carry its own agent loop,
tool schema, memory layer, or compaction heuristics — benefits more from each model upgrade.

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
