"""Sanctioned plan-backed CLI adapter driven by a declarative table of official vendor CLIs."""

import json
import re
import shutil
import subprocess
from dataclasses import dataclass

from pydantic import JsonValue, TypeAdapter, ValidationError

from phi.backends.auth import AuthSource, AuthStatus
from phi.backends.base import Backend, BackendStatus
from phi.core.errors import AuthError, BackendError
from phi.core.models import Completion, Effort, Message, Usage

JSON_OBJECT: TypeAdapter[dict[str, JsonValue]] = TypeAdapter(dict[str, JsonValue])
TEXT_KEYS = ("result", "response", "text", "content", "output")
# Linux MAX_ARG_STRLEN is 128 KiB per single argv element; stay safely below to avoid E2BIG.
MAX_CLI_PROMPT_BYTES = 96_000
AUTH_ERROR_CODE = 41
AUTH_ERROR_MARKERS = ("auth method", "not authenticated", "please login", "unauthorized")
GEMINI_MODEL_RE = re.compile(r"^([a-z0-9][a-z0-9._-]*)\s+\(([^)]+)\)$")
TABLE_MODEL_RE = re.compile(r"^([a-z0-9][a-z0-9._-]*)\s{2,}(.+)$")
MODEL_DISCOVERY_TIMEOUT = 4.0


@dataclass(frozen=True, slots=True)
class CliSpec:
    """Declarative invocation contract for one official headless provider CLI."""

    provider: str
    binary: str
    base_args: tuple[str, ...]
    model_flag: str = "--model"
    effort_flag: str = ""
    prompt_flag: str = "-p"
    attach_prompt: bool = False
    login_args: tuple[str, ...] = ()
    list_models_args: tuple[str, ...] = ()
    default_model: str = ""
    timeout: float = 600.0


CLI_SPECS: tuple[CliSpec, ...] = (
    CliSpec(
        provider="agy-cli",
        binary="agy",
        base_args=("--output-format", "json", "--disable-slash-commands"),
        model_flag="--model",
        effort_flag="--effort",
        prompt_flag="--print",
        attach_prompt=True,
        login_args=("login",),
        list_models_args=("models",),
    ),
    CliSpec(
        provider="gemini-cli",
        binary="gemini",
        base_args=("--output-format", "json"),
        model_flag="-m",
        prompt_flag="-p",
        list_models_args=("--list-models",),
    ),
    CliSpec(
        provider="claude-cli",
        binary="claude",
        base_args=("--output-format", "json"),
        model_flag="--model",
        prompt_flag="-p",
        login_args=("auth", "login"),
    ),
    CliSpec(
        provider="codex-cli",
        binary="codex",
        base_args=("exec",),
        model_flag="--model",
        prompt_flag="",
        login_args=("login",),
    ),
)


