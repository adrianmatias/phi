"""Declarative BackendRegistry mapping `provider:model` specs to HTTP and CLI adapters."""

import os

from phi.backends.auth import AuthStatus, CredentialStore
from phi.backends.base import Backend, BackendStatus, ModelInfo
from phi.backends.cli import CLI_SPECS, CliBackend
from phi.backends.http import GeminiApiBackend, HttpSpec, OpenAICompatibleBackend
from phi.core.errors import AuthError, BackendError, PhiError
from phi.core.models import DEFAULT_EFFORT_LEVELS, Effort, Prices

DEFAULT_CONTEXT_WINDOW = 128_000
MAX_MERGED_DISCOVERY = 30

_DS_EFFORTS: tuple[Effort, ...] = (Effort.LOW, Effort.HIGH, Effort.MAX)
_MM4_EFFORTS: tuple[Effort, ...] = (
    Effort.LOW,
    Effort.MEDIUM,
    Effort.HIGH,
    Effort.XHIGH,
    Effort.MAX,
)
_DS_OR_V41_EFFORTS: tuple[Effort, ...] = (Effort.NONE, Effort.LOW, Effort.HIGH, Effort.MAX)
_DS_OR_V4_EFFORTS: tuple[Effort, ...] = (Effort.NONE, Effort.HIGH, Effort.XHIGH)
_AGY_XHIGH_EFFORTS: tuple[Effort, ...] = (Effort.LOW, Effort.MEDIUM, Effort.HIGH, Effort.XHIGH)
_AGY_STD_EFFORTS: tuple[Effort, ...] = (Effort.LOW, Effort.MEDIUM, Effort.HIGH)
_CLAUDE_EFFORTS: tuple[Effort, ...] = (
    Effort.LOW,
    Effort.MEDIUM,
    Effort.HIGH,
    Effort.XHIGH,
    Effort.MAX,
)

