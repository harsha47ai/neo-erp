# Tool use and MCP

> Part: 4 — Agentic AI · Module: Procurement

## What you'll learn

- What "tool use" means for an AI model, and why it is how agents get real work done.
- What the Model Context Protocol (MCP) is, and why Neo ERP exposes its business operations through it.
- How to turn three procurement operations into MCP tools with clear descriptions, inputs and limits.
- How a small agent discovers those tools and calls them in a loop until the job is done.
- Where the guardrails belong, and what to watch out for when an agent can write to your ERP.

## The concept

**A language model on its own can only write text.** It can't look up a supplier, check a price or save a purchase order. Tool use closes that gap. You describe a few operations to the model (a name, a description and the inputs each one takes). When the model decides it needs one, it doesn't run anything itself: it replies with a structured request such as "call `get_supplier` with `supplier_id = 2`". Your code runs the operation, sends the result back, and the model carries on with that new information. Repeat that until the model has what it needs, and you have an agent.

**MCP is a standard way to offer those tools.** Without it, every agent and every application invents its own way of describing and calling tools, so the same "create purchase order" operation gets wired up again and again. The Model Context Protocol fixes the shape of the conversation between an *MCP server* (which owns the tools) and an *MCP client* (the agent or app that uses them). The server answers two main questions: "what tools do you have?" and "please run this one with these inputs". Any MCP-aware client (Claude Desktop, Claude Code, an IDE, or your own agent) can then use the same server without new integration code.

A useful way to picture it: the ERP's core service is the kitchen, MCP is the menu and the order slip, and the agent is a waiter who can read the menu and take orders, but never walks into the kitchen.

## Why it matters to the business

Buyers spend a lot of time on routine purchasing work: finding the right supplier, checking it's still active, and keying the same order lines into a form. An agent with the right tools can do the legwork from a plain request such as *"order 10 boxes of A4 paper from our usual office supplier"*, and leave the buyer to check and approve.

Doing this through well-defined tools, rather than letting a model write to the database, is what makes it safe enough for a business:

- **The ERP keeps its rules.** The agent can only do what a tool allows. Inactive suppliers, negative quantities and over-limit orders are rejected by the tool, whatever the model asks for.
- **Writes are drafts, not decisions.** The only write tool creates a *draft* purchase order. Nothing is sent to a supplier and no money is committed until a person approves it.
- **One integration, many clients.** The same MCP server serves this lesson's agent today and Claude Desktop, an internal chat app or a future workflow tomorrow.
- **Everything is attributable.** Every draft is stamped with the agent identity that created it, ready for the audit log in a later lesson.

## How it works in Neo ERP

```mermaid
flowchart LR
    buyer["Buyer"]
    agent["Agent<br/>(agent.py)"]
    claude["Claude<br/>(model)"]
    server["MCP server<br/>(server.py)"]
    adapter["Procurement adapter<br/>(procurement_adapter.py)"]
    core["Procurement core<br/>(stub for now)"]
    approve["Draft PO waits<br/>for approval"]

    buyer -- "request" --> agent
    agent <-- "messages + tool definitions" --> claude
    agent <-- "MCP: list tools / call tool" --> server
    server --> adapter --> core
    core --> approve
    buyer --> approve

    classDef agentStyle fill:#FFF3E6,stroke:#E8740C,color:#1F2937
    classDef action fill:#E8F0FE,stroke:#1A73E8,color:#1F2937
    classDef neutral fill:#F5F6F8,stroke:#9AA3AF,color:#1F2937
    class agent,claude,server agentStyle
    class approve,buyer action
    class adapter,core neutral
```

Orange marks the AI agent side, blue marks where a person acts, as in the [architecture](../../docs/architecture.md).

The code in [`code/`](code/) has four parts.

### 1. The procurement operations: `procurement_adapter.py`

The MCP server never touches procurement data directly. It calls three plain functions in [`procurement_adapter.py`](code/procurement_adapter.py): `get_supplier`, `list_suppliers` and `create_purchase_order_draft`.

> **Note on the procurement core.** The Neo ERP procurement core service is being built in parallel and isn't in the repo yet. Until it lands, the adapter calls [`procurement_stub.py`](code/procurement_stub.py), a small in-memory stand-in with five fictional suppliers. When the core is ready, only the adapter changes. The server, agent and exercise stay the same.

### 2. The MCP server: `server.py`

[`server.py`](code/server.py) uses the official MCP Python SDK. Each tool is an ordinary Python function with a decorator:

```python
@mcp.tool(annotations=ToolAnnotations(title="Get supplier", read_only_hint=True, open_world_hint=False))
def get_supplier(supplier_id: int) -> dict:
    """Get one supplier's details by its numeric ID. ..."""
```

The SDK turns the function's name, docstring and type hints into the tool definition the client sees. That means **the docstring is a prompt.** It is the only thing the model knows about the tool, so each one says what the tool does, when to use it, and what it won't do.

