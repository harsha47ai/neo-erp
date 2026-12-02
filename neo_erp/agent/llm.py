"""Provider-agnostic model interface.

The runner only knows `LLMClient.complete(...)`. Adapters translate to and from
each provider's wire format:

- AnthropicClient         - Claude through the Anthropic Python SDK
- OpenAICompatibleClient  - open models behind an OpenAI-style /chat/completions API

Conversation format used inside Neo ERP (plain dicts, easy to log and test):

    {"role": "user", "text": "..."}
    {"role": "assistant", "text": "...", "tool_calls": [ToolCall, ...], "raw": <provider payload>}
    {"role": "tool_results", "results": [{"tool_call_id": "...", "content": "...", "is_error": bool}]}
"""

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx


class LLMError(Exception):
    """A model call failed and retrying will not help (bad request, auth, ...)."""


class TransientLLMError(LLMError):
    """A model call failed in a way that is worth retrying (rate limit, overload, network)."""


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall]
    stop_reason: str
    input_tokens: int
    output_tokens: int
    raw: Any = None  # the provider's own assistant content, replayed on the next turn


@dataclass
class ToolSchema:
    name: str
    description: str
    input_schema: dict


@dataclass
class LLMRequest:
    system: str
    messages: list[dict]
    tools: list[ToolSchema] = field(default_factory=list)


class LLMClient(Protocol):
    provider: str
    model: str

    def complete(self, request: LLMRequest) -> LLMResponse: ...


# ---------------------------------------------------------------------------
# Anthropic
# ---------------------------------------------------------------------------


class AnthropicClient:
    provider = "anthropic"

    def __init__(
        self,
        *,
        model: str,
        api_key: str | None,
        timeout: float,
        max_output_tokens: int,
        http_client=None,  # an httpx2.Client, for tests
    ):
        import anthropic

        self._anthropic = anthropic
        # The SDK can retry on its own; we turn that off so retries are explicit,
        # logged and counted by our own retry helper.
        self._client = anthropic.Anthropic(
            api_key=api_key, timeout=timeout, max_retries=0, http_client=http_client
        )
        self.model = model
        self.max_output_tokens = max_output_tokens

    def complete(self, request: LLMRequest) -> LLMResponse:
        a = self._anthropic
        try:
            extra = {}
            if request.tools:  # a health check sends no tools
                extra["tools"] = [
                    {"name": t.name, "description": t.description, "input_schema": t.input_schema}
                    for t in request.tools
                ]
            resp = self._client.messages.create(
                model=self.model,
                max_tokens=self.max_output_tokens,
                system=request.system,
                messages=[self._to_wire(m) for m in request.messages],
                **extra,
            )
        except (a.APIConnectionError, a.RateLimitError, a.InternalServerError) as exc:
            raise TransientLLMError(str(exc)) from exc
        except a.APIStatusError as exc:
            if exc.status_code in (408, 409, 429) or exc.status_code >= 500:
                raise TransientLLMError(str(exc)) from exc
            raise LLMError(str(exc)) from exc

        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [ToolCall(b.id, b.name, dict(b.input)) for b in resp.content if b.type == "tool_use"]
        return LLMResponse(
            text=text,
            tool_calls=calls,
            stop_reason=resp.stop_reason or "",
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
            raw=resp.content,  # includes any thinking blocks, which must be sent back unchanged
        )

    @staticmethod
    def _to_wire(message: dict) -> dict:
        role = message["role"]
        if role == "user":
            return {"role": "user", "content": message["text"]}
        if role == "assistant":
            if message.get("raw") is not None:
                return {"role": "assistant", "content": message["raw"]}
            content: list[dict] = []
            if message.get("text"):
                content.append({"type": "text", "text": message["text"]})
            for c in message.get("tool_calls", []):
                content.append({"type": "tool_use", "id": c.id, "name": c.name, "input": c.input})
            return {"role": "assistant", "content": content}
        if role == "tool_results":
            return {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": r["tool_call_id"],
                        "content": r["content"],
                        "is_error": r["is_error"],
                    }
                    for r in message["results"]
                ],
            }
        raise ValueError(f"Unknown role {role}")


# ---------------------------------------------------------------------------
# OpenAI-compatible (open models via vLLM, Ollama, LM Studio, ...)
# ---------------------------------------------------------------------------


class OpenAICompatibleClient:
    provider = "openai_compatible"

    def __init__(
        self,
        *,
        model: str,
        base_url: str,
        api_key: str | None,
        timeout: float,
        max_output_tokens: int,
        transport: httpx.BaseTransport | None = None,
    ):
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._http = httpx.Client(base_url=base_url, timeout=timeout, headers=headers, transport=transport)
        self.model = model
        self.max_output_tokens = max_output_tokens

    def complete(self, request: LLMRequest) -> LLMResponse:
        body = {
            "model": self.model,
            "max_tokens": self.max_output_tokens,
            "messages": [{"role": "system", "content": request.system}] + self.to_wire(request.messages),
        }
        if request.tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {"name": t.name, "description": t.description, "parameters": t.input_schema},
                }
                for t in request.tools
            ]
        try:
            resp = self._http.post("/chat/completions", json=body)
        except httpx.TransportError as exc:
            raise TransientLLMError(str(exc)) from exc
        if resp.status_code == 429 or resp.status_code >= 500:
            raise TransientLLMError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        if resp.status_code >= 400:
            raise LLMError(f"HTTP {resp.status_code}: {resp.text[:200]}")

        data = resp.json()
        choice = data["choices"][0]
        msg = choice["message"]
        calls = []
        for c in msg.get("tool_calls") or []:
            try:
                args = json.loads(c["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                # Keep going: input validation will reject this and tell the model.
                args = {"_unparseable_arguments": c["function"]["arguments"]}
            calls.append(ToolCall(c["id"], c["function"]["name"], args))
        usage = data.get("usage") or {}
        return LLMResponse(
            text=msg.get("content") or "",
            tool_calls=calls,
            stop_reason="tool_use" if calls else (choice.get("finish_reason") or ""),
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
        )

    @staticmethod
    def to_wire(messages: list[dict]) -> list[dict]:
        out: list[dict] = []
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["text"]})
            elif m["role"] == "assistant":
                entry: dict = {"role": "assistant", "content": m.get("text") or None}
                if m.get("tool_calls"):
                    entry["tool_calls"] = [
                        {
                            "id": c.id,
                            "type": "function",
                            "function": {"name": c.name, "arguments": json.dumps(c.input)},
                        }
                        for c in m["tool_calls"]
                    ]
                out.append(entry)
            elif m["role"] == "tool_results":
                for r in m["results"]:
                    out.append({"role": "tool", "tool_call_id": r["tool_call_id"], "content": r["content"]})
        return out


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def build_llm_client(settings) -> LLMClient:
    provider = settings.resolved_provider()
    if provider == "anthropic":
        return AnthropicClient(
            model=settings.model,
            api_key=settings.anthropic_api_key,
            timeout=settings.model_call_timeout_seconds,
            max_output_tokens=settings.max_output_tokens,
        )
    if provider == "openai_compatible":
        return OpenAICompatibleClient(
            model=settings.model,
            base_url=settings.openai_base_url,
            api_key=settings.openai_api_key,
            timeout=settings.model_call_timeout_seconds,
            max_output_tokens=settings.max_output_tokens,
        )
    from neo_erp.agent.mock_llm import DemoOrderDeskLLM

    return DemoOrderDeskLLM()
