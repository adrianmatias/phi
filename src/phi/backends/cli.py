"""Sanctioned plan-backed CLI adapter driven by a declarative table of official vendor CLIs."""

import contextlib
import json
import os
import re
import select
import shutil
import subprocess
import threading
import time
import weakref
from dataclasses import dataclass

from pydantic import JsonValue, TypeAdapter, ValidationError

from phi.backends.auth import AuthSource, AuthStatus
from phi.backends.base import Backend, BackendStatus, ModelInfo
from phi.core.errors import AuthError, BackendError
from phi.core.models import EFFORT_LEVELS, Completion, Effort, Message, Role, Usage

JSON_OBJECT: TypeAdapter[dict[str, JsonValue]] = TypeAdapter(dict[str, JsonValue])
TEXT_KEYS = ("result", "response", "text", "content", "output")
SUCCESS_STATUSES: frozenset[str] = frozenset({"", "success", "ok", "completed"})
CLI_BRIDGE_NOTICE = (
    "[CLI BRIDGE]\n"
    "You are acting strictly as a stateless completion backend for phi's isolated Python REPL.\n"
    "Do NOT call any of your own built-in tools (no file read/write, no shell execution, no search).\n"
    "Respond with ONLY executable Python inside a ```python ... ``` block for phi to run."
)
# Linux MAX_ARG_STRLEN is 128 KiB per single argv element; stay safely below to avoid E2BIG.
MAX_CLI_PROMPT_BYTES = 96_000
MAX_IDLE_STREAMS = 8
STREAM_POLL_SECONDS = 0.2
AUTH_ERROR_CODE = 41
AUTH_ERROR_MARKERS = ("auth method", "not authenticated", "please login", "unauthorized")
GEMINI_MODEL_RE = re.compile(r"^([a-z0-9][a-z0-9._-]*)\s+\(([^)]+)\)$")
TABLE_MODEL_RE = re.compile(r"^([a-z0-9][a-z0-9._-]*)(?:\t+|\s{2,})(.+)$")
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
    stream_args: tuple[str, ...] = ()
    input_excludes_cached: bool = False
    login_args: tuple[str, ...] = ()
    list_models_args: tuple[str, ...] = ()
    default_efforts: tuple[Effort, ...] = ()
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
        stream_args=(
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--disable-slash-commands",
        ),
        input_excludes_cached=True,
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
        effort_flag="--effort",
        prompt_flag="-p",
        input_excludes_cached=True,
        login_args=("auth", "login"),
        default_efforts=(Effort.LOW, Effort.MEDIUM, Effort.HIGH, Effort.XHIGH, Effort.MAX),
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