class CliBackend(Backend):
    """Executes one sanctioned vendor CLI in headless print mode under the user's plan."""

    def __init__(self, spec: CliSpec) -> None:
        self.spec = spec
        self.provider = spec.provider
        self.default_model = spec.default_model

    def _prompt_args(self, prompt: str) -> list[str]:
        if not self.spec.prompt_flag:
            return [prompt]
        if self.spec.attach_prompt:
            return [f"{self.spec.prompt_flag}={prompt}"]
        return [self.spec.prompt_flag, prompt]

    def build_command(
        self,
        prompt: str,
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> list[str]:
        """Assemble the exact subprocess argv for one headless CLI turn."""
        resolved = model or self.default_model
        cmd = [self.spec.binary, *self.spec.base_args]
        if resolved and resolved != "default":
            cmd.extend([self.spec.model_flag, resolved])
        if self.spec.effort_flag and effort is not Effort.MEDIUM:
            cmd.extend([self.spec.effort_flag, str(effort)])
        cmd.extend(self._prompt_args(prompt))
        return cmd

    @staticmethod
    def render_prompt(messages: tuple[Message, ...]) -> str:
        """Flatten structured messages into a single headless CLI prompt."""
        return "\n\n".join(f"[{m.role.upper()}]\n{m.content}" for m in messages)

    @staticmethod
    def decode_output(raw: str, resolved_model: str) -> Completion:
        """Decode official JSON print output when present, otherwise return plain text."""
        stripped = raw.strip()
        try:
            data = JSON_OBJECT.validate_json(stripped)
        except ValidationError:
            return Completion(text=stripped, model=resolved_model)
        text = next(
            (str(data[key]) for key in TEXT_KEYS if key in data and isinstance(data[key], str)),
            json.dumps(data),
        )
        return Completion(text=text, model=resolved_model, usage=CliBackend._extract_usage(data))

    @staticmethod
    def _first_int(mapping: dict[str, JsonValue], keys: tuple[str, ...]) -> int:
        for key in keys:
            val = mapping.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                return val
        return 0

    @staticmethod
    def _extract_usage(data: dict[str, JsonValue]) -> Usage:
        raw_usage = data.get("usage")
        if not isinstance(raw_usage, dict):
            return Usage()
        return Usage(
            input_tokens=CliBackend._first_int(raw_usage, ("input_tokens", "prompt_tokens")),
            output_tokens=CliBackend._first_int(raw_usage, ("output_tokens", "completion_tokens")),
            cached_tokens=CliBackend._first_int(
                raw_usage,
                ("cached_tokens", "cache_read_input_tokens", "prompt_cache_hit_tokens"),
            ),
        )

    @staticmethod
    def _bound_prompt(prompt: str) -> str:
        encoded = prompt.encode("utf-8")
        if len(encoded) <= MAX_CLI_PROMPT_BYTES:
            return prompt
        head_budget = MAX_CLI_PROMPT_BYTES // 3
        tail_budget = MAX_CLI_PROMPT_BYTES - head_budget - 128
        head = encoded[:head_budget].decode("utf-8", errors="ignore")
        tail = encoded[-tail_budget:].decode("utf-8", errors="ignore")
        return f"{head}\n\n[... middle truncated to fit CLI argv limit ...]\n\n{tail}"

    @staticmethod
    def _extract_error_message(raw: str) -> str:
        try:
            data = JSON_OBJECT.validate_json(raw)
        except ValidationError:
            return raw[:400]
        err = data.get("error")
        msg = err.get("message") if isinstance(err, dict) else None
        return msg.strip() if isinstance(msg, str) and msg.strip() else raw[:400]

    def _format_cli_error(self, returncode: int, stderr: str, stdout: str) -> str:
        detail = self._extract_error_message((stderr or stdout).strip())
        lower = detail.lower()
        is_auth = returncode == AUTH_ERROR_CODE or any(m in lower for m in AUTH_ERROR_MARKERS)
        hint = (
            f" — authenticate with `phi auth login {self.provider}` "
            f"(or `{' '.join(self.login_command())}`)"
            if is_auth
            else ""
        )
        return f"CLI `{self.provider}` exited {returncode}: {detail}{hint}"

    @staticmethod
    def parse_models_output(raw: str) -> tuple[tuple[str, str], ...]:
        """Parse official CLI model listings (`agy models`, `gemini --list-models`) into (slug, note)."""
        found: list[tuple[str, str]] = []
        seen: set[str] = set()
        for raw_line in raw.splitlines():
            clean = raw_line.rsplit("\r", 1)[-1]
            if not clean or clean[0].isspace():
                continue
            match = GEMINI_MODEL_RE.match(clean) or TABLE_MODEL_RE.match(clean)
            if not match:
                continue
            slug, note = match.group(1), match.group(2).strip()
            if slug not in seen:
                seen.add(slug)
                found.append((slug, note))
        return tuple(found)

    def discover_models(self, timeout: float = MODEL_DISCOVERY_TIMEOUT) -> tuple[tuple[str, str], ...]:
        """Query the installed vendor CLI's official model-list command, returning () on failure."""
        if not self.spec.list_models_args or not shutil.which(self.spec.binary):
            return ()
        cmd = [self.spec.binary, *self.spec.list_models_args]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return ()
        if proc.returncode != 0:
            return ()
        return self.parse_models_output(proc.stdout)

    def complete(
        self,
        messages: tuple[Message, ...],
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> Completion:
        """Run the installed CLI headless and decode its response."""
        binary_path = shutil.which(self.spec.binary)
        if not binary_path:
            raise BackendError(f"CLI `{self.spec.binary}` not found on PATH for `{self.provider}`")
        resolved = model or self.default_model or "default"
        prompt = self._bound_prompt(self.render_prompt(messages))
        cmd = self.build_command(prompt, resolved, effort=effort)
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self.spec.timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise BackendError(f"CLI `{self.provider}` failed: {exc}") from exc
        if proc.returncode != 0:
            raise BackendError(self._format_cli_error(proc.returncode, proc.stderr, proc.stdout))
        return self.decode_output(proc.stdout, f"{self.provider}:{resolved}")

    def login_command(self) -> list[str]:
        """Assemble the official interactive vendor CLI login command."""
        return [self.spec.binary, *self.spec.login_args]

    def login(self) -> int:
        """Launch the vendor CLI's sanctioned interactive login flow and return its exit code."""
        if not shutil.which(self.spec.binary):
            raise AuthError(f"CLI `{self.spec.binary}` not found on PATH for `{self.provider}`")
        return subprocess.run(self.login_command(), check=False).returncode

    def auth_status(self) -> AuthStatus:
        """Report whether the vendor CLI binary is installed for sanctioned plan auth."""
        found = shutil.which(self.spec.binary)
        cmd = " ".join(self.login_command())
        return AuthStatus(
            provider=self.provider,
            source=AuthSource.CLI if found else AuthSource.NONE,
            available=found is not None,
            detail=f"{found} (login: `{cmd}`)" if found else f"`{self.spec.binary}` not on PATH",
        )

    def status(self) -> BackendStatus:
        """Report whether the vendor CLI binary is installed on PATH."""
        found = shutil.which(self.spec.binary)
        return BackendStatus(
            provider=self.provider,
            kind="cli",
            available=found is not None,
            detail=found or f"`{self.spec.binary}` not on PATH",
        )
