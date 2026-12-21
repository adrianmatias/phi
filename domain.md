# domain

Tier 3. The words phi uses — what each one means here and what it is not — then the ontology,
rendered from the code by `uv run python -m ci domain --write`, never typed by hand. The domain gate
fails when the rendered block is older than the code.

## language

| term | means | is not |
|---|---|---|
| invoke | the single recursive primitive: runs a model in a code-mode REPL loop until `done(value)` | a graph DSL or prompt chain |
| delegate | a first-class scoped child `invoke` recorded as an inspectable delegated session | an opaque hidden sub-call |
| swarm | parallel fan-out of independent child `invoke` tasks composed over the same `scope` and `Hook`s | a separate orchestration framework |
| scope | `contextvars`-backed dynamic bindings (inputs, hooks, backend) inherited by recursive sub-invokes | global mutable state |
| hook | a composable observer (`a \| b`) on lifecycle events that returns a typed `Effect` (`Continue`, `Abort`, `Inject`) | a middleware monkey-patch |
| effect | a closed typed instruction returned by a hook to steer the runtime loop | a side-channel exception |
| repl | a subprocess-isolated Python interpreter (`code.InteractiveInterpreter`) speaking typed JSON lines | in-process `eval`/`exec` |
| transcript | the ordered turns (prompt, code, stdout, stderr, error) exposed as a first-class REPL variable | hidden framework memory |
| backend | a uniform `complete(messages, model) -> Completion` adapter over direct HTTP or an official CLI | a vendor-locked SDK tree |
| plan bridge | a sanctioned adapter invoking an installed official CLI (`agy`, `gemini`, `claude`, `codex`) headless | token scraping or client spoofing |

<!-- ontology:begin — `python -m ci domain --write` renders this block; a stale block is red -->

## ontology

```mermaid
flowchart LR
  backends
  cli
  core
  hooks
  phi
  repl
  runtime
  tui
  backends --> core
  cli --> backends
  cli --> core
  cli --> hooks
  cli --> repl
  cli --> runtime
  cli --> tui
  hooks --> core
  phi --> backends
  phi --> cli
  phi --> core
  phi --> hooks
  phi --> runtime
  phi --> tui
  repl --> core
  runtime --> backends
  runtime --> core
  runtime --> hooks
  runtime --> repl
  tui --> backends
  tui --> core
  tui --> hooks
  tui --> runtime
```

### backends

Sovereign model backends: unified Backend protocol over direct HTTP APIs and official CLIs.

| entity | kind | is | has | what it is |
|---|---|---|---|---|
| `AuthSource` | vocabulary |  |  | Where a backend's active authentication originates. |
| `CredentialRecord` | wire |  |  | One stored provider secret with rotation metadata. |
| `CredentialFile` | wire |  | CredentialRecord | Versioned JSON document persisted at `${XDG_CONFIG_HOME:-~/.config}/phi/credentials.json`. |
| `AuthStatus` | wire |  | AuthSource | Safe, secret-free authentication status for one provider. |
| `RotationResult` | wire |  |  | Confirmation returned after setting or rotating a stored provider secret. |
| `CredentialStore` | component |  |  | Atomic, 0600-permission local credential store with env-var precedence and rotation tracking. |
| `BackendStatus` | wire |  |  | Availability snapshot for one registered backend provider on this machine. |
| `ModelInfo` | value |  | Effort, Prices | Known or discovered model preset, context window, openness, and effort capabilities. |
| `Backend` | component |  |  | Uniform completion interface shared by direct HTTP APIs and official CLI plan bridges. |
| `CliSpec` | value |  | Effort | Declarative invocation contract for one official headless provider CLI. |
| `CliBackend` | component | Backend |  | Executes one sanctioned vendor CLI in headless print mode under the user's plan. |
| `HttpSpec` | value |  |  | Declarative endpoint definition for an OpenAI-compatible HTTP provider. |
| `OpenAICompatibleBackend` | component | Backend |  | Direct HTTP client for DeepSeek, OpenRouter, OpenAI, and local OpenAI-compatible servers. |
| `GeminiApiBackend` | component | Backend |  | Direct HTTP client for Google's official Gemini generateContent API. |
| `BackendRegistry` | component |  |  | Catalog of direct HTTP and official CLI backends resolvable by `provider[:model]`. |