class _CliStreamSession:
    """Warm persistent NDJSON stream-json subprocess preserving provider KV cache across turns."""

    def __init__(
        self,
        cmd: list[str],
        key: tuple[str, Effort],
        provider: str,
        resolved_model: str,
        *,
        input_excludes_cached: bool,
    ) -> None:
        self.key = key
        self.provider = provider
        self.resolved_model = resolved_model
        self.input_excludes_cached = input_excludes_cached
        self.synced_messages: tuple[Message, ...] = ()
        self._prev_usage = Usage()
        self._buf = bytearray()
        # DEVNULL on stderr avoids 64 KiB pipe deadlocks when the vendor CLI logs diagnostics.
        self.proc: subprocess.Popen[bytes] = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
        if self.proc.stdin is None or self.proc.stdout is None:
            self.close()
            raise BackendError(f"CLI `{provider}` failed to open stream-json pipes")
        self._out_fd = self.proc.stdout.fileno()

    def alive(self) -> bool:
        """Return True while the warm CLI subprocess is still running."""
        return self.proc.poll() is None

    def close(self) -> None:
        """Terminate and reap the warm CLI subprocess cleanly."""
        if self.proc.stdin is not None:
            with contextlib.suppress(OSError):
                self.proc.stdin.close()
        if self.proc.poll() is None:
            with contextlib.suppress(OSError):
                self.proc.terminate()
            try:
                self.proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(OSError):
                    self.proc.kill()
                    self.proc.wait(timeout=1.5)
        if self.proc.stdout is not None:
            with contextlib.suppress(OSError):
                self.proc.stdout.close()

    def _pop_line(self) -> str | None:
        pos = self._buf.find(b"\n")
        if pos == -1:
            return None
        line = bytes(self._buf[: pos + 1])
        del self._buf[: pos + 1]
        return line.decode("utf-8", errors="replace")

    def _wait_chunk(self, deadline: float, timeout: float) -> bytes:
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise BackendError(
                    f"CLI `{self.provider}` ({self.resolved_model}) failed: "
                    f"timed out after {timeout:.0f}s"
                )
            ready, _, _ = select.select([self._out_fd], [], [], min(STREAM_POLL_SECONDS, left))
            if ready:
                return os.read(self._out_fd, 4096)
            if not self.alive():
                raise BackendError(
                    f"CLI `{self.provider}` ({self.resolved_model}) stream exited unexpectedly"
                )

    def _read_line(self, deadline: float, timeout: float) -> str:
        while True:
            if (line := self._pop_line()) is not None:
                return line
            chunk = self._wait_chunk(deadline, timeout)
            if not chunk:
                raise BackendError(
                    f"CLI `{self.provider}` ({self.resolved_model}) stream closed unexpectedly"
                )
            self._buf.extend(chunk)

    def _send_user_turn(self, content: str) -> None:
        if self.proc.stdin is None:
            raise BackendError(f"CLI `{self.provider}` stream stdin unavailable")
        frame = json.dumps({"event": "user", "message": {"content": content}}) + "\n"
        try:
            self.proc.stdin.write(frame.encode("utf-8"))
            self.proc.stdin.flush()
        except OSError as exc:
            raise BackendError(f"CLI `{self.provider}` failed writing stream turn: {exc}") from exc

    def _step_usage(self, data: dict[str, JsonValue]) -> Usage | None:
        step = data.get("step_update")
        if not isinstance(step, dict):
            return None
        if step.get("state") != "DONE" or step.get("step_type") != "agent_response":
            return None
        return CliBackend._extract_usage(step, input_excludes_cached=self.input_excludes_cached)

    def _delta_usage(self, cumulative: Usage) -> Usage:
        delta = Usage(
            input_tokens=max(0, cumulative.input_tokens - self._prev_usage.input_tokens),
            output_tokens=max(0, cumulative.output_tokens - self._prev_usage.output_tokens),
            cached_tokens=max(0, cumulative.cached_tokens - self._prev_usage.cached_tokens),
        )
        self._prev_usage = cumulative
        return delta

    def _decode_result(self, data: dict[str, JsonValue], step_usages: list[Usage]) -> Completion:
        raw_res = data.get("result")
        payload = raw_res if isinstance(raw_res, dict) else data
        status = CliBackend._validate_status(payload, self.resolved_model)
        text = CliBackend._extract_text(payload, self.resolved_model, status)
        cumulative = CliBackend._extract_usage(
            payload, input_excludes_cached=self.input_excludes_cached
        )
        fallback = self._delta_usage(cumulative)
        usage = Usage.sum(step_usages) if step_usages else fallback
        return Completion(text=text, model=self.resolved_model, usage=usage)

    def exchange(self, prompt: str, timeout: float) -> Completion:
        """Send one NDJSON user turn and collect events until the turn's result frame arrives."""
        self._send_user_turn(prompt)
        deadline = time.monotonic() + timeout
        step_usages: list[Usage] = []
        while True:
            raw_line = self._read_line(deadline, timeout).strip()
            if not raw_line:
                continue
            try:
                data = JSON_OBJECT.validate_json(raw_line)
            except ValidationError:
                continue
            event = data.get("event")
            if event == "step_update" and (u := self._step_usage(data)) is not None:
                step_usages.append(u)
            elif event == "result":
                return self._decode_result(data, step_usages)


