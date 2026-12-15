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