### cli

Thin command-line run layer: argument parsing, worker entry point, and exit codes.

No entities: a run layer or a module of pure helpers.

### core

The kernel: typed errors, wire models, transcript state, and lifecycle event values.

| entity | kind | is | has | what it is |
|---|---|---|---|---|
| `PhiError` | error |  |  | Base error for every domain refusal raised by phi. |
| `BackendError` | error | PhiError |  | A model backend could not be resolved, reached, or decoded. |
| `AuthError` | error | PhiError |  | A provider credential could not be read, validated, rotated, or authenticated. |
| `ReplError` | error | PhiError |  | The subprocess Python REPL failed to start, timed out, or broke its wire protocol. |
| `BudgetExceededError` | error | PhiError |  | A shared BudgetPool ran out of allowed turns or tokens. |
| `RecursionLimitError` | error | PhiError |  | A recursive invoke exceeded the active RecursionLimit depth. |
| `ReturnValidationError` | error | PhiError |  | The model exhausted its turns without returning a value matching the requested schema. |
| `RunInterruptedError` | error | PhiError |  | Execution was cancelled, stopped, or emergency-killed by a user interrupt hotkey. |
| `Role` | vocabulary |  |  | Speaker role in a model conversation. |
| `Effort` | vocabulary |  |  | Reasoning effort level forwarded to backends that support configurable thinking depth. |
| `ToolCall` | wire |  |  | One native function tool call requested by a model turn. |
| `Message` | wire |  | Role, ToolCall | One message sent to a model backend. |
| `Usage` | wire |  |  | Token counts reported by a backend for a single completion. |
| `Prices` | value |  |  | Vendor list prices in USD per 1M tokens: uncached input, cached input, and output. |
| `Completion` | wire |  | ToolCall, Usage | Single model turn returned by a Backend. |
| `Turn` | wire |  |  | One REPL step recorded in the transparent transcript exposed to the model. |
| `Invocation` | wire |  | Effort, Message | Parameters describing a single invoke call. |
| `EventKind` | vocabulary |  |  | Lifecycle point at which composable hooks observe or steer execution. |
| `EffectKind` | vocabulary |  |  | Action a hook returns to steer the runtime loop. |
| `InterruptLevel` | vocabulary |  |  | Escalating interruption severity across current and delegated invocations. |
| `Effect` | value |  | EffectKind | Typed instruction returned by a Hook after inspecting a StepEvent. |
| `StepEvent` | value |  | EventKind, Usage | Snapshot of one lifecycle moment passed to every active Hook. |

### hooks

Composable lifecycle hooks: typed-effect observers that constrain, validate, and trace invoke.

| entity | kind | is | has | what it is |
|---|---|---|---|---|
| `Hook` | component |  |  | Composable lifecycle interceptor that observes a StepEvent and returns a typed Effect. |
| `CompositeHook` | component | Hook |  | Algebraic composition of multiple Hooks executed left-to-right as a single Hook. |
| `RecursionLimit` | component | Hook |  | Guards recursive invoke depth across nested sub-invokes. |
| `BudgetPool` | component | Hook |  | Shared turn, token, and USD budget enforced across an invocation tree. |
| `ProgressHook` | component | Hook |  | Streams one compact JSON line per completed model turn so a live run is observable. |
| `ReturnType` | component | Hook |  | Validates the value passed to done(value) against a Pydantic-compatible type. |
| `TraceHook` | component | Hook |  | Records every lifecycle StepEvent in memory for inspection and replay. |
| `InterruptController` | component |  |  | Thread-safe multi-level interruption coordinator across root and delegated sessions. |
| `InterruptHook` | component | Hook |  | Composable Hook binding an InterruptController into every Runtime lifecycle checkpoint. |

