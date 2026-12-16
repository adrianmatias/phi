"""Direct stdlib HTTP backends for OpenAI-compatible APIs (DeepSeek, OpenRouter, OpenAI, local) and Gemini."""

import http.client
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError

from phi.backends.auth import AuthStatus, CredentialStore
from phi.backends.base import Backend, BackendStatus, ModelInfo
from phi.core.errors import BackendError
from phi.core.models import Completion, Effort, Message, Role, ToolCall, Usage

RETRYABLE_HTTP_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})
HTTP_RETRY_DELAYS: tuple[float, ...] = (0.15, 0.45)
PYTHON_TOOL_NAME = "python"
PYTHON_TOOL_SPEC: dict[str, JsonValue] = {
    "type": "function",
    "function": {
        "name": PYTHON_TOOL_NAME,
        "description": (
            "Execute Python code inside the persistent isolated REPL. "
            "Namespace variables persist across calls; you may issue parallel `python` calls "
            "for independent reads. Reply directly when finished (or call done(value) for typed returns)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Executable Python source to run in the persistent REPL.",
                }
            },
            "required": ["code"],
        },
    },
}


class _OpenAIFunctionCall(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(default="", description="Tool function name emitted by the model.")
    arguments: str = Field(
        default="", description="Raw JSON arguments string emitted by the model."
    )


class _OpenAIToolCall(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default="", description="Provider-assigned tool call identifier.")
    function: _OpenAIFunctionCall = Field(
        default_factory=_OpenAIFunctionCall,
        description="Function name and serialized JSON arguments.",
    )


class _OpenAIMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    content: str | None = Field(default="", description="Assistant message text.")
    reasoning_content: str | None = Field(
        default="",
        description="DeepSeek thinking trace returned on assistant turns.",
    )
    reasoning: str | None = Field(
        default="",
        description="OpenRouter thinking trace fallback field.",
    )
    tool_calls: list[_OpenAIToolCall] = Field(
        default_factory=list,
        description="Native function tool calls requested by the model.",
    )


class _OpenAIChoice(BaseModel):
    model_config = ConfigDict(extra="ignore")
    message: _OpenAIMessage = Field(description="Returned assistant message wrapper.")


class _OpenAIPromptDetails(BaseModel):
    model_config = ConfigDict(extra="ignore")
    cached_tokens: int = Field(default=0, description="Cached prompt tokens reported by OpenAI.")


class _OpenAICompletionDetails(BaseModel):
    model_config = ConfigDict(extra="ignore")
    reasoning_tokens: int = Field(
        default=0,
        description="Reasoning tokens counted inside completion_tokens.",
    )


class _OpenAIUsage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    prompt_tokens: int = Field(default=0, description="Prompt token count.")
    completion_tokens: int = Field(default=0, description="Completion token count.")
    prompt_cache_hit_tokens: int = Field(
        default=0,
        description="Cached prompt tokens reported by DeepSeek.",
    )
    prompt_tokens_details: _OpenAIPromptDetails = Field(
        default_factory=_OpenAIPromptDetails,
        description="Nested OpenAI prompt token breakdown.",
    )
    completion_tokens_details: _OpenAICompletionDetails = Field(
        default_factory=_OpenAICompletionDetails,
        description="Nested completion token breakdown including reasoning_tokens.",
    )


class _ModelEffortSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")
    supported_levels: list[str] = Field(
        default_factory=list,
        description="Effort levels reported by DeepSeek /models.",
    )
    default_level: str = Field(
        default="",
        description="Default effort level reported by DeepSeek /models.",
    )
    supported_efforts: list[str] = Field(
        default_factory=list,
        description="Effort levels reported by OpenRouter /models.",
    )
    default_effort: str = Field(
        default="",
        description="Default effort level reported by OpenRouter /models.",
    )


class _ModelCatalogEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default="", description="Provider model identifier.")
    name: str = Field(default="", description="Human-readable model name.")
    context_window: int = Field(default=0, description="Context window reported by DeepSeek.")
    context_length: int = Field(default=0, description="Context length reported by OpenRouter.")
    is_open_weight: bool = Field(default=False, description="Open-weight flag when reported.")
    effort: _ModelEffortSpec | None = Field(default=None, description="DeepSeek effort metadata.")
    reasoning: _ModelEffortSpec | None = Field(
        default=None,
        description="OpenRouter reasoning effort metadata.",
    )
    client_metadata: dict[str, JsonValue] = Field(
        default_factory=dict,
        description="Optional vendor metadata such as release snapshot badges.",
    )


