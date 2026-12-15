# Terminal-Bench via Harbor — the first public `phi` row (2026-12-15)

`c10` in `wiki/conjectures.md`: a public, non-saturated yardstick for harnesses. The boards rank
models (`wiki/benchmarks/public-benchmarks.md`), so the only way to get a harness row is to plug the
harness into **Harbor** and run the public task set.

## what was built

- **Rootless Docker under the user** (no sudo): `docker-rootless-extras` 29.10.2 + the Arch
  `slirp4netns`/`libslirp`/`fuse-overlayfs` payloads in `~/.local/bin` and `~/.local/lib`, the
  systemd **user** unit `docker.service` enabled and running, socket `/run/user/1000/docker.sock`,
  `DOCKER_HOST` exported in `.bashrc` above the interactive guard and in `.bash_profile`.
  `docker run --rm alpine:3.20 echo OK` → `OK`.
- **`skills/autoresearch/scripts/phi_harbor_agent.py`**: a `PhiAgent(BaseAgent)` adapter for Harbor.
  `options_model = PhiAgentOptions` (`backend`, `api_key_name`, `api_key`, `effort`, `max_turns`,
  `timeout`) gives `--ak` kwargs and lets `harbor agent schema phi_harbor_agent:PhiAgent` describe
  them. `setup()` installs `uv` and a locally built `phi` wheel (uploaded into the container — a
  `git+https://github.com/...` install fails inside the task container because there are no git
  credentials); `run()` executes `phi run --json` on the instruction and copies the trace's token
  usage into Harbor's `AgentContext`.
- A local smoke task (`hello`: write `42` to `answer.txt`) passes end to end: **reward 1.0**, with
  `agent_result = {n_input_tokens: 482, n_cache_tokens: 256, n_output_tokens: 194}` copied from
  phi's trace.

## the first Terminal-Bench 4.1 run

`harbor run -d terminal-bench/terminal-bench@5 -l 1 -a phi_harbor_agent:PhiAgent -m
deepseek:deepseek-flash --ak effort=high --ak api_key_name=DEEPSEEK_API_KEY --ak api_key=…`
picked the task **`vllm-deepseek-streaming`** (find and fix a streaming-parse corruption in the
`vllm` repo, `/app/vllm`).

- **Reward 0.0, no exception.** The agent's own log says why:
  `phi error: invocation exceeded max_turns=60 without calling done(value)`.
- So the first public datum is **not a crash and not a wrong answer** — it is a **turn-budget
  exhaustion** on a real repo-scale debugging task: 60 turns was not enough (the task allows
  28,800 s of agent time). The obvious next knob is `--ak max_turns=120` or `200`, and possibly
  `--timeout 300`.
- Cost/tokens for the run are recorded in the trial's `agent/phi_debug.json` trace.

## what this means for `c10`

`c10` is **still open** and now **testable**: the pipeline works end to end (Harbor → docker →
container → phi → verifier → reward). One data point is not a row; the next step is a 5-task slice
with the turn budget raised, compared against the public Terminal-Bench 4.1 numbers (top 71.2%,
median 39.4%). Note the public board itself lists **no `phi`**, and no model twice under different
agents — which is exactly why running it ourselves is the only comparison available.

## protocol notes

- Task selection: `-l 1` picks one task from the dataset; set `-l N` for a slice.
- The docker base images come from `harborframework/terminal-bench:...` and build under rootless
  Docker (overlayfs, cgroup v2).
- Record `reward`, `agent_result` tokens, and the reason for a zero (`max_turns` vs test failure)
  separately — a 0 from a turn cap is a different signal from a 0 from a failed test.


## round 46 — a $1 per-eval budget, error tracking, and the first parallel slice (2026-12-15)

mat's three asks: *budget: 1 usd per harness eval; track data to allow error inspection;
if a complete test round is available, eval in parallel.*