### phi

phi: minimal near-native malleable AI harness built around recursive invoke.

No entities: a run layer or a module of pure helpers.

### repl

Subprocess-isolated Python REPL speaking typed Pydantic JSON lines.

| entity | kind | is | has | what it is |
|---|---|---|---|---|
| `FrameKind` | vocabulary |  |  | Discriminator for every JSON-line frame exchanged over the REPL pipe. |
| `CallbackKind` | vocabulary |  |  | Discriminator for recursive callbacks emitted from the REPL worker. |
| `WireFrame` | wire |  | FrameKind | Single newline-delimited JSON envelope sent across the host-worker pipe. |
| `EvalRequest` | wire |  |  | Code block and transparent state sent by the host to execute in the REPL worker. |
| `EvalResponse` | wire |  |  | Observed outcome of running one Python block inside the isolated REPL worker. |
| `CallbackRequest` | wire |  | CallbackKind | Recursive invoke, delegate, or parallel swarm request emitted by the REPL worker. |
| `CallbackResponse` | wire |  |  | Result of a host-executed recursive invoke sent back into the waiting REPL worker. |
| `SubprocessRepl` | component |  |  | Context manager running one isolated `phi.cli.worker` child process per invocation. |
| `WorkerSession` | component |  |  | Stateful REPL worker serving EvalRequest frames and emitting recursive CallbackRequests. |

### runtime

Recursive execution engine: dynamic scope, code extraction, and the invoke REPL loop.

| entity | kind | is | has | what it is |
|---|---|---|---|---|
| `WorkspaceContext` | value |  |  | Builds a byte-invariant static anchor prefix shared across turns, sessions, and children. |
| `CodeExtractor` | component |  |  | Extracts executable Python source from a model completion. |
| `PromptBuilder` | component |  |  | Constructs initial prompts and formatted REPL turn observations. |
| `Runtime` | component |  |  | Executes an Invocation inside an isolated SubprocessRepl with composable Hooks. |
| `TurnNode` | value |  |  | One executed REPL stage projected from its Python AST and outcome. |
| `ChildEdge` | value |  |  | One recursive invoke, delegate, or swarm child call emitted from a parent turn. |
| `ExecutionGraph` | component |  |  | Builds a live, non-parametric dataflow and recursion DAG from executed REPL turns. |
| `ScopeFrame` | value |  | Backend, BackendRegistry, Hook | Immutable snapshot of active backend, registry, hooks, bindings, prefix, and depth. |
| `Scope` | component |  |  | Context manager merging dynamic bindings, hooks, and backend into ACTIVE_SCOPE. |

### tui

Near-native interactive TUI: persistent sessions, slash commands, telemetry, and ANSI rendering.

