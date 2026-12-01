# Code

Working code for lesson 04. See the [lesson guide](../README.md) for the full walkthrough and setup.

| File | What it is |
| --- | --- |
| `server.py` | The MCP server. Exposes `get_supplier`, `search_suppliers` and `create_purchase_order_draft` as MCP tools, with typed inputs, annotations and a 25,000 per-order limit. |
| `try_tools.py` | An MCP client with no AI model. Lists the tools and calls each one, including calls that fail on purpose. No API key needed. |
| `agent.py` | A small agent: discovers the tools over MCP, sends them to Claude, and runs the tool-calling loop until Claude gives a final answer. Needs a Claude API key. |
| `procurement_adapter.py` | The only file that talks to procurement. Uses the in-memory stub by default, or the real core service with `NEO_LESSON_BACKEND=core`. |
| `procurement_stub.py` | In-memory stand-in for the procurement core, with the same fictional suppliers as the core's sample data. |
| `requirements.txt` | `mcp` (v2) and `anthropic`. |

```bash
pip install -r requirements.txt
python try_tools.py                 # no API key needed
ANTHROPIC_API_KEY=... python agent.py

# against the real procurement core (see the lesson guide for setup)
NEO_LESSON_BACKEND=core NEO_DATABASE_URL=postgresql+psycopg://neo:neo@localhost:5432/neo_erp python try_tools.py
```
