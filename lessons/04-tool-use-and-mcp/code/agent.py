"""A small procurement agent that uses the Neo ERP MCP tools.

    export ANTHROPIC_API_KEY=...   # or sign in with `ant auth login`
    python agent.py "Order 10 boxes of A4 paper at 24.50 each from our office supplier"

With no argument it runs a built-in example request.

How it works, in four steps:

1. Start the MCP server (server.py) and ask it for its tools.
2. Hand those tool definitions to Claude along with the user's request.
3. When Claude asks to use a tool, call it on the MCP server and send back the result.
4. Repeat until Claude answers without asking for a tool.

The loop is written out by hand so you can see every step. The Anthropic SDK
also has a tool runner that does this loop for you; see the lesson guide.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import anthropic
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

MODEL = "claude-opus-5-5"
MAX_TURNS = 10  # safety stop: never let the loop run forever

SYSTEM_PROMPT = """You are a procurement assistant inside Neo ERP, working for a buyer.
Use the tools to look up suppliers and to prepare purchase order drafts.
Check the supplier exists and is active before drafting an order.
If a request is missing something you need (supplier, quantity or price), ask the buyer instead of guessing.
Purchase orders you create wait for a person to approve them. Say so when you report back.
Keep your final answer short: what you did, the order number and total, and anything the buyer must do next."""

EXAMPLE_REQUEST = (
    "We need 10 boxes of A4 copy paper at 24.50 USD a box and 4 packs of whiteboard markers "
    "at 6.80 a pack from our usual office supplies vendor. Please draft the PO for the monthly restock."
)

# The server is a child process; pass our environment on so NEO_LESSON_BACKEND and
# NEO_DATABASE_URL reach it.
SERVER = StdioServerParameters(
    command=sys.executable, args=[str(Path(__file__).with_name("server.py"))], env=dict(os.environ)
)


def to_claude_tool(tool) -> dict:
    """Translate an MCP tool definition into the shape the Claude API expects."""
    return {
        "name": tool.name,
        "description": tool.description or "",
        "input_schema": tool.input_schema,
    }


def result_text(result) -> str:
    """Flatten an MCP tool result into plain text for the model."""
    return "\n".join(block.text for block in result.content if block.type == "text") or "(no output)"


async def run(request: str) -> None:
    client = anthropic.AsyncAnthropic()

    async with stdio_client(SERVER) as (read, write):
        async with ClientSession(read, write) as session:
            # Step 1: discover the tools. The agent has no procurement code of its own.
            await session.initialize()
            mcp_tools = (await session.list_tools()).tools
            tools = [to_claude_tool(t) for t in mcp_tools]
            print(f"Connected to MCP server with tools: {', '.join(t['name'] for t in tools)}\n")
            print(f"Buyer: {request}\n")

            messages: list[dict] = [{"role": "user", "content": request}]

            for _ in range(MAX_TURNS):
                # Step 2: ask Claude what to do next.
                response = await client.beta.messages.create(
                    model=MODEL,
                    max_tokens=16000,
                    system=SYSTEM_PROMPT,
                    tools=tools,
                    messages=messages,
                    output_config={"effort": "medium"},
                    # If the model declines a request on safety grounds, the API
                    # retries it on a suitable fallback model in the same call.
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                )

                if response.stop_reason == "refusal":
                    print("Claude declined this request.")
                    return
                if response.stop_reason == "max_tokens":
                    print("The response was cut off (max_tokens). Try a shorter request.")
                    return

                # Keep Claude's full reply (including tool requests) in the conversation.
                messages.append({"role": "assistant", "content": response.content})

                tool_calls = [block for block in response.content if block.type == "tool_use"]
                if not tool_calls:
                    # Step 4: no more tools requested, so this is the final answer.
                    answer = "\n".join(block.text for block in response.content if block.type == "text")
                    print(f"Agent: {answer}")
                    return

                # Step 3: run every tool Claude asked for, then send all results back together.
                tool_results = []
                for call in tool_calls:
                    print(f"  -> {call.name}({json.dumps(call.input)})")
                    result = await session.call_tool(call.name, call.input)
                    text = result_text(result)
                    print(f"     {'error: ' if result.is_error else ''}{text[:200]}{'...' if len(text) > 200 else ''}\n")
                    tool_results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": call.id,
                            "content": text,
                            "is_error": bool(result.is_error),
                        }
                    )
                messages.append({"role": "user", "content": tool_results})

            print(f"Stopped after {MAX_TURNS} turns without a final answer.")


if __name__ == "__main__":
    asyncio.run(run(" ".join(sys.argv[1:]) or EXAMPLE_REQUEST))