- **Price sheet is code now.** `Prices(uncached_in, cached_in, out)` in `core/models.py` (USD per 1M
  tokens, `usd(usage)` prices cached input separately), `ModelInfo.prices` filled for
  `deepseek:deepseek-flash` (0.15 / 0.015 / 0.60), `openrouter:minimax/minimax-m4` (0.80 / 0.05 /
  3.10) and `openrouter:deepseek/deepseek-v4.1-flash-1214` (0.15 / 0.003 / 0.60);
  `BackendRegistry.prices_for(spec)`. `BudgetPool` gained `max_usd` + `prices` (raises
  `BudgetExceededError("cost budget exceeded: ...")`); `phi run --max-usd` hooks it to the resolved
  model's prices.
- **Error inspection in the payload.** `phi run --json` is now
  `{"result", "error", "usage": {input,output,cached}, "cost_usd", "trace"}` — a `PhiError` keeps
  the JSON shape with `error` filled and exit 1, so the Harbor adapter records the refusal as data
  rather than losing stdout. `PhiAgent._record_usage` copies tokens + `cost_usd` into Harbor's
  `AgentContext` and the phi error into `context.metadata["error"]`.
- **Adapter defaults raised** for repo-scale tasks: `max_turns` 60 → 200 (bound ≤ 400), `timeout`
  180 → 300, plus `--ak max_usd=1.0`.
- **Smoke proved the wiring:** local `hello` → reward 1.0, `usage 1095/217/640`, `cost_usd
  0.000208` captured in `AgentContext`.
- **Slice launched in parallel:** `harbor run -d terminal-bench/terminal-bench@5 -l 5 -n 5 ...`,
  job dir `/tmp/htask/tb-slice1/phi-tb-slice1`. First trial to finish: **`gsea-proteomics` reward
  0.0** — 11/16 checks pass, 5 fail (`test_positive_correlation_entries`,
  `test_borderline_groups_nom_p`, `test_leading_edge_size_per_group`,
  `test_leading_edge_intersection`, `test_top_protein_per_group`), cost **$0.0346** for 452,702 in
  / 425,600 cached / 40,297 out, `error == ""` (a real wrong-answer, not a turn cap).
  `fp8-rmsnorm-gemm` errored before any turn: it requests an H100 GPU and rootless Docker has none —
  an infra error, not a phi datum. The remaining three were still running when this round closed.
- **Protocol note for the next round:** read `/tmp/htask/tb-slice1/phi-tb-slice1/result.json` and
  each `*/result.json` + `agent/phi_debug.json`; a GPU-requesting task must be recorded as an
  environment error (not counted as a harness failure).


## round 47 — observability of a running eval (2026-12-15)

mat: *"deepseek keeps reporting ongoing cost, but i have no observability of the running tasks"*.

- **`ProgressHook`** (`hooks/base.py`): on every `MODEL_EXIT` it writes one JSON line — `run_id,
  depth, turn, input_tokens, cached_tokens, output_tokens, usd, elapsed_s` — to a sink and/or an
  append-only file. `phi run --progress` streams it to stderr; `--progress-file <path>` appends to
  a file (`tail -f` friendly, atomic line per turn).
- **Harbor adapter**: `run()` passes `--progress-file /logs/agent/phi_progress.jsonl` and a
  background `_poll_progress` task mirrors that file to the trial's `logs/phi_progress.jsonl`
  every 60 s while the container runs — so an in-flight trial shows its turns, tokens, and USD
  before it finishes.
- **Cost/usage stay in the payload**: `{"result","error","usage","cost_usd","trace"}`.
- **R6-J is kept** (`wiki/benchmarks/r6-j-fold.md`): open-ended prompts from mat's real work, a
  frozen 5-criterion 0–4 rubric per task, a judge outside the arms (`gemini-4-neon-xhigh` via
  `agy-cli`), a hand-scored agreement sample on 2 prompts, and no cost comparison unless the band
  splits. Written, not yet run.