MODEL_CATALOG: tuple[ModelInfo, ...] = (
    ModelInfo(
        "deepseek:deepseek-flash",
        1_048_576,
        "DeepSeek V4.1 Flash 1214 (1M ctx, thinking, vision, cache; #1 open model)",
        open_weights=True,
        supported_efforts=_DS_EFFORTS,
        default_effort=Effort.HIGH,
        prices=Prices(uncached_in=0.15, cached_in=0.015, out=0.60),
    ),
    ModelInfo(
        "openrouter:minimax/minimax-m4",
        1_000_000,
        "MiniMax M4 (1M ctx, open weights; benchmarked behind DeepSeek V4.1 Flash 1214)",
        open_weights=True,
        supported_efforts=_MM4_EFFORTS,
        default_effort=Effort.MAX,
        prices=Prices(uncached_in=0.80, cached_in=0.05, out=3.10),
    ),
    ModelInfo(
        "deepseek:deepseek-v4-pro",
        1_048_576,
        "DeepSeek V4 Pro (1M ctx, thinking, cache)",
        open_weights=True,
        supported_efforts=_DS_EFFORTS,
        default_effort=Effort.HIGH,
    ),
    ModelInfo(
        "openrouter:deepseek/deepseek-v4.1-flash-1214",
        1_048_576,
        "DeepSeek V4.1 Flash 1214 via OpenRouter (1M ctx, $0.003/M cache)",
        open_weights=True,
        supported_efforts=_DS_OR_V41_EFFORTS,
        default_effort=Effort.HIGH,
        prices=Prices(uncached_in=0.15, cached_in=0.003, out=0.60),
    ),
    ModelInfo(
        "openrouter:deepseek/deepseek-v4.1-flash",
        1_048_576,
        "DeepSeek V4.1 Flash via OpenRouter",
        open_weights=True,
        supported_efforts=_DS_OR_V41_EFFORTS,
        default_effort=Effort.HIGH,
    ),
    ModelInfo(
        "openrouter:deepseek/deepseek-v4-flash",
        1_048_576,
        "DeepSeek V4 Flash via OpenRouter",
        open_weights=True,
        supported_efforts=_DS_OR_V4_EFFORTS,
        default_effort=Effort.HIGH,
    ),
    ModelInfo(
        "openrouter:qwen/qwen3-coder",
        262_144,
        "Qwen3 Coder via OpenRouter",
        open_weights=True,
    ),
    ModelInfo(
        "openrouter:meta-llama/llama-4-maverick",
        524_288,
        "Llama 4 Maverick via OpenRouter",
        open_weights=True,
    ),
    ModelInfo(
        "local:qwen3",
        32_000,
        "Local OpenAI-compatible open model (Ollama/vLLM)",
        open_weights=True,
    ),
    ModelInfo(
        "local:llama3.3",
        128_000,
        "Local Llama 3.3 open weights",
        open_weights=True,
    ),
    ModelInfo("openrouter:openrouter/auto", 200_000, "OpenRouter auto-router"),
    ModelInfo("openrouter:anthropic/claude-sonnet-4", 200_000, "Claude Sonnet 4 via OpenRouter"),
    ModelInfo("openrouter:google/gemini-2.5-pro", 1_000_000, "Gemini 2.5 Pro via OpenRouter"),
    ModelInfo(
        "agy-cli:default",
        1_000_000,
        "Antigravity CLI plan default",
        supported_efforts=_AGY_XHIGH_EFFORTS,
        default_effort=Effort.HIGH,
    ),
    ModelInfo(
        "agy-cli:gemini-4-neon-high",
        1_000_000,
        "Gemini 4 Neon (High) via Antigravity",
        supported_efforts=_AGY_XHIGH_EFFORTS,
        default_effort=Effort.HIGH,
    ),
    ModelInfo(
        "agy-cli:gemini-4-neon-xhigh",
        1_000_000,
        "Gemini 4 Neon (XHigh) via Antigravity",
        supported_efforts=_AGY_XHIGH_EFFORTS,
        default_effort=Effort.XHIGH,
    ),
    ModelInfo(
        "agy-cli:gemini-4-carbon-high",
        1_000_000,
        "Gemini 4 Carbon (High) via Antigravity",
        supported_efforts=_AGY_STD_EFFORTS,
        default_effort=Effort.HIGH,
    ),
    ModelInfo(
        "agy-cli:gemini-4-hydrogen-high",
        1_000_000,
        "Gemini 4 Hydrogen (High) via Antigravity",
        supported_efforts=_AGY_XHIGH_EFFORTS,
        default_effort=Effort.HIGH,
    ),
    ModelInfo(
        "agy-cli:claude-opus-5-5-high",
        200_000,
        "Claude Opus 5.5 (High) via Antigravity",
        supported_efforts=_AGY_STD_EFFORTS,
        default_effort=Effort.HIGH,
    ),
    ModelInfo(
        "agy-cli:claude-sonnet-5-5-high",
        200_000,
        "Claude Sonnet 5.5 (High) via Antigravity",
        supported_efforts=_AGY_STD_EFFORTS,
        default_effort=Effort.HIGH,
    ),
    ModelInfo("gemini-cli:default", 1_048_576, "Gemini CLI plan default (auto)"),
    ModelInfo("gemini-cli:auto", 1_048_576, "Auto — routes between 2.5 Pro & 3.5 Flash"),
    ModelInfo("gemini-cli:gemini-2.5-pro", 1_048_576, "Gemini 2.5 Pro via Gemini CLI"),
    ModelInfo("gemini-cli:gemini-3.5-flash", 1_048_576, "Gemini 3.5 Flash via Gemini CLI"),
    ModelInfo(
        "gemini-cli:gemini-3.1-flash-lite", 1_048_576, "Gemini 3.1 Flash Lite via Gemini CLI"
    ),
    ModelInfo(
        "claude-cli:default",
        200_000,
        "Claude Code plan default",
        supported_efforts=_CLAUDE_EFFORTS,
        default_effort=Effort.MEDIUM,
    ),
    ModelInfo(
        "claude-cli:opus",
        200_000,
        "Claude Opus via Claude Code",
        supported_efforts=_CLAUDE_EFFORTS,
        default_effort=Effort.HIGH,
    ),
    ModelInfo(
        "claude-cli:sonnet",
        200_000,
        "Claude Sonnet via Claude Code",
        supported_efforts=_CLAUDE_EFFORTS,
        default_effort=Effort.MEDIUM,
    ),
    ModelInfo(
        "claude-cli:haiku",
        200_000,
        "Claude Haiku via Claude Code",
        supported_efforts=_CLAUDE_EFFORTS,
        default_effort=Effort.LOW,
    ),
    ModelInfo("codex-cli:default", 200_000, "Codex CLI plan default"),
    ModelInfo("codex-cli:o3", 200_000, "OpenAI o3 via Codex CLI"),
    ModelInfo("gemini-api:gemini-2.5-flash", 1_000_000, "Gemini API fast"),
    ModelInfo("gemini-api:gemini-2.5-pro", 1_000_000, "Gemini API pro"),
    ModelInfo("openai:gpt-4.1-mini", 1_000_000, "OpenAI GPT-4.1 mini"),
)

