# Exercise: ask before the agent writes

## Goal

Right now the agent creates purchase orders without checking with the buyer first. Change `agent.py` so it **asks the buyer to confirm before calling any tool that writes**, and tells Claude when the buyer says no. Read-only tools should still run without asking.

Then, as a stretch, add a fourth tool so the agent can look up a draft it created earlier.

## Steps

1. Run `python try_tools.py` and note which tools report `read-only: True` and which report `False`. That flag comes from the `ToolAnnotations` in `server.py`.
2. In `agent.py`, keep a record of which tools are read-only when you list them from the server (look at `tool.annotations.read_only_hint`).
3. Before calling a tool that isn't read-only, print what the agent wants to do and ask `Allow this? [y/N]` with `input()`.
4. If the buyer says no, **don't call the tool**. Instead, send Claude a `tool_result` for that call with `is_error` set to true and a short message such as "The buyer declined this action."
5. Run `python agent.py` twice: once answering `y`, once answering `n`. Read how Claude reports back in each case.

**Stretch: a fourth tool.**

6. Add `get_purchase_order(po_id: int)` to `procurement_stub.py`, `procurement_adapter.py` and `server.py`. Mark it read-only and write a description that tells the model when to use it.
7. Ask the agent: *"Draft a PO for 5 toner cartridges at 89 each from Acme Office, then read it back to me."* Check that it uses your new tool.

## Hints

- Treat a missing annotation as "not read-only". When you're unsure whether something writes, it's safer to ask.
- Every `tool_use` block in Claude's reply needs a matching `tool_result` in the next message, including the ones you declined. Leaving one out makes the API return an error.
- `input()` blocks the event loop, which is fine for a command-line demo. A real app would put the request in an approval queue instead (that's the human-in-the-loop lesson).
- For the stretch, the stub keeps orders in the `PURCHASE_ORDERS` dictionary, and the server process only lives as long as one agent run, so stub orders don't survive between runs. With the `core` backend, call `service.get_purchase_order(session, po_id)` and orders persist in PostgreSQL.

## What done looks like

- Lookups (`search_suppliers`, `get_supplier`) run without a prompt.
- `create_purchase_order_draft` always stops and asks first.
- Answering `n` means no order is created, and the agent's final answer says the buyer declined rather than claiming an order exists.
- Answering `y` gives the same result as before.
- (Stretch) `try_tools.py` lists four tools, and the agent reads back the order it just created with the right total.