- Slice 1 status at close: `gsea-proteomics` 0.0 (11/16, $0.0346, real wrong answer),
  `fp8-rmsnorm-gemm` infra error (H100 GPU absent under rootless Docker), `formal-crypto`,
  `vf2-speedup-networkx`, `vllm-deepseek-streaming` still running after ~1 h.


## round 48 — delegated comparator arms: the first split (2026-12-15)

mat: *"continue. if there is a valid eval for a harness and its traces, we can launch a delegated
set for other ones and compare."*

- **Slice 1 phi finished:** `gsea-proteomics` 0.0, `vf2-speedup-networkx` 0.0 (4289x speedup <
  5000x), `vllm-deepseek-streaming` 0.0 (4/7 tests), `formal-crypto` infra (verifier mount +
  DeepSeek `IncompleteRead`), `fp8-rmsnorm-gemm` infra (H100 GPU).
- **Delegated comparators on the 3 valid tasks:** `pi` (1/3 — **passed vf2 at 7620x for $0.313**,
  19m), `hermes` (0 valid — installer needs `libXi.so.6`), same model, same tasks, `-n 2`.
- **First non-saturated public row**: `pi` beat `phi` on vf2 (7620x vs 4289x) at 43% of the cost;
  equal 0 on vllm (same 4 tests failed) and gsea.
- **Bug fixed from the slice:** `_post_json` retried `HTTPError`/`URLError` only; a truncated
  chunked body (`http.client.IncompleteRead`) escaped and killed the `formal-crypto` run —
  now retried, with a behaviour test.
- Results page: `wiki/benchmarks/terminal-bench-slice1-results.md`; raw rows
  `wiki/benchmarks/terminal-bench-slice1.jsonl`.



## round 50 — `c11` native `python` tool + observability, superficial validation, detached slice-1 launch (2026-12-15)

mat: *"ok, maybe the composition is reducing the need for high effort · try to improve the
observability, address the weakness based on your rich insights and perform some superficial evals
to validate · if progress measured or credible, launch the new benchmark round. not from agy/gemini."*

- **Wired `c11` (`src/phi/core/models.py`, `backends/{base,http,registry,cli}.py`, `runtime/engine.py`):**
  - Added `Role.TOOL`, `ToolCall`, `Message.reasoning_content`/`tool_calls`/`tool_call_id` +
    `text_for_plain_transport()`, `Usage.reasoning_tokens`, and `Completion.reasoning_content`/`tool_calls`.
  - Enabled single native tool `python(code)` on `deepseek`, `openrouter`, and `openai` HTTP specs,
    preserving `reasoning_content` across `role="tool"` turns inside the active user turn on
    `deepseek` and `openrouter` (while keeping markdown-fence fallback for `CliBackend`,
    `GeminiApiBackend`, `local`, and text-only replies, and closing any dangling `tool_call_id`s
    on TUI `prefix_messages` resume).
- **Observability upgrades (`src/phi/hooks/base.py`, `skills/autoresearch/scripts/phi_harbor_agent.py`):**
  - Parsed `completion_tokens_details.reasoning_tokens` into `Usage.reasoning_tokens`; surfaced
    `reasoning_tokens` + `cache_pct` in `ProgressHook` and `reasoning_tokens` + `code[:400]` +
    `error[:200]` in `TraceHook.summary()`.
  - Fixed `phi_harbor_agent.py`: persists full untruncated `phi_trace.json`, ensures
    `mkdir -p /logs/agent`, polls `phi_progress.jsonl` every 15 s (down from 60 s) with a bounded
    final sync, and records `turns`, `reasoning_tokens`, `effort`, and `error` in Harbor metadata.
