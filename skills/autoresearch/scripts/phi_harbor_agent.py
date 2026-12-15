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
import json
import shlex
from pathlib import Path
from typing import Annotated, Any, override

from pydantic import Field

from harbor.agents.base import AgentOptions, BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

# The repo is cloned locally; a wheel is built and uploaded into the container because
# `git+https://github.com/...` needs credentials the task container does not have.
WHEEL_PATH = Path("/tmp/phi_wheel/phi-0.1.0-py3-none-any.whl")
REMOTE_PROGRESS = "/logs/agent/phi_progress.jsonl"
PROGRESS_POLL_SECONDS = 60.0
REMOTE_WHEEL = "/tmp/phi-0.1.0-py3-none-any.whl"
UV_INSTALL = "curl -LsSf https://astral.sh/uv/install.sh | sh"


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
        """Install uv and phi inside the container."""
        if WHEEL_PATH.is_file():
            await environment.upload_file(WHEEL_PATH, REMOTE_WHEEL)
            install = f"uv tool install --force {REMOTE_WHEEL}"
        else:
            install = "uv tool install --force git+https://github.com/adrianmatias/phi"
        command = (
            "set -e; "
            f"if ! command -v uv >/dev/null 2>&1; then {UV_INSTALL}; fi; "
            'export PATH="$HOME/.local/bin:$PATH"; '
            f"{install}; "
            "phi --help >/dev/null; echo SETUP_OK"
        )
        result = await environment.exec(command=command, timeout_sec=900)
        debug = {
            "setup_return_code": getattr(result, "return_code", None),
            "setup_stdout": (getattr(result, "stdout", "") or "")[-3000:],
            "setup_stderr": (getattr(result, "stderr", "") or "")[-3000:],
        }
        try:
            (self.logs_dir / "setup_debug.json").write_text(
                json.dumps(debug, indent=1)[:12000], encoding="utf-8"
            )
        except Exception:
            pass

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
            f"phi run --json --backend {shlex.quote(backend)} "
            f"--effort {shlex.quote(options.effort)} "
            f"--max-turns {options.max_turns} --timeout {options.timeout} "
            f"--max-usd {options.max_usd} --progress-file {REMOTE_PROGRESS} {quoted}"
        )
        debug: dict[str, Any] = {"command": command, "backend": backend}
        stop = asyncio.Event()
        poller = asyncio.create_task(self._poll_progress(environment, stop))
        try:
            result = await environment.exec(
                command=command,
                env=env,
                timeout_sec=options.timeout * options.max_turns,
            )
            debug["return_code"] = getattr(result, "return_code", None)
            debug["stdout"] = (getattr(result, "stdout", "") or "")[:4000]
            debug["stderr"] = (getattr(result, "stderr", "") or "")[:4000]
        except Exception as exc:
            debug["exception"] = repr(exc)[:1000]
            raise
        finally:
            stop.set()
            poller.cancel()
            try:
                (self.logs_dir / "phi_debug.json").write_text(
                    json.dumps(debug, indent=1)[:20000], encoding="utf-8"
                )
            except Exception:
                pass
        self._record_usage(getattr(result, "stdout", "") or "", context)

    async def _poll_progress(self, environment: BaseEnvironment, stop: asyncio.Event) -> None:
        """Mirror phi's in-container progress file to the trial logs while the agent runs."""
        seen = ""
        while not stop.is_set():
            await asyncio.sleep(PROGRESS_POLL_SECONDS)
            try:
                probe = await environment.exec(command=f"cat {REMOTE_PROGRESS} 2>/dev/null")
            except Exception:
                continue
            text = getattr(probe, "stdout", "") or ""
            if text and text != seen:
                seen = text
                try:
                    (self.logs_dir / "phi_progress.jsonl").write_text(text, encoding="utf-8")
                except Exception:
                    pass

    @staticmethod
    def _record_usage(stdout: str, context: AgentContext) -> None:
        """Copy phi's `--json` payload (usage, cost, error) into Harbor's AgentContext."""
        text = stdout.strip()
        start = text.find("{")
        if start < 0:
            return
        try:
            data: dict[str, Any] = json.loads(text[start:])
        except Exception:
            return
        usage = data.get("usage")
        if not isinstance(usage, dict):
            return
        context.n_input_tokens = int(usage.get("input_tokens", 0) or 0)
        context.n_cache_tokens = int(usage.get("cached_tokens", 0) or 0)
        context.n_output_tokens = int(usage.get("output_tokens", 0) or 0)
        context.cost_usd = float(data.get("cost_usd", 0.0) or 0.0)
        context.metadata = {"error": data.get("error", "")}