PROVIDER_WINDOWS: dict[str, int] = {
    "deepseek": 1_048_576,
    "openrouter": 200_000,
    "local": 32_000,
    "agy-cli": 1_000_000,
    "gemini-cli": 1_048_576,
    "gemini-api": 1_000_000,
    "claude-cli": 200_000,
    "codex-cli": 200_000,
    "openai": 1_000_000,
}

# Sovereign open-first default order: open-weight providers before proprietary plans/APIs.
DEFAULT_ORDER: tuple[str, ...] = (
    "deepseek",
    "openrouter",
    "agy-cli",
    "gemini-cli",
    "claude-cli",
    "codex-cli",
    "gemini-api",
    "openai",
    "local",
)

HTTP_SPECS: tuple[HttpSpec, ...] = (
    HttpSpec(
        provider="deepseek",
        base_url="https://api.deepseek.com/v1",
        default_model="deepseek-flash",
        api_key_env="DEEPSEEK_API_KEY",
        supports_reasoning_effort=True,
        models_endpoint=True,
        supports_tools=True,
        interleaved_thinking=True,
    ),
    HttpSpec(
        provider="openrouter",
        base_url="https://openrouter.ai/api/v1",
        default_model="deepseek/deepseek-v4-flash",
        api_key_env="OPENROUTER_API_KEY",
        extra_headers=(("X-Title", "phi"),),
        reasoning_object=True,
        models_endpoint=True,
        public_models=True,
        supports_tools=True,
        interleaved_thinking=True,
    ),
    HttpSpec(
        provider="local",
        base_url="http://127.0.0.1:11434/v1",
        default_model="qwen3",
        api_key_env="",
    ),
    HttpSpec(
        provider="openai",
        base_url="https://api.openai.com/v1",
        default_model="gpt-4.1-mini",
        api_key_env="OPENAI_API_KEY",
        models_endpoint=True,
        supports_tools=True,
    ),
)

_CATALOG_BY_SPEC: dict[str, ModelInfo] = {entry.spec: entry for entry in MODEL_CATALOG}


