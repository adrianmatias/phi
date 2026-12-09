# phi

Minimal, near-native, malleable AI harness in Python 3.14 + Pydantic.

One recursive primitive — `invoke` — over a subprocess-isolated Python REPL, dynamic `scope`,
composable typed-effect `Hook`s, and a unified `Backend` protocol spanning direct HTTP APIs and
sanctioned subscription-backed CLIs (`agy`, `gemini`, `claude`, `codex`).

## principles

- **Composition over frameworks:** orthogonal primitives (`invoke`, `scope`, `Hook` with `|`,
  `Backend`, `delegate`, `swarm`) compose cleanly without graph DSLs or plugin trees.
- **Naked simplicity, fractal recursion:** delegation (`delegate`) and parallel fan-out (`swarm`)
  are first-class citizens built directly on recursive `invoke(...)` inside the REPL, with
  inspectable child sessions (`/delegations`).
- **Open models first (`open > performant`):** open-weight models (`deepseek-flash`,
  `deepseek-v4-pro`, OpenRouter open models, local Ollama/vLLM) lead the default catalog and
  selection order; proprietary models and official CLIs swap in cleanly via the same protocol.
- **State transparency:** inputs, scoped bindings, turn `transcript`, and delegated child sessions
  are first-class and inspectable.
- **Clean isolation:** LLM-generated code runs in a child Python worker (`code.InteractiveInterpreter`)
  over typed Pydantic JSON lines — zero `eval`/`exec` in the host process, killable on timeout.
- **Sovereign backends:** swap direct APIs (`deepseek`, `openrouter`, `local`, `gemini-api`,
  `openai`) and official headless CLIs (`agy-cli`, `gemini-cli`, `claude-cli`, `codex-cli`)
  through one protocol.

## usage

```bash
uv sync
uv tool install --editable .   # optional: put `phi` on PATH globally
uv run phi                     # launch the interactive TUI (open models first)
uv run phi tui --last          # resume the most recent saved session with tail
uv run phi tui --backend deepseek:deepseek-flash --effort high
uv run phi backends
uv run phi auth                # exhaustive auth options + <unset> provider slots
uv run phi auth set deepseek   # stores key in ~/.config/phi/credentials.json (0600)
uv run phi auth rotate deepseek
uv run phi auth login agy-cli  # launches official CLI login flow
uv run phi run "Compute the 12th Fibonacci number" --json
uv run phi run "Compute the 12th Fibonacci number" --backend deepseek:deepseek-flash
```

Inside the TUI, a compact launch guide shows keys and commands: type `/` for live prefix-matching
commands, `@folder/file` for live workspace file-tree navigation, `Tab` to autocomplete/cycle,
`↑`/`↓` for persistent history, `Ctrl+←/→` for word navigation/deletion, `/select` / `/model` /
`/effort` for interactive pickers, and `/delegate`, `/swarm`, `/delegations` for first-class
delegation and parallel swarm exploration.
Pipe from any password manager with `--stdin` (e.g. `pass show deepseek/api | phi auth rotate deepseek --stdin`).

```python
from phi import BudgetPool, RecursionLimit, ReturnType, TraceHook, delegate, invoke, scope, swarm
from phi.backends import BackendRegistry

backend, model = BackendRegistry().resolve("deepseek:deepseek-flash")
guards = RecursionLimit(3) | BudgetPool(max_turns=12) | TraceHook()
with scope(backend=backend, model=model, hooks=(guards,)):
    answer = invoke(
        "Compute the factorial of 10 in Python and pass it to done().",
        hooks=(ReturnType(int),),
    )
    parts = swarm(["Summarize file A", "Summarize file B"], max_workers=2)
    review = delegate("Synthesize the summaries", inputs={"parts": parts})
```

## quality gates

```bash
uv run python -m ci gates          # all 13 deterministic gates
uv run python -m ci gates --prove  # verify every gate rejects its planted witness
uv run python -m ci domain --write # render domain.md ontology from AST
```