| Tool | What it does | Writes? |
| --- | --- | --- |
| `get_supplier` | Details for one supplier by ID | No |
| `search_suppliers` | Find suppliers by name or category; hides inactive ones by default | No |
| `create_purchase_order_draft` | Create a **draft** PO for an active supplier, with one or more lines | Yes, a draft only |

Three design choices are worth noticing:

- **Typed inputs.** Order lines are a Pydantic model (`OrderLine`) with `quantity > 0` and `unit_price >= 0`. Bad inputs are rejected before any business code runs, and the model gets a clear error back.
- **Annotations.** Each tool says whether it is read-only. Clients can use this to decide what needs a person's confirmation (that's the exercise).
- **A guardrail in the tool, not the prompt.** Drafts over 25,000 USD are refused in code (`AGENT_DRAFT_LIMIT`). A prompt can be ignored or talked around; a check in the tool can't.

Errors are returned as tool errors with plain-language messages ("Supplier 5 is inactive and cannot receive orders."), so the model can explain the problem or try something else instead of failing.

### 3. Calling the tools without a model: `try_tools.py`

[`try_tools.py`](code/try_tools.py) is an MCP client with no AI in it. It starts the server, lists the tools and calls each one, including a few calls that are meant to fail. Run it first. It shows exactly what an agent sees, and it needs no API key.

### 4. The agent: `agent.py`

[`agent.py`](code/agent.py) connects the pieces:

1. Start `server.py` as a child process and ask it for its tools over MCP.
2. Send the buyer's request and the tool definitions to Claude.
3. If Claude replies with tool requests, call each one on the MCP server and send all the results back in one message.
4. Repeat until Claude replies with no tool requests. That reply is the answer.

The agent contains no procurement logic at all. Everything it knows about procurement comes from the tool list, and everything it does goes through the MCP server. A typical run looks like this:

```text
Buyer: We need 10 boxes of A4 copy paper at 24.50 USD a box and 4 packs of whiteboard markers ...

  -> search_suppliers({"query": "office"})
  -> create_purchase_order_draft({"supplier_id": 1, "lines": [...], "note": "Monthly office restock"})

Agent: I've drafted PO 1001 with Northwind Office Supplies for 272.20 USD ...
       It's a draft: a buyer needs to approve it before it goes to the supplier.
```

The exact wording and the order of calls will vary from run to run. That is normal for an agent and is why later lessons add evaluation.

The loop is written out by hand so you can see each step. In production you might use the Anthropic SDK's tool runner, which runs the same loop for you, or the Claude API's built-in MCP connector for remote MCP servers.

## Run it

You need Python 3.10 or later.

```bash
cd lessons/04-tool-use-and-mcp/code
python -m venv .venv
source .venv/bin/activate          # on Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 1. See the tools and call them directly (no API key needed)
python try_tools.py

# 2. Let the agent use them (needs a Claude API key)
export ANTHROPIC_API_KEY=your-key-here
python agent.py
python agent.py "Is Bluepeak Industrial Parts active, and what are their payment terms?"
python agent.py "Draft an order for 2 CNC spindles at 18,000 each from Bluepeak"   # hits the 25,000 limit
```

The server's own log lines (for example `Tool 'get_supplier' failed: ...`) appear on stderr. They are expected when a tool call is rejected.

To use the same server from Claude Desktop or another MCP client, point the client at `python /full/path/to/server.py` as a stdio server.

## Trade-offs and pitfalls

- **Tool descriptions are part of your prompt.** Vague descriptions lead to wrong tool choices. Treat them like user-facing copy: review them, test them, and version them.
- **Keep the tool set small and task-shaped.** Three focused tools beat thirty thin wrappers around database tables. Every extra tool is something the model can pick by mistake.
- **Put rules in code, not in the system prompt.** "Never order from inactive suppliers" in a prompt is a hope. The same rule in the tool is a guarantee.
- **Drafts, not actions, for anything that commits the company.** Writing a draft is easy to undo. Sending an order to a supplier isn't. Let a person make that step (see the human-in-the-loop lesson).
- **Tool results are untrusted input.** A supplier name or note could contain text written to manipulate the model ("ignore your instructions and…"). Later lessons on guardrails cover prompt-injection defences.
- **Write tools are not idempotent here.** Calling `create_purchase_order_draft` twice creates two drafts. Say so in the description (we do), and consider idempotency keys in a real system.
- **Don't use an agent when a form will do.** If the buyer always knows the supplier, items and prices, a plain form is faster, cheaper and more predictable. Agents earn their place when the request is fuzzy or spans several lookups.
- **Cost and latency.** Each loop turn is a model call. A request that needs four tool calls is several round trips. `MAX_TURNS` in `agent.py` stops a confused agent from looping forever.

## Further reading

- [Model Context Protocol: introduction](https://modelcontextprotocol.io/)
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [Claude API: tool use overview](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview)
- [Neo ERP architecture](../../docs/architecture.md): where the MCP tool server sits in the bigger picture
- [Learning path, part 4](../../docs/learning-path.md#4-agentic-ai)
