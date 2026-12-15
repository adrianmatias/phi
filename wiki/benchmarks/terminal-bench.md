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