- **Superficial live validation (`deepseek:deepseek-flash`):**
  - **Single-turn wire probe:** `WITH_TOOLS` vs `NO_TOOLS` cut turn-1 reasoning `6.6×` (`26` vs `173`)
    and total output `3.1×` (`169` vs `518`).
  - **4-turn live inspection trace:** HTTP 200 across all 4 turns, zero protocol errors, interleaved
    thinking verified (`reasoning_tokens`: `0 → 7 → 112 → 0`, `92.6%` final cache hit).
  - **Multi-file `mini_dag` A/B (7 deterministic checks including 2000-node perf):**
    - `legacy_high`: PASS, `11` turns, `4` protocol errors, `75.6%` cache, `5,944` out (`959` reason), `$0.0051`, `22.1s`.
    - `c11_high`: PASS, `9` turns, `1` proto err, **`94.6%` cache (`98.5%` peak)**, `12,595` out (`3,054` reason; post-plan dropped `8×`: `2038 → 242 → 263 → 258 → 253 → 0 → 0`), `$0.0093`, `42.9s`.
    - `c11_low`: PASS, **`5` turns**, **`0` proto errs**, `84.9%` cache (`96.9%` peak), `6,129` out (`1,030` reason: `0 → 0 → 832 → 122 → 76`), **`$0.0043`**, **`20.0s`** (fastest & cheapest).
  - **Harbor local `hello` smoke:** reward **`1.0`** in `20s` total (`2.3s` agent, 3 turns, `53` reasoning tokens, `$0.00029`); verified full `phi_trace.json` (`5.2 KB`) and `phi_progress.jsonl` (`3` turns).
- **Detached benchmark round launched (outside agy/gemini):** `systemd-run --user --unit=phi-tb-c11`
  running `phi-tb-slice1-c11-high` (`effort=high`, `max_usd=1.0`, `-n 2`) followed by
  `phi-tb-slice1-c11-low` (`effort=low`, `max_usd=0.5`, `-n 2`) on the 3 valid slice-1 tasks
  (`gsea-proteomics`, `vf2-speedup-networkx`, `vllm-deepseek-streaming`). Logs:
  `/tmp/htask/tb-slice1-c11.log` and `/tmp/htask/tb-slice1-c11-{high,low}/**/phi_progress.jsonl`.



## round 51 — `c11` slice-1 scored (`-71%` output, `2.7×` faster), isolated-Python ABI bug fixed, R6-J frozen (2026-12-15)

mat: *"the phi-tb-c11 is complete · go ahead."*