class BackendRegistry:
    """Catalog of direct HTTP and official CLI backends resolvable by `provider[:model]`."""

    def __init__(self, store: CredentialStore | None = None) -> None:
        self.store = store or CredentialStore()
        self._backends: dict[str, Backend] = {}
        self._discovered: dict[str, tuple[ModelInfo, ...]] = {}
        self._discovered_by_spec: dict[str, dict[str, ModelInfo]] = {}
        for http_spec in HTTP_SPECS:
            self.register(OpenAICompatibleBackend(http_spec, store=self.store))
        self.register(GeminiApiBackend(store=self.store))
        for cli_spec in CLI_SPECS:
            self.register(CliBackend(cli_spec))

    def register(self, backend: Backend) -> None:
        """Register or replace a backend under its provider name."""
        self._backends[backend.provider] = backend
        self._discovered.pop(backend.provider, None)
        self._discovered_by_spec.pop(backend.provider, None)

    def backend(self, provider: str) -> Backend:
        """Look up one registered backend by provider name or raise BackendError."""
        found = self._backends.get(provider.strip())
        if found is None:
            known = ", ".join(sorted(self._backends))
            raise BackendError(
                f"unknown backend `{provider}`; available: {known} (use `provider:model`)"
            )
        return found

    def resolve(self, spec: str) -> tuple[Backend, str]:
        """Split `provider[:model]` into a registered Backend and model string."""
        provider, _, model = spec.partition(":")
        found = self.backend(provider)
        requested = model.strip()
        resolved = found.default_model if requested in ("", "default") else requested
        return found, resolved

    def default_spec(self) -> str:
        """Return PHI_BACKEND when set, otherwise the first ready registered provider."""
        if configured := os.environ.get("PHI_BACKEND", "").strip():
            return configured
        available = {s.provider for s in self.statuses() if s.available}
        for name in DEFAULT_ORDER:
            if name in available:
                return name
        raise BackendError("no ready backend found: pass --backend or set PHI_BACKEND")

    def require_secret_provider(self, provider: str) -> Backend:
        """Verify that provider accepts stored API secrets rather than CLI/local auth."""
        target = self.backend(provider)
        if isinstance(target, CliBackend):
            raise AuthError(
                f"`{provider}` authenticates via its official CLI; run `phi auth login {provider}`"
            )
        if isinstance(target, OpenAICompatibleBackend) and not target.spec.api_key_env:
            raise AuthError(f"`{provider}` is a local endpoint and does not require an API key")
        return target

    def statuses(self) -> list[BackendStatus]:
        """Inspect local availability of every registered backend in open-first order."""
        return [self._backends[name].status() for name in self.providers()]

    def auth_statuses(self) -> list[AuthStatus]:
        """Inspect secret-free authentication status of every registered backend."""
        return [self._backends[name].auth_status() for name in self.providers()]

    def providers(self) -> tuple[str, ...]:
        """Return registered provider names in preference order, then any custom providers."""
        ordered = [name for name in DEFAULT_ORDER if name in self._backends]
        extras = sorted(name for name in self._backends if name not in DEFAULT_ORDER)
        return tuple(ordered + extras)

    @staticmethod
    def catalog() -> tuple[ModelInfo, ...]:
        """Return the declarative list of quick-switch model presets."""
        return MODEL_CATALOG

    @staticmethod
    def canonical_spec(backend: Backend, model: str) -> str:
        """Format the canonical `provider:model` string for a resolved Backend and model name."""
        return f"{backend.provider}:{model or 'default'}"

    @staticmethod
    def _discovery_disabled() -> bool:
        return any(
            os.environ.get(var, "").strip() in ("1", "true", "yes")
            for var in ("PHI_NO_DISCOVERY", "PHI_NO_CLI_DISCOVERY")
        )

    def _discover_provider(self, backend: Backend) -> tuple[ModelInfo, ...]:
        if backend.provider in self._discovered:
            return self._discovered[backend.provider]
        if self._discovery_disabled():
            return ()
        entries = backend.discover_models()
        self._discovered[backend.provider] = entries
        self._discovered_by_spec[backend.provider] = {entry.spec: entry for entry in entries}
        return entries

    @staticmethod
    def _merge_entry(static: ModelInfo, live: ModelInfo) -> ModelInfo:
        return ModelInfo(
            spec=static.spec,
            context_window=live.context_window or static.context_window,
            note=static.note or live.note,
            open_weights=static.open_weights or live.open_weights,
            supported_efforts=live.supported_efforts or static.supported_efforts,
            default_effort=live.default_effort or static.default_effort,
            prices=static.prices,
        )

    def model_info(self, spec: str) -> ModelInfo | None:
        """Return live-enriched ModelInfo for `provider[:model]`, or None when unknown."""
        provider = spec.partition(":")[0].strip()
        target = self._backends.get(provider)
        if target is None:
            return _CATALOG_BY_SPEC.get(spec)
        backend, model = self.resolve(spec)
        canonical = self.canonical_spec(backend, model)
        self._discover_provider(backend)
        live = self._discovered_by_spec.get(backend.provider, {}).get(canonical)
        static = _CATALOG_BY_SPEC.get(canonical)
        if live and static:
            return self._merge_entry(static, live)
        return live or static

    def efforts_for(self, spec: str) -> tuple[Effort, ...]:
        """Return reasoning effort levels supported by one model (empty when unsupported)."""
        info = self.model_info(spec)
        if info is not None:
            return info.supported_efforts
        provider = spec.partition(":")[0].strip()
        target = self._backends.get(provider)
        if isinstance(target, CliBackend):
            return target.spec.default_efforts
        return DEFAULT_EFFORT_LEVELS

    def default_effort_for(self, spec: str) -> Effort:
        """Return the model's preferred default reasoning effort, falling back to medium."""
        info = self.model_info(spec)
        if info is not None and info.default_effort is not None:
            return info.default_effort
        supported = self.efforts_for(spec)
        if not supported or Effort.MEDIUM in supported:
            return Effort.MEDIUM
        return Effort.HIGH if Effort.HIGH in supported else supported[-1]

    def validate_effort(self, spec: str, effort: Effort | None) -> Effort:
        """Resolve an optional effort for spec or raise PhiError if unsupported by that model."""
        if effort is None:
            return self.default_effort_for(spec)
        supported = self.efforts_for(spec)
        if supported and effort not in supported:
            choices = ", ".join(str(item) for item in supported)
            raise PhiError(f"invalid effort `{effort}` for {spec}; choose from: {choices}")
        return effort

    def models_for(self, provider: str) -> tuple[ModelInfo, ...]:
        """Return catalog and live-discovered models for one provider, falling back to default."""
        prefix = f"{provider}:"
        static = [entry for entry in MODEL_CATALOG if entry.spec.startswith(prefix)]
        target = self.backend(provider)
        discovered = self._discover_provider(target)
        by_spec = {entry.spec: entry for entry in discovered}
        merged = [
            self._merge_entry(entry, by_spec[entry.spec]) if entry.spec in by_spec else entry
            for entry in static
        ]
        seen = {entry.spec for entry in merged}
        fallback_win = PROVIDER_WINDOWS.get(provider, DEFAULT_CONTEXT_WINDOW)
        if len(discovered) <= MAX_MERGED_DISCOVERY:
            merged.extend(
                ModelInfo(
                    entry.spec,
                    entry.context_window or fallback_win,
                    entry.note,
                    entry.open_weights,
                    entry.supported_efforts,
                    entry.default_effort,
                )
                for entry in discovered
                if entry.spec not in seen
            )
        if merged:
            return tuple(merged)
        spec = self.canonical_spec(target, target.default_model)
        return (ModelInfo(spec, self.context_window(spec), f"{provider} default"),)

    def prices_for(self, spec: str) -> Prices:
        """Return standardized list prices for `provider[:model]`, zeros when unknown."""
        info = self.model_info(spec)
        return info.prices if info is not None else Prices()

    def context_window(self, spec: str) -> int:
        """Look up context-window size in tokens for a `provider[:model]` spec."""
        if (info := self.model_info(spec)) and info.context_window:
            return info.context_window
        provider = spec.partition(":")[0].strip()
        return PROVIDER_WINDOWS.get(provider, DEFAULT_CONTEXT_WINDOW)