class CliBackend(Backend):
    """Executes one sanctioned vendor CLI in headless print mode under the user's plan."""

    def __init__(self, spec: CliSpec) -> None:
        self.spec = spec
        self.provider = spec.provider
        self.default_model = spec.default_model
        self._lock = threading.Lock()
        self._idle_streams: list[_CliStreamSession] = []
        self._active_procs: dict[int, subprocess.Popen[bytes]] = {}
        weakref.finalize(
            self, self._drain_streams, self._lock, self._idle_streams, self._active_procs
        )

    @staticmethod
    def _drain_streams(
        lock: threading.Lock,
        pool: list[_CliStreamSession],
        active: dict[int, subprocess.Popen[bytes]],
    ) -> None:
        with lock:
            sessions = list(pool)
            pool.clear()
            procs = list(active.values())
        for proc in procs:
            if proc.poll() is None:
                with contextlib.suppress(OSError):
                    proc.kill()
        for session in sessions:
            session.close()

    def close(self) -> None:
        """Idempotently close all warm idle and active stream-json subprocesses."""
        self._drain_streams(self._lock, self._idle_streams, self._active_procs)

    def cancel(self, thread_id: int | None = None) -> None:
        """Terminate the in-flight CLI subprocess for thread_id, or all active ones when None."""
        with self._lock:
            if thread_id is None:
                procs = list(self._active_procs.values())
            else:
                target = self._active_procs.get(thread_id)
                procs = [target] if target is not None else []
        for proc in procs:
            if proc.poll() is None:
                with contextlib.suppress(OSError):
                    proc.kill()

    def _model_and_effort_args(self, model: str, effort: Effort) -> list[str]:
        resolved = model or self.default_model
        args: list[str] = []
        if resolved and resolved != "default":
            args.extend([self.spec.model_flag, resolved])
        # A vendor slug that already encodes its level (`gemini-4-neon-xhigh`) refuses a second
        # `--effort` with the same level: agy exits 1 with "conflicts with --effort=...".
        if (
            self.spec.effort_flag
            and effort is not Effort.MEDIUM
            and not self._slug_has_effort(resolved)
        ):
            args.extend([self.spec.effort_flag, str(effort)])
        return args

    @classmethod
    def _slug_has_effort(cls, resolved: str) -> bool:
        """True when the model slug already carries an effort suffix (`...-high`, `...-xhigh`)."""
        base, _, tail = resolved.rpartition("-")
        if not base:
            return False
        return Effort.parse_optional(tail) is not None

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
        cmd = [self.spec.binary, *self.spec.base_args, *self._model_and_effort_args(model, effort)]
        cmd.extend(self._prompt_args(prompt))
        return cmd

    def build_stream_command(
        self,
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> list[str]:
        """Assemble the subprocess argv for a warm persistent stream-json CLI session."""
        return [
            self.spec.binary,
            *self.spec.stream_args,
            *self._model_and_effort_args(model, effort),
        ]

    @staticmethod
    def render_prompt(messages: tuple[Message, ...]) -> str:
        """Flatten structured messages with a CLI-bridge guard preventing inner tool loops."""
        rendered = "\n\n".join(
            f"[{m.role.upper()}]\n{m.text_for_plain_transport()}" for m in messages
        )
        return f"{CLI_BRIDGE_NOTICE}\n\n{rendered}"

    @staticmethod
    def _validate_status(data: dict[str, JsonValue], resolved_model: str) -> str:
        raw_status = data.get("status")
        status = raw_status.strip() if isinstance(raw_status, str) else ""
        if status.lower() not in SUCCESS_STATUSES:
            err = data.get("error")
            detail = err if isinstance(err, str) and err.strip() else json.dumps(data)[:300]
            raise BackendError(f"CLI `{resolved_model}` returned status `{status}`: {detail}")
        return status

    @staticmethod
    def _extract_text(data: dict[str, JsonValue], resolved_model: str, status: str) -> str:
        for key in TEXT_KEYS:
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                return val
        if any(key in data for key in TEXT_KEYS):
            raise BackendError(
                f"CLI `{resolved_model}` returned empty response (status={status or 'unknown'})"
            )
        return json.dumps(data)

    @staticmethod
    def _spec_excludes_cached(resolved_model: str) -> bool:
        provider = resolved_model.partition(":")[0]
        return any(s.provider == provider and s.input_excludes_cached for s in CLI_SPECS)

    @staticmethod
    def decode_output(
        raw: str,
        resolved_model: str,
        *,
        input_excludes_cached: bool | None = None,
    ) -> Completion:
        """Decode official JSON print output, refusing failed statuses or empty responses."""
        stripped = raw.strip()
        if not stripped:
            raise BackendError(f"CLI `{resolved_model}` returned empty output")
        try:
            data = JSON_OBJECT.validate_json(stripped)
        except ValidationError:
            return Completion(text=stripped, model=resolved_model)
        status = CliBackend._validate_status(data, resolved_model)
        text = CliBackend._extract_text(data, resolved_model, status)
        excludes = (
            CliBackend._spec_excludes_cached(resolved_model)
            if input_excludes_cached is None
            else input_excludes_cached
        )
        usage = CliBackend._extract_usage(data, input_excludes_cached=excludes)
        return Completion(text=text, model=resolved_model, usage=usage)

    @staticmethod
    def _first_int(mapping: dict[str, JsonValue], keys: tuple[str, ...]) -> int:
        for key in keys:
            val = mapping.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                return val
        return 0

    @staticmethod
    def _extract_usage(
        data: dict[str, JsonValue],
        *,
        input_excludes_cached: bool = False,
    ) -> Usage:
        raw_usage = data.get("usage")
        if not isinstance(raw_usage, dict):
            return Usage()
        raw_in = CliBackend._first_int(raw_usage, ("input_tokens", "prompt_tokens"))
        raw_out = CliBackend._first_int(raw_usage, ("output_tokens", "completion_tokens"))
        cached = CliBackend._first_int(
            raw_usage,
            (
                "cached_tokens",
                "cache_read_tokens",
                "cache_read_input_tokens",
                "prompt_cache_hit_tokens",
            ),
        )
        total_in = raw_in + cached if input_excludes_cached else max(raw_in, cached)
        return Usage(input_tokens=total_in, output_tokens=raw_out, cached_tokens=cached)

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

    @staticmethod
    def _split_effort_suffix(slug: str) -> tuple[str, Effort | None]:
        base, sep, tail = slug.rpartition("-")
        level = Effort.parse_optional(tail) if sep else None
        return (base, level) if level is not None and base else (slug, None)

    @classmethod
    def _family_efforts(
        cls, raw_models: tuple[tuple[str, str], ...]
    ) -> dict[str, tuple[Effort, ...]]:
        buckets: dict[str, set[Effort]] = {}
        for slug, _note in raw_models:
            base, level = cls._split_effort_suffix(slug)
            if level is not None:
                buckets.setdefault(base, set()).add(level)
        return {
            base: tuple(e for e in EFFORT_LEVELS if e in levels)
            for base, levels in buckets.items()
            if len(levels) >= 2
        }

    def _build_discovered_infos(
        self, raw_models: tuple[tuple[str, str], ...]
    ) -> tuple[ModelInfo, ...]:
        families = self._family_efforts(raw_models) if self.spec.effort_flag else {}
        infos: list[ModelInfo] = []
        for slug, note in raw_models:
            base, level = self._split_effort_suffix(slug) if self.spec.effort_flag else (slug, None)
            supported = families.get(base, self.spec.default_efforts)
            infos.append(
                ModelInfo(
                    spec=f"{self.provider}:{slug}",
                    context_window=0,
                    note=note,
                    supported_efforts=supported,
                    default_effort=level if base in families else None,
                )
            )
        return tuple(infos)

    def discover_models(self, timeout: float = MODEL_DISCOVERY_TIMEOUT) -> tuple[ModelInfo, ...]:
        """Query the installed vendor CLI's official model-list command, returning () on failure."""
        if not self.spec.list_models_args or not shutil.which(self.spec.binary):
            return ()
        cmd = [self.spec.binary, *self.spec.list_models_args]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        except OSError, subprocess.TimeoutExpired:
            return ()
        if proc.returncode != 0:
            return ()
        return self._build_discovered_infos(self.parse_models_output(proc.stdout))

    def _checkout_stream(
        self,
        key: tuple[str, Effort],
        prior: tuple[Message, ...],
    ) -> _CliStreamSession | None:
        with self._lock:
            for idx, session in enumerate(self._idle_streams):
                if session.alive() and session.key == key and session.synced_messages == prior:
                    return self._idle_streams.pop(idx)
        return None

    def _return_stream(self, session: _CliStreamSession) -> None:
        evicted: list[_CliStreamSession] = []
        with self._lock:
            self._idle_streams = [s for s in self._idle_streams if s.alive()]
            self._idle_streams.append(session)
            while len(self._idle_streams) > MAX_IDLE_STREAMS:
                evicted.append(self._idle_streams.pop(0))
        for stale in evicted:
            stale.close()

    def _complete_stream(
        self,
        messages: tuple[Message, ...],
        resolved: str,
        effort: Effort,
    ) -> Completion:
        key = (resolved, effort)
        prior = messages[:-1]
        session = self._checkout_stream(key, prior) if prior else None
        if session is not None:
            turn_prompt = messages[-1].content
        else:
            cmd = self.build_stream_command(resolved, effort=effort)
            session = _CliStreamSession(
                cmd,
                key,
                self.provider,
                f"{self.provider}:{resolved}",
                input_excludes_cached=self.spec.input_excludes_cached,
            )
            turn_prompt = self.render_prompt(messages)
        tid = threading.get_ident()
        with self._lock:
            self._active_procs[tid] = session.proc
        try:
            completion = session.exchange(turn_prompt, self.spec.timeout)
        except BaseException:
            session.close()
            raise
        finally:
            with self._lock:
                self._active_procs.pop(tid, None)
        session.synced_messages = (*messages, Message(role=Role.ASSISTANT, content=completion.text))
        self._return_stream(session)
        return completion

    def _complete_oneshot(
        self,
        messages: tuple[Message, ...],
        resolved: str,
        effort: Effort,
    ) -> Completion:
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
        except subprocess.TimeoutExpired as exc:
            raise BackendError(
                f"CLI `{self.provider}` ({resolved}) failed: timed out after {self.spec.timeout:.0f}s"
            ) from exc
        except OSError as exc:
            raise BackendError(f"CLI `{self.provider}` failed: {exc}") from exc
        if proc.returncode != 0:
            raise BackendError(self._format_cli_error(proc.returncode, proc.stderr, proc.stdout))
        return self.decode_output(
            proc.stdout,
            f"{self.provider}:{resolved}",
            input_excludes_cached=self.spec.input_excludes_cached,
        )

    def complete(
        self,
        messages: tuple[Message, ...],
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> Completion:
        """Run the installed CLI headless (warm stream-json when supported) and decode its reply."""
        if not shutil.which(self.spec.binary):
            raise BackendError(f"CLI `{self.spec.binary}` not found on PATH for `{self.provider}`")
        resolved = model or self.default_model or "default"
        use_stream = bool(self.spec.stream_args) and (
            os.environ.get("PHI_CLI_ONESHOT", "").strip() not in ("1", "true", "yes")
        )
        if use_stream:
            return self._complete_stream(messages, resolved, effort)
        return self._complete_oneshot(messages, resolved, effort)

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