- **Scored `phi-tb-c11.service` (6/6 valid trials, 0 exceptions; appended to `terminal-bench-slice1.jsonl`, 17 rows total):**
  - `c11-high` vs Round 48 `phi` (same `effort=high`, standardized `$0.15/$0.015/$0.60`):
    - `gsea-proteomics`: `0.0` (`11/16`), `30` turns, `21.6k` out (`-46%`), `96.3%` cache, **`$0.0225`** (`-35%`, **10% cheaper than `pi`'s `$0.0249`**, more checks than `pi`'s `10/16`), `4.0m`.
    - `vf2-speedup-networkx`: `0.0` (`54/60`), `96` turns, `239.4k` out (`-70%` / `3.33×`, `1.20×` `pi`), `99.6%` cache, `$0.3770` (`-48%`), `30.5m` (`-57%`) — **speed gate PASSED at `5910.6x`**; only the 6 `TestAllIsomorphisms` checks failed on the 1-word export name (`vf2pp_all_isomorphisms` vs `vf2pp_all_graph_isomorphisms`).
    - `vllm-deepseek-streaming`: `0.0` (`3/7`, same 4 failed as `pi`), `234` turns (`152` root + `82` across 6 `swarm()` reviews), `262.5k` out (`-73%` / `3.71×`), `99.1%` cache, `$0.5392` (`-38%`), `21.0m` (`-71%` / `3.4×` faster).
    - **Total `c11-high` vs R48 `phi`:** output `1.81M → 524k` (**`-71%` / `3.46×`**), wall `148m → 55.5m` (**`2.67×`**), std USD `$1.636 → $0.939` (`-43%`).
  - `c11-low` (`effort=low`, `max_usd=0.5`): `gsea` `11/16` (`$0.040`, `4.2m`), `vllm` `3/7` (`132k` out, `$0.372`, `20.4m`), `vf2` **`12.3m` / `$0.204` / `148k` out** (faster & cheaper than `pi`'s `19.1m` / `$0.282`!) with all 4 exports — scored `0/60` solely because `sysconfig` inside uv's isolated Python 3.14 REPL compiled `_vf2.cpython-314-x86_64-linux-gnu.so`, unimportable by the container's Python 3.12 verifier.
- **Fixed two root-cause bugs exposed by `phi_trace.json` (`src/phi/runtime/engine.py`, `tests/test_runtime.py`):**
  - Added `PromptBuilder.detect_host_python()`, bound `phi_host_python` in REPL inputs, and printed `host python = <path> (REPL is isolated Python 3.14)` in `Runtime:` whenever the project/system Python differs from `phi`'s venv.
  - Clarified `TOOL_SYSTEM_PROMPT` (`done(value)` is a Python function called inside `python`, not a separate tool; batch multi-command checks instead of tiny 1-line turns).
- **Frozen R6-J fold (`wiki/benchmarks/r6-j-fold.md`):** wrote all 4 real-work tasks (`r6j_01_memo`, `r6j_02_plan`, `r6j_03_refactor`, `r6j_04_analysis`), anchored 0–4 rubrics, binary hard gates, and blind `gemini-4-neon-xhigh` judge schema.
- **Launched detached verification (`phi-vf2-hostpy.service`, outside agy/gemini):** re-runs `vf2-speedup-networkx` at `effort=low` (`max_usd=0.35`) then `effort=high` (`max_usd=0.50`) on the rebuilt wheel to verify the `phi_host_python` fix (total cap `$0.85`).


## round 52 — `vf2` 60/60 PASS (`9,046x`), metacognitive REPL, R6-J scored, 10-task Slice 2 launched (2026-12-15)

- **Scored `phi-vf2-hostpy.service` (`terminal-bench-slice1.jsonl`, now 19 rows):**
  - **`phi-c11-hostpy-high`:** **`reward=1.0`, `60/60` checks, `9,045.7x` geomean speedup (`+19%` faster than `pi`'s `7,620.2x`), `86` turns (vs `pi` `85`), `198.3k` out tok (vs `pi` `199.5k`), `120.9k` reasoning tok (vs `pi` `122.4k`), `99.6%` cache, `$0.3044` std USD, `25.9m`.**
  - **`phi-c11-hostpy-low`:** compiled `cpython-312.so` (ABI fix verified), **`9,973.9x` speed PASS** in `16.1m` for **`$0.1765`**, `52/60` (same 1-word export typo + 2 graph-mutation edge cases).
- **Metacognitive REPL upgrade (`src/phi/{repl/protocol,repl/worker,runtime/engine}.py`):** bound `phi_task` (original contract) and live `phi_state` (`turn/max_turns/depth/effort/tokens/usd`), wired per-child `effort=` routing on `invoke`/`delegate`/`swarm`, added graceful `done` tool alias, and (post-R6-J) raised `MAX_OBSERVATION_CHARS` from `8_000` (`4K/2K`) to `32_000` (`24K/6K`).
- **Frozen & launched unseen 10-task TB Slice 2 (`wiki/benchmarks/terminal-bench-slice2-fold.md`):** detached `phi-tb-slice2.service` running `phi` then `pi` on 10 unseen heterogeneous CPU tasks (`deepseek-flash` @ `high`, `max_usd=1.0`, `-n 2`, outside agy/gemini).
- **Fixed `curl`-less container setup (`skills/autoresearch/scripts/phi_harbor_agent.py`):** Slice 2 exposed `ks-solver-cpp` and `ontology-kg-querying` failing `setup_rc=127` (`curl: command not found`) while silently proceeding to fake `reward=0.0`; adapter now uploads host `uv` (`manylinux_2_17`, no `curl` needed) and raises `RuntimeError` on non-zero `setup()` return code.
