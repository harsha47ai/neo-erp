"""The provider adapters, tested against fake HTTP servers (no network, no key)."""

import json

import httpx
import httpx2  # the HTTP library the Anthropic SDK uses
import pytest

from neo_erp.agent.llm import (
    AnthropicClient,
    LLMError,
    LLMRequest,
    OpenAICompatibleClient,
    ToolCall,
    ToolSchema,
    TransientLLMError,
)
from neo_erp.agent.tools import TOOLS

CONVERSATION = [
    {"role": "user", "text": "<request>stock for SKU-1001?</request>"},
    {"role": "assistant", "text": "", "tool_calls": [ToolCall("t1", "get_stock", {"sku": "SKU-1001"})], "raw": None},
    {"role": "tool_results", "results": [{"tool_call_id": "t1", "content": '{"on_hand": 120}', "is_error": False}]},
]
TOOL = TOOLS["get_stock"]
REQUEST = LLMRequest(system="sys", messages=CONVERSATION, tools=[ToolSchema(TOOL.name, TOOL.description, TOOL.json_schema())])


def test_anthropic_adapter_round_trip():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-test",
            "stop_reason": "tool_use", "stop_sequence": None,
            "content": [
                {"type": "text", "text": "Checking."},
                {"type": "tool_use", "id": "t2", "name": "submit_report",
                 "input": {"outcome": "answered", "summary": "120 on hand"}},
            ],
            "usage": {"input_tokens": 321, "output_tokens": 45},
        })

    client = AnthropicClient(model="claude-test", api_key="test", timeout=5, max_output_tokens=256,
                             http_client=httpx2.Client(transport=httpx2.MockTransport(handler)))
    resp = client.complete(REQUEST)

    assert resp.text == "Checking."
    assert resp.tool_calls[0].name == "submit_report"
    assert (resp.input_tokens, resp.output_tokens) == (321, 45)
    body = seen["body"]
    assert body["system"] == "sys" and body["tools"][0]["name"] == "get_stock"
    assert body["messages"][1]["content"][0]["type"] == "tool_use"
    assert body["messages"][2]["content"][0] == {
        "type": "tool_result", "tool_use_id": "t1", "content": '{"on_hand": 120}', "is_error": False,
    }


@pytest.mark.parametrize("status,error", [(529, TransientLLMError), (429, TransientLLMError), (400, LLMError)])
def test_anthropic_adapter_classifies_errors(status, error):
    transport = httpx2.MockTransport(lambda r: httpx2.Response(status, json={"type": "error", "error": {"type": "x", "message": "x"}}))
    client = AnthropicClient(model="m", api_key="test", timeout=5, max_output_tokens=10,
                             http_client=httpx2.Client(transport=transport))
    with pytest.raises(error):
        client.complete(REQUEST)


def test_openai_compatible_adapter_round_trip():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "choices": [{"finish_reason": "tool_calls", "message": {"content": None, "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "get_stock", "arguments": '{"sku": "SKU-2002"}'}},
            ]}}],
            "usage": {"prompt_tokens": 200, "completion_tokens": 30},
        })

    client = OpenAICompatibleClient(model="open-model", base_url="http://fake/v1", api_key=None, timeout=5,
                                    max_output_tokens=256, transport=httpx.MockTransport(handler))
    resp = client.complete(REQUEST)

    assert resp.tool_calls[0].input == {"sku": "SKU-2002"} and resp.stop_reason == "tool_use"
    assert (resp.input_tokens, resp.output_tokens) == (200, 30)
    roles = [m["role"] for m in seen["body"]["messages"]]
    assert roles == ["system", "user", "assistant", "tool"]
    assert seen["body"]["tools"][0]["function"]["name"] == "get_stock"


def test_tool_schemas_have_no_refs():
    # Nested models are inlined so providers that do not resolve $ref still work.
    for tool in TOOLS.values():
        assert "$ref" not in json.dumps(tool.json_schema())
