"""Harbor agent adapter: run `phi` inside a Harbor task container.

    uv run --with harbor harbor run -p <task-dir> \
        -a phi_harbor_agent:PhiAgent -m deepseek/deepseek-flash \
        --ak effort=high --ak api_key_name=DEEPSEEK_API_KEY --ak api_key=sk-...

`setup(environment)` installs uv + phi inside the container; `run(...)` executes
one `phi run --json` on the instruction and copies phi's trace usage into
Harbor's `AgentContext`.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import shlex
import shutil
from pathlib import Path
from typing import Annotated, Any, override

from harbor.agents.base import AgentOptions, BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from pydantic import Field

# The repo is cloned locally; a wheel is built and uploaded into the container because
# `git+https://github.com/...` needs credentials the task container does not have.
WHEEL_PATH = Path("/tmp/phi_wheel/phi-0.1.0-py3-none-any.whl")
REMOTE_PROGRESS = "/logs/agent/phi_progress.jsonl"
PROGRESS_POLL_SECONDS = 15.0
REMOTE_WHEEL = "/tmp/phi-0.1.0-py3-none-any.whl"
REMOTE_UV = "/tmp/phi-uv"
HOST_CACERT = Path("/etc/ssl/certs/ca-certificates.crt")
REMOTE_CACERT = "/tmp/phi-cacert.pem"
UV_INSTALL = (
    "(command -v curl >/dev/null 2>&1 && curl -LsSf https://astral.sh/uv/install.sh | sh) || "
    "(command -v wget >/dev/null 2>&1 && wget -qO- https://astral.sh/uv/install.sh | sh)"
)


class PhiAgentOptions(AgentOptions):
    """User-facing kwargs for the phi adapter."""

    backend: str = Field(default="deepseek:deepseek-flash", description="phi backend spec.")
    api_key_name: str = Field(default="DEEPSEEK_API_KEY", description="Env var name for the key.")
    api_key: str = Field(default="", description="API key value injected into the task env.")
    effort: str = Field(default="high", description="Reasoning effort for the backend.")
    max_turns: Annotated[int, Field(ge=1, le=400)] = Field(default=200)
    timeout: Annotated[int, Field(ge=30, le=3600)] = Field(default=300)
    max_usd: Annotated[float, Field(ge=0.0, le=100.0)] = Field(
        default=0.0, description="USD cap (0 = unlimited)."
    )
    wheel_path: str = Field(
        default="",
        description=(
            "Explicit local phi wheel path to upload "
            "(fails fast if missing; empty uses default fallback)."
        ),
    )


class PhiAgent(BaseAgent):
    """Runs phi's recursive invoke loop inside the task container."""

    options_model = PhiAgentOptions

    @staticmethod
    @override
    def name() -> str:
        return "phi"

    @override
    def version(self) -> str:
        return "0.1"

    @override
    async def setup(self, environment: BaseEnvironment) -> None:
        """Install uv and phi inside the container (uploading host uv for curl-less images)."""
        options = self.options if isinstance(self.options, PhiAgentOptions) else PhiAgentOptions()
        explicit_wheel = bool(options.wheel_path.strip())
        wheel = Path(options.wheel_path) if explicit_wheel else WHEEL_PATH
        if explicit_wheel and not wheel.is_file():
            raise FileNotFoundError(f"explicit wheel_path not found: {wheel}")
        if wheel.is_file():
            await environment.upload_file(wheel, REMOTE_WHEEL)
            install = f"uv tool install --force {REMOTE_WHEEL}"
        else:
            install = "uv tool install --force git+https://github.com/adrianmatias/phi"
        uv_bin = shutil.which("uv")
        uv_prep = ""
        if uv_bin:
            resolved_uv = Path(uv_bin).resolve()
            if resolved_uv.is_file():
                await environment.upload_file(resolved_uv, REMOTE_UV)
                uv_prep = (
                    f'mkdir -p "$HOME/.local/bin" && chmod +x {REMOTE_UV} && '
                    f"if {REMOTE_UV} --version >/dev/null 2>&1; then "
                    f'cp {REMOTE_UV} "$HOME/.local/bin/uv"; fi; '
                )
        if HOST_CACERT.is_file():
            await environment.upload_file(HOST_CACERT, REMOTE_CACERT)
        command = (
            "set -e; "
            'export PATH="$HOME/.local/bin:$PATH"; '
            f"{uv_prep}"
            f"if ! command -v uv >/dev/null 2>&1; then {UV_INSTALL}; fi; "
            f"{install}; "
            "phi --help >/dev/null; echo SETUP_OK"
        )
        result = await environment.exec(command=command, timeout_sec=900)
        rc = getattr(result, "return_code", None)
        debug = {
            "setup_return_code": rc,
            "setup_stdout": (getattr(result, "stdout", "") or "")[-3000:],
            "setup_stderr": (getattr(result, "stderr", "") or "")[-3000:],
        }
        with contextlib.suppress(Exception):
            (self.logs_dir / "setup_debug.json").write_text(
                json.dumps(debug, indent=1)[:12000], encoding="utf-8"
            )
        if rc != 0:
            detail = (debug["setup_stderr"] or debug["setup_stdout"])[-400:]
            raise RuntimeError(f"phi setup failed (rc={rc}): {detail}")

    @override
    async def run(
        self,
        instruction: str,
        environment: BaseEnvironment,
        context: AgentContext,
    ) -> None:
        """Run one phi invoke on the instruction and record its usage."""
        options = self.options if isinstance(self.options, PhiAgentOptions) else PhiAgentOptions()
        backend = self.model_name or options.backend
        env = {options.api_key_name: options.api_key} if options.api_key else {}
        quoted = shlex.quote(instruction)
        command = (
            'export PATH="$HOME/.local/bin:$PATH"; '
            f'if [ ! -f /etc/ssl/certs/ca-certificates.crt ] && [ -f {REMOTE_CACERT} ]; '
            f'then export SSL_CERT_FILE={REMOTE_CACERT}; fi; '
            "mkdir -p /logs/agent; "
            f"phi run --json --backend {shlex.quote(backend)} "
            f"--effort {shlex.quote(options.effort)} "
            f"--max-turns {options.max_turns} --timeout {options.timeout} "
            f"--max-usd {options.max_usd} --progress-file {REMOTE_PROGRESS} {quoted}"
        )
        debug: dict[str, Any] = {
            "command": command,
            "backend": backend,
            "effort": options.effort,
        }
        raw_stdout = ""
        stop = asyncio.Event()
        poller = asyncio.create_task(self._poll_progress(environment, stop))
        try:
            result = await environment.exec(
                command=command,
                env=env,
                timeout_sec=options.timeout * options.max_turns,
            )
            raw_stdout = getattr(result, "stdout", "") or ""
            debug["return_code"] = getattr(result, "return_code", None)
            debug["stdout"] = raw_stdout[:4000]
            debug["stderr"] = (getattr(result, "stderr", "") or "")[:4000]
        except Exception as exc:
            debug["exception"] = repr(exc)[:1000]
            raise
        finally:
            stop.set()
            poller.cancel()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._sync_progress(environment), timeout=5.0)
            with contextlib.suppress(Exception):
                (self.logs_dir / "phi_debug.json").write_text(
                    json.dumps(debug, indent=1)[:20000], encoding="utf-8"
                )
            try:
                trace_body = raw_stdout or json.dumps(
                    {"error": debug.get("exception") or debug.get("stderr") or "empty stdout"}
                )
                (self.logs_dir / "phi_trace.json").write_text(trace_body, encoding="utf-8")
            except Exception:
                pass
        self._record_usage(raw_stdout, context, effort=options.effort)

    async def _sync_progress(self, environment: BaseEnvironment, seen: str = "") -> str:
        """Copy phi's in-container progress file to the trial logs when new turns appear."""
        try:
            probe = await environment.exec(command=f"cat {REMOTE_PROGRESS} 2>/dev/null")
        except Exception:
            return seen
        text = getattr(probe, "stdout", "") or ""
        if text and text != seen:
            with contextlib.suppress(Exception):
                (self.logs_dir / "phi_progress.jsonl").write_text(text, encoding="utf-8")
            return text
        return seen

    async def _poll_progress(self, environment: BaseEnvironment, stop: asyncio.Event) -> None:
        """Mirror phi's in-container progress file to the trial logs while the agent runs."""
        seen = ""
        while not stop.is_set():
            await asyncio.sleep(PROGRESS_POLL_SECONDS)
            seen = await self._sync_progress(environment, seen)

    @staticmethod
    def _record_usage(stdout: str, context: AgentContext, *, effort: str = "") -> None:
        """Copy phi's `--json` payload (usage, cost, turns, graph, validity) into AgentContext."""
        text = stdout.strip()
        start = text.find("{")
        if start < 0:
            context.metadata = {
                "valid": False,
                "invalid_reason": "no JSON payload in phi stdout",
                "effort": effort,
            }
            return
        try:
            data: dict[str, Any] = json.loads(text[start:])
        except Exception as exc:
            context.metadata = {
                "valid": False,
                "invalid_reason": f"malformed JSON payload: {exc}",
                "effort": effort,
            }
            return
        usage = data.get("usage")
        if not isinstance(usage, dict):
            context.metadata = {
                "valid": False,
                "invalid_reason": "missing usage object in phi payload",
                "effort": effort,
            }
            return
        trace = data.get("trace")
        turns = (
            sum(1 for item in trace if isinstance(item, dict) and item.get("kind") == "model_exit")
            if isinstance(trace, list)
            else 0
        )
        context.n_input_tokens = int(usage.get("input_tokens", 0) or 0)
        context.n_cache_tokens = int(usage.get("cached_tokens", 0) or 0)
        context.n_output_tokens = int(usage.get("output_tokens", 0) or 0)
        context.cost_usd = float(data.get("cost_usd", 0.0) or 0.0)
        graph = data.get("graph") if isinstance(data.get("graph"), dict) else {}
        err_text = str(data.get("error", "") or "")
        is_valid = turns > 0
        context.metadata = {
            "valid": is_valid,
            "invalid_reason": "" if is_valid else (err_text or "zero model turns completed"),
            "error": err_text,
            "effort": effort,
            "turns": turns,
            "reasoning_tokens": int(usage.get("reasoning_tokens", 0) or 0),
            "disconnected_turns": len(graph.get("disconnected_turns", [])),
            "child_edges": len(graph.get("children", [])),
        }
