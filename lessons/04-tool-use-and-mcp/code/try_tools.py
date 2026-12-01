"""Call the procurement MCP tools directly, with no AI model involved.

    python try_tools.py

This is what an agent does under the hood: start the server, ask it which
tools it has, then call them by name with JSON arguments. No API key needed.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

# The server is a child process; pass our environment on so NEO_LESSON_BACKEND and
# NEO_DATABASE_URL reach it.
SERVER = StdioServerParameters(
    command=sys.executable, args=[str(Path(__file__).with_name("server.py"))], env=dict(os.environ)
)


def show(result) -> None:
    label = "ERROR" if result.is_error else "ok"
    text = "\n".join(block.text for block in result.content if block.type == "text")
    print(f"  [{label}] {text}\n")


async def main() -> None:
    async with stdio_client(SERVER) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            print("Tools the server offers:\n")
            for tool in (await session.list_tools()).tools:
                read_only = tool.annotations.read_only_hint if tool.annotations else None
                print(f"- {tool.name}  (read-only: {read_only})")
                print(f"  input schema: {json.dumps(tool.input_schema)[:160]}...\n")

            calls = [
                ("search_suppliers", {"query": "office"}),
                ("get_supplier", {"supplier_id": 2}),
                ("get_supplier", {"supplier_id": 99}),  # does not exist: returns an error
                (
                    "create_purchase_order_draft",
                    {
                        "supplier_id": 1,
                        "lines": [{"description": "A4 copy paper, box of 5 reams", "quantity": 10, "unit_price": 24.50}],
                        "notes": "Monthly office restock",
                    },
                ),
                (  # over the agent limit: refused by the guardrail in server.py
                    "create_purchase_order_draft",
                    {"supplier_id": 2, "lines": [{"description": "Rack server", "quantity": 2, "unit_price": 18000}]},
                ),
            ]
            for name, args in calls:
                print(f"> {name}({json.dumps(args)})")
                show(await session.call_tool(name, args))


if __name__ == "__main__":
    asyncio.run(main())