class _ModelsResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    data: list[_ModelCatalogEntry] = Field(
        default_factory=list,
        description="Models listed by an OpenAI-compatible /models endpoint.",
    )


class _OpenAIResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    model: str = Field(default="", description="Resolved model name reported by the server.")
    choices: list[_OpenAIChoice] = Field(description="Candidate completions returned by the API.")
    usage: _OpenAIUsage = Field(default_factory=_OpenAIUsage, description="Reported token usage.")


class _GeminiPart(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str = Field(default="", description="Text segment of a Gemini candidate part.")


class _GeminiContent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    parts: list[_GeminiPart] = Field(default_factory=list, description="Ordered content parts.")


class _GeminiCandidate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    content: _GeminiContent = Field(
        default_factory=_GeminiContent, description="Candidate content."
    )


class _GeminiUsage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    promptTokenCount: int = Field(default=0, description="Prompt tokens counted by Gemini.")
    candidatesTokenCount: int = Field(default=0, description="Output tokens counted by Gemini.")
    cachedContentTokenCount: int = Field(
        default=0,
        description="Prompt tokens served from Gemini context cache.",
    )


class _GeminiResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    candidates: list[_GeminiCandidate] = Field(
        default_factory=list,
        description="Response candidates returned by Gemini generateContent.",
    )
    usageMetadata: _GeminiUsage = Field(
        default_factory=_GeminiUsage,
        description="Usage metadata reported by Gemini.",
    )


def _post_json(
    url: str,
    headers: dict[str, str],
    payload: dict[str, JsonValue],
    timeout: float,
) -> str:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    delays = (*HTTP_RETRY_DELAYS, 0.0)
    for attempt, delay in enumerate(delays):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code in RETRYABLE_HTTP_CODES and attempt < len(HTTP_RETRY_DELAYS):
                time.sleep(delay)
                continue
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise BackendError(f"HTTP {exc.code} from {url}: {detail}") from exc
        except (
            urllib.error.URLError,
            TimeoutError,
            http.client.HTTPException,
            ConnectionError,
        ) as exc:
            if attempt < len(HTTP_RETRY_DELAYS):
                time.sleep(delay)
                continue
            raise BackendError(f"network error calling {url}: {exc}") from exc
    raise BackendError(f"request to {url} failed after retries")


@dataclass(frozen=True, slots=True)
class HttpSpec:
    """Declarative endpoint definition for an OpenAI-compatible HTTP provider."""

    provider: str
    base_url: str
    default_model: str
    api_key_env: str = ""
    timeout: float = 300.0
    extra_headers: tuple[tuple[str, str], ...] = ()
    reasoning_object: bool = False
    supports_reasoning_effort: bool = False
    models_endpoint: bool = False
    public_models: bool = False
    supports_tools: bool = False
    interleaved_thinking: bool = False


class OpenAICompatibleBackend(Backend):
    """Direct HTTP client for DeepSeek, OpenRouter, OpenAI, and local OpenAI-compatible servers."""

    def __init__(self, spec: HttpSpec, store: CredentialStore | None = None) -> None:
        self.spec = spec
        self.provider = spec.provider
        self.default_model = spec.default_model
        self.supports_python_tool = spec.supports_tools
        self.store = store or CredentialStore()

    def _headers(self) -> dict[str, str]:
        headers = dict(self.spec.extra_headers)
        if not self.spec.api_key_env:
            return headers
        token, _ = self.store.resolve(self.provider, self.spec.api_key_env)
        if not token:
            raise BackendError(
                f"missing {self.spec.api_key_env} for provider `{self.provider}` "
                f"(export it or run `phi auth set {self.provider}`)"
            )
        headers["Authorization"] = f"Bearer {token}"
        return headers

    def _apply_effort(
        self,
        payload: dict[str, JsonValue],
        resolved: str,
        effort: Effort,
    ) -> None:
        if self.spec.reasoning_object:
            payload["reasoning"] = {"effort": str(effort)}
            return
        if effort is Effort.MEDIUM:
            return
        if self.spec.supports_reasoning_effort or "reasoner" in resolved:
            payload["reasoning_effort"] = str(effort)

    @staticmethod
    def _format_model_note(item: _ModelCatalogEntry) -> str:
        base = item.name or item.id
        for meta in item.client_metadata.values():
            badge = meta.get("badge") if isinstance(meta, dict) else None
            text = badge.get("text") if isinstance(badge, dict) else None
            if isinstance(text, str) and text.strip() and text.strip() not in base:
                return f"{base} ({text.strip()})"
        return base

    @staticmethod
    def parse_models_payload(
        raw: str,
        provider: str,
        default_window: int = 0,
    ) -> tuple[ModelInfo, ...]:
        """Decode an OpenAI/OpenRouter/DeepSeek /models JSON payload into ModelInfo records."""
        try:
            decoded = _ModelsResponse.model_validate_json(raw)
        except ValidationError:
            return ()
        found: list[ModelInfo] = []
        for item in decoded.data:
            if not item.id:
                continue
            block = item.reasoning or item.effort
            raw_levels = (block.supported_efforts or block.supported_levels) if block else ()
            raw_default = (block.default_effort or block.default_level) if block else ""
            found.append(
                ModelInfo(
                    spec=f"{provider}:{item.id}",
                    context_window=item.context_window or item.context_length or default_window,
                    note=OpenAICompatibleBackend._format_model_note(item),
                    open_weights=item.is_open_weight,
                    supported_efforts=Effort.parse_many(raw_levels),
                    default_effort=Effort.parse_optional(raw_default),
                )
            )
        return tuple(found)

    def _discovery_headers(self) -> dict[str, str]:
        headers = dict(self.spec.extra_headers)
        if not self.spec.api_key_env:
            return headers
        token, _ = self.store.resolve(self.provider, self.spec.api_key_env)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def discover_models(self, timeout: float = 4.0) -> tuple[ModelInfo, ...]:
        """Fetch live models and per-model effort levels from GET /models; () on failure."""
        if not self.spec.models_endpoint:
            return ()
        headers = self._discovery_headers()
        if self.spec.api_key_env and not self.spec.public_models and "Authorization" not in headers:
            return ()
        url = f"{self.spec.base_url.rstrip('/')}/models"
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.URLError, TimeoutError, OSError:
            return ()
        return self.parse_models_payload(raw, self.provider)

    @staticmethod
    def _serialize_assistant(msg: Message, include_reasoning: bool) -> dict[str, JsonValue]:
        item: dict[str, JsonValue] = {"role": "assistant", "content": msg.content}
        if msg.tool_calls:
            item["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": tc.arguments},
                }
                for tc in msg.tool_calls
            ]
        if include_reasoning:
            item["reasoning_content"] = msg.reasoning_content
        return item

    def _serialize_message(
        self,
        msg: Message,
        *,
        include_reasoning: bool,
    ) -> dict[str, JsonValue]:
        if not self.supports_python_tool:
            role = "user" if msg.role is Role.TOOL else str(msg.role)
            return {"role": role, "content": msg.text_for_plain_transport()}
        if msg.role is Role.TOOL:
            return {"role": "tool", "tool_call_id": msg.tool_call_id, "content": msg.content}
        if msg.role is Role.ASSISTANT:
            return self._serialize_assistant(msg, include_reasoning)
        return {"role": str(msg.role), "content": msg.content}

    def _serialize_messages(self, messages: tuple[Message, ...]) -> list[JsonValue]:
        last_user = max(
            (idx for idx, msg in enumerate(messages) if msg.role is Role.USER),
            default=-1,
        )
        return [
            self._serialize_message(
                msg,
                include_reasoning=self.spec.interleaved_thinking and idx > last_user,
            )
            for idx, msg in enumerate(messages)
        ]

    def complete(
        self,
        messages: tuple[Message, ...],
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> Completion:
        """POST /chat/completions and decode one Completion."""
        resolved = model or self.default_model
        payload: dict[str, JsonValue] = {
            "model": resolved,
            "messages": self._serialize_messages(messages),
        }
        if self.supports_python_tool:
            payload["tools"] = [PYTHON_TOOL_SPEC]
            payload["parallel_tool_calls"] = True
        self._apply_effort(payload, resolved, effort)
        url = f"{self.spec.base_url.rstrip('/')}/chat/completions"
        raw = _post_json(url, self._headers(), payload, self.spec.timeout)
        try:
            decoded = _OpenAIResponse.model_validate_json(raw)
        except ValidationError as exc:
            raise BackendError(f"malformed response from {self.provider}: {exc}") from exc
        if not decoded.choices:
            raise BackendError(f"empty choices returned by {self.provider}")
        cached = (
            decoded.usage.prompt_cache_hit_tokens
            or decoded.usage.prompt_tokens_details.cached_tokens
        )
        usage = Usage(
            input_tokens=decoded.usage.prompt_tokens,
            output_tokens=decoded.usage.completion_tokens,
            cached_tokens=cached,
            reasoning_tokens=decoded.usage.completion_tokens_details.reasoning_tokens,
        )
        msg = decoded.choices[0].message
        tool_calls = tuple(
            ToolCall(
                id=tc.id or f"call_{idx}", name=tc.function.name, arguments=tc.function.arguments
            )
            for idx, tc in enumerate(msg.tool_calls, start=1)
        )
        return Completion(
            text=msg.content or "",
            model=decoded.model or resolved,
            usage=usage,
            reasoning_content=msg.reasoning_content or msg.reasoning or "",
            tool_calls=tool_calls,
        )

    def auth_status(self) -> AuthStatus:
        """Report secret-free authentication status from env and local credential store."""
        return self.store.http_auth_status(self.provider, self.spec.api_key_env, self.spec.base_url)

    def status(self) -> BackendStatus:
        """Report whether the required API key (env or store) or local URL is configured."""
        auth = self.auth_status()
        detail = f"{auth.detail} ({self.spec.base_url})" if self.spec.api_key_env else auth.detail
        return BackendStatus(
            provider=self.provider,
            kind="http",
            available=auth.available,
            detail=detail,
        )


class GeminiApiBackend(Backend):
    """Direct HTTP client for Google's official Gemini generateContent API."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        default_model: str = "gemini-2.5-flash",
        api_key_env: str = "GEMINI_API_KEY",
        timeout: float = 300.0,
        store: CredentialStore | None = None,
    ) -> None:
        self.provider = "gemini-api"
        self.default_model = default_model
        self.api_key_env = api_key_env
        self.timeout = timeout
        self.store = store or CredentialStore()

    @staticmethod
    def _build_payload(messages: tuple[Message, ...]) -> dict[str, JsonValue]:
        system_parts = [m.content for m in messages if m.role is Role.SYSTEM]
        contents: list[JsonValue] = [
            {
                "role": "model" if m.role is Role.ASSISTANT else "user",
                "parts": [{"text": m.text_for_plain_transport()}],
            }
            for m in messages
            if m.role is not Role.SYSTEM
        ]
        payload: dict[str, JsonValue] = {"contents": contents}
        if system_parts:
            payload["system_instruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        return payload

    def complete(
        self,
        messages: tuple[Message, ...],
        model: str = "",
        effort: Effort = Effort.MEDIUM,
    ) -> Completion:
        """POST :generateContent and decode one Completion."""
        _ = effort
        token, _ = self.store.resolve(self.provider, self.api_key_env)
        if not token:
            raise BackendError(
                f"missing {self.api_key_env} for provider `{self.provider}` "
                f"(export it or run `phi auth set {self.provider}`)"
            )
        resolved = model or self.default_model
        url = f"{self.BASE_URL}/{resolved}:generateContent"
        raw = _post_json(
            url, {"x-goog-api-key": token}, self._build_payload(messages), self.timeout
        )
        try:
            decoded = _GeminiResponse.model_validate_json(raw)
        except ValidationError as exc:
            raise BackendError(f"malformed response from gemini-api: {exc}") from exc
        if not decoded.candidates:
            raise BackendError("empty candidates returned by gemini-api")
        text = "".join(part.text for part in decoded.candidates[0].content.parts)
        usage = Usage(
            input_tokens=decoded.usageMetadata.promptTokenCount,
            output_tokens=decoded.usageMetadata.candidatesTokenCount,
            cached_tokens=decoded.usageMetadata.cachedContentTokenCount,
        )
        return Completion(text=text, model=resolved, usage=usage)

    def auth_status(self) -> AuthStatus:
        """Report secret-free authentication status from GEMINI_API_KEY or credential store."""
        return self.store.http_auth_status(self.provider, self.api_key_env, self.BASE_URL)

    def status(self) -> BackendStatus:
        """Report whether GEMINI_API_KEY is available from env or local credential store."""
        auth = self.auth_status()
        return BackendStatus(
            provider=self.provider,
            kind="http",
            available=auth.available,
            detail=auth.detail,
        )
