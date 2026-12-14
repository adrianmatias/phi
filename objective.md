# objective

Tier 1. Static: it changes when the bet changes, not when the work advances — what is true today
lives in `now.md`.

## claim

phi is mat's minimal, near-native, malleable AI harness: one recursive `invoke` primitive over an
isolated Python REPL, dynamic `scope`, composable `Hook`s, and a unified `Backend` protocol spanning
direct HTTP APIs and sanctioned subscription-backed CLIs (`agy`, `gemini`, `claude`, `codex`).

## target

phi is a **sovereign personal instrument** (no kill date — milestone targets only):

1. **Walking skeleton**: one recursive `invoke` runs end to end through `phi.cli.main` over the
   subprocess-isolated Python REPL, enforcing `ReturnType`, `RecursionLimit`, and `BudgetPool`,
   with all 13 `ci` gates and `--prove` green.
2. **Sovereign backends**: the same `invoke` loop swaps cleanly between direct HTTP APIs (DeepSeek,
   Gemini API, OpenAI-compatible/local) and sanctioned plan-backed CLIs (`agy`, `gemini`, `claude`,
   `codex`), including heterogeneous parent/child recursion across backends.
3. **Essence budget**: the core execution kernel (`core`, `hooks`, `repl`, `runtime`) stays lean and
   readable in one sitting, and runtime dependencies stay pragmatic and small (`pydantic` at the
   wire, `rich` for terminal rendering — zero agent or orchestration frameworks).

## success scenarios

1. A parent `invoke` writes Python in the isolated REPL that calls `invoke(...)` recursively on a
   different backend and returns a Pydantic-validated value through `done(value)`.
2. A single CLI command (`uv run phi run "..." --backend gemini-cli:default`) executes a task under
   an existing provider plan via its official CLI, or via `--backend deepseek:deepseek-flash` over
   direct HTTP, with identical hooks and trace output.
3. Every change to `phi` passes `uv run python -m ci gates` (13/13) and `--prove` (13/13) with zero
   framework lock-in and zero `eval`/`exec` in host code.

## kill

None — sovereign personal instrument. Revisit scope only if maintaining `phi` stops feeling simpler
and sharper than bending a vendor harness to the same task.

## not

phi is not a framework (no LangGraph, no agent-DSL, no plugin marketplace), not a multi-tenant SaaS
or daemon, and never a credential-scraping or ToS-bypassing proxy for undocumented vendor endpoints.

## steering order

`objective > foundation > domain > code-standard > gates and behaviour tests > implementation`

| tier | file | answers |
|---|---|---|
| 1 | `objective.md` | why, and what winning is |
| 2 | `foundation.md` | the invariants every decision obeys |
| 3 | `domain.md` | what the things are called and how they relate |
| 4 | `code-standard.md` | how code is shaped, and which gate proves it |
| 5 | `uv run python -m ci gates` | the behaviour that must hold |
| 6 | `src/phi/` | the implementation, free to change under the tiers above |