| entity | kind | is | has | what it is |
|---|---|---|---|---|
| `TraceZoom` | vocabulary |  |  | Live observability detail level toggled via `/zoom` or `Ctrl+O` mid-execution. |
| `ActivityHook` | component | Hook |  | Lifecycle Hook animating FlightPanel and emitting zoomable hierarchical live traces. |
| `TuiConfig` | value |  | Effort | Startup options for one interactive phi TUI session. |
| `TuiStreams` | value |  |  | Explicit text I/O streams bound to one TuiApp instance. |
| `TuiApp` | component |  |  | Near-native interactive TUI over stdin/stdout with pinned FlightPanel and persistence. |
| `CommandSpec` | value |  | SlashCommand | One slash command's name, usage syntax, summary, and aliases shown in `/help`. |
| `SelectionHooks` | value |  |  | Interactive terminal callbacks used by `/select`, `/model`, `/effort`, and `/delegations`. |
| `CommandOutcome` | value |  | SessionRecord, TraceZoom | Result of executing one slash command: updated session, lines, delegation tasks, exit flag. |
| `CommandRouter` | component |  |  | Parses, completes, and executes `/` commands against BackendRegistry and SessionStore. |
| `FileTreeCompleter` | value |  |  | Completes `@folder/file` tokens against the local workspace directory tree. |
| `WatcherCallbacks` | value |  |  | Optional live UI callbacks invoked by InterruptWatcher on zoom, steer, inspect, and notice. |
| `InterruptWatcher` | component |  |  | Watches a TTY non-blockingly during invoke() and dispatches escalating interrupt hotkeys. |
| `Theme` | value |  |  | Declarative ANSI color schema shared across prompts, markdown, highlighting, and pickers. |
| `Highlighter` | value |  | Theme | Syntax and slash-command highlighter using stdlib tokenize and the active Theme. |
| `MarkdownRenderer` | value |  | Theme | Rich-backed terminal Markdown renderer with reflow-safe line trimming and NO_COLOR fallback. |
| `FlightPanel` | component |  |  | Pins a live two-row telemetry and action bar to the bottom of a TTY. |
| `LiveMetrics` | value |  | Usage | In-flight activity, action bar hints, workspace/branch, and mid-turn tokens for FlightPanel. |
| `TuiRenderer` | value |  | Theme | Renders headers, status bars, responses, suggestions, pickers, and command tables. |
| `TurnTelemetry` | value |  | Usage | Measured token, cache, status, and wall-clock telemetry from one completed exchange. |
| `SessionStats` | wire |  |  | Cumulative token, context-window, and prompt-cache telemetry for one session. |
| `Exchange` | wire |  | DelegationStep, Effort, Usage | Single prompt/answer exchange stored in a session ledger. |
| `DelegationStep` | wire |  |  | One REPL step captured inside a root exchange or delegated/swarm child run. |
| `DelegationRecord` | wire |  | DelegationStep, Usage | Persisted record of one delegated or swarm child invocation for TUI exploration. |
| `SessionRecord` | wire |  | DelegationRecord, Effort, Exchange, Message, SessionStats | Persistent conversation state, workspace metadata, and telemetry for one phi TUI session. |
| `WorkspaceProbe` | component |  |  | Zero-subprocess inspector for working directory, git branch, and descriptive titles. |
| `SessionStore` | component |  |  | Atomic JSON persistence for phi TUI sessions under XDG_STATE_HOME. |
| `SpiralConst` | value |  |  | Single-point geometry constants governing the framed golden-spiral cascade. |
| `SpiralTone` | vocabulary |  |  | Visual role assigned to each cell or span of a framed golden spiral. |
| `Glyphs` | value |  |  | Cohesive golden-spiral and φ iconography shared across TUI prompts, panels, and traces. |
| `GoldenSpiral` | value |  |  | Largest-square cascade in a φ frame: each cut leaves a square, its quarter arcs chain in. |
| `KeyKind` | vocabulary |  |  | Decoded terminal keystroke event kind. |
| `KeyEvent` | value |  | KeyKind | Single decoded keystroke from the interactive terminal. |
| `CompletionItem` | value |  |  | One prefix-matching command, argument, or `@file` candidate for autocomplete display. |
| `HistoryStore` | component |  |  | Persistent line history for arrow-up/down navigation under XDG_STATE_HOME. |
| `KeyReader` | component |  |  | Context manager putting a TTY into cbreak/no-echo mode and decoding ANSI key events. |
| `LineEditor` | component |  |  | Interactive prompt editor with live highlighting, prefix suggestions, Tab, and history. |
| `TerminalPicker` | component |  |  | Inline scrollable arrow-key selection menu and text prompt for interactive TUI switching. |
| `SlashCommand` | vocabulary |  |  | Canonical `/` slash commands shared across router, banner, action bar, and TUI app. |
| `Hotkey` | vocabulary |  |  | Canonical interactive TUI hotkey labels shared by banner, help, watcher, and activity. |
| `ModalKind` | vocabulary |  |  | Live TUI modal states temporarily suspending streaming trace output. |
| `TuiConst` | value |  | Hotkey, SlashCommand | Shared TUI defaults, curated command groups, and canonical hotkey hint tables. |

<!-- ontology:end -->
