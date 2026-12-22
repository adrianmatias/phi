# phi — agent contract

Portable rules, read first by any agent in this repository, in any harness. One file; do not
duplicate it.

## entry (every session)

1. Read the tiers in order: `objective.md` → `foundation.md` → `domain.md` → `code-standard.md`.
2. Read `now.md` (what is true today) and the **latest prompt at the bottom of `log/mat.md`**: that
   is the task.
3. Read the skill whose trigger matches (table below), `wiki/learnings.md` when touching its
   failure classes, and `wiki/conjectures.md` for live falsifiable bets, then only the files needed.
4. Do the work. Close the round: gates green, `now.md` rewritten, `log/agt.md` appended, the lesson
   (if the round cost one) in `wiki/learnings.md`, moved bets in `wiki/conjectures.md`, and the
   procedure (if it will recur) in `skills/`.

Steering: `objective > foundation > domain > code-standard > gates and behaviour tests >
implementation`. Lower tiers obey higher ones; a conflict escalates upward.

## the round

A round runs from a prompt to a green tree; `log/mat.md` (director, append-only) and `log/agt.md`
(agent, append-only) never mix voices, and `now.md` compresses both. **Verify the prompt before
working:** restate scope, out-of-scope, and binding constraints in a few lines against `log/mat.md`
before the first edit; ask when the restatement and prompt disagree.

## rhythm

Each round is one breath. **Expand**: generate paths toward the objective, build, make it work.
**Compress**: judge against the objective, kill with reasons, fold what survived into fewer
concepts, lines and files, name the one next move (`skills/compress`). Say which phase the round is
in; end every round compressed.

## roles and models

Machine-local config: roles are portable, routes live here alone (`skills/delegate`). Prefer open,
routable models (`foundation.md` §sovereignty); a route that won on our own work keeps the row.

| tier | route (2026-12) | effort | billing | for |
|---|---|---|---|---|
| director | mat | — | — | direction, judgement, pushes |
| base | `deepseek/deepseek-flash` | max | per-token pool, shared | lanes, bulk, extraction, drafts |
| capable | `gemini/gemini-helium` or `gemini/gemini-4-neon` (plan; base route at limit) | high | plan | the integrator's work: plans, merges, code |
| wisdom | `gemini/gemini-4-neon` (plan; base route at limit) | xhigh | plan | judgement nothing cheaper can make |
| critic | `deepseek/deepseek-flash` (main, if not author; else `minimax/minimax-m4` or `moonshotai/kimi-k3.1-pro`) | max | per-token pool | review, adversarial passes |

The critic is a runtime pairing (never the author's family; `deepseek/deepseek-flash` at `max` when
it did not author, else another family). While the Gemini plan is at its limit, capable and wisdom
use the base route. Two separate purses: never run parallel lanes on a plan
quota, never spend a paid strong route on bulk. Default pattern: one session, direct.

## log

- `log/mat.md` — the director's log. Append-only; never edit it.
- `log/agt.md` — the agent's replies: append-only, one entry per round, H1 = `# YYYY-MM-DD`, topic
  subsections under `##`. Never rewrite, reorder or delete an earlier entry.

## skills

Procedures that recur live in `skills/<name>/SKILL.md`. Read the one whose trigger matches before
starting; fix a skill when it was wrong, and propose the fix to ini when it holds beyond phi.

| skill | use when |
|---|---|
| `kickoff` | the project starts or its bet changes |
| `mode` | writing or changing code: make it work, make it right, practice |
| `review` | a change, plan or artifact needs a critic from another family |
| `delegate` | work could fan out: roles, patterns, briefs, integration |
| `restructure` | reshaping code without changing behaviour |
| `compress` | a round ends, or code, docs or skills have grown |
| `dream` | logs outpace docs or wiki, or `wiki/conjectures.md` stalls: replay, pair, judge |
| `harvest` | a lesson holds beyond this project, or ini has moved on |
| `autoresearch` | a benchmark round: state the bet, freeze the fold, try, measure, keep or discard |

## gates

`uv run python -m ci gates` — red blocks the change; `--prove` plants a defect per gate in a scratch
copy. Rules and the gate table: `code-standard.md`. Debt recorded in `ci/ceilings.json` only
shrinks. `.githooks/pre-push` (`git config core.hooksPath .githooks`) blocks pushes to `main` when
red.

## do

- **Verify before writing; write by genre.** Check figures, quotes and results at the source and
  state experimental scope or uncertainty honestly, without turning verification into a quota on
  prose. Essays lead with the insight and sources at the end; architecture maps lead with the idea,
  diagrams and empirical results; empirical field maps keep headline figures and evidence labels.
  Compile knowledge once; do not re-retrieve it every session.
- Guides for the director: concise and complete. His attention is the bottleneck.
- Refactor first, then change. One decision in one place. Subtract before you add.

## don't

- Don't put volatile state in an anchor: status and queue go to `now.md`.
- Don't pin a vendor into a skill or a gate: models, routes, effort and billing live in `## roles and models` alone.
- Don't install orchestration frameworks (LangGraph, SDK trees, routers) to feel agentic.
- Don't scrape credentials, spoof vendor clients, or call undocumented private endpoints.
- Don't commit or push unless the director says so.

## commands

```
uv sync                                        # the environment, from uv.lock
uv run python -m ci gates                      # every gate (--prove, --record, --only <gate>)
uv run pytest                                  # the behaviour suite alone
uv run python -m ci domain --write             # re-render the ontology into domain.md
uv run phi --help                              # the phi CLI
```
