"""Neo ERP procurement tools, served over the Model Context Protocol (MCP).

Run it on its own to check it starts (it waits for a client on stdin/stdout):

    python server.py

Normally you don't run it yourself: `agent.py` and `try_tools.py` start it as a
child process and talk to it over stdio.

Three tools are exposed:

- get_supplier                 read-only
- search_suppliers             read-only
- create_purchase_order_draft  writes, but only a *draft* that a person must approve

The tool descriptions below are written for the model, not for humans reading
the code. They are the only thing the agent knows about each tool, so they say
what the tool does, when to use it, and what it will not do.
"""

from __future__ import annotations

from decimal import Decimal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field

import procurement_adapter as procurement

# Guardrail: the most an agent may put on a single draft. Anything larger has to
# be raised by a person. The human-in-the-loop lesson builds the approval queue.
AGENT_DRAFT_LIMIT = Decimal("25000")

# Every write is stamped with who made it. Here it's a fixed agent identity;
# later lessons pass the real caller through.
AGENT_ACTOR = "agent:procurement-assistant"

mcp = MCPServer(
    name="neo-erp-procurement",
    instructions=(
        "Procurement tools for Neo ERP. Look suppliers up before drafting orders. "
        "Purchase orders created here are drafts only; a person approves them."
    ),
)


class OrderLine(BaseModel):
    item: str = Field(description="What is being bought, e.g. 'A4 copy paper, 80gsm, box of 5 reams'.")
    quantity: int = Field(gt=0, description="How many units. Must be a positive whole number.")
    unit_price: float = Field(ge=0, description="Price per unit in USD, before tax.")


@mcp.tool(
    annotations=ToolAnnotations(title="Get supplier", read_only_hint=True, open_world_hint=False),
)
def get_supplier(supplier_id: int) -> dict:
    """Get one supplier's details by its numeric ID.

    Returns name, category, country, payment terms and whether the supplier is
    active. Use search_suppliers first if you only know the name or category.
    """
    supplier = procurement.get_supplier(supplier_id)
    if supplier is None:
        raise ToolError(f"No supplier with ID {supplier_id}. Use search_suppliers to find the right ID.")
    return supplier


@mcp.tool(
    annotations=ToolAnnotations(title="Search suppliers", read_only_hint=True, open_world_hint=False),
)
def search_suppliers(query: str = "", include_inactive: bool = False) -> list[dict]:
    """Find suppliers whose name or category contains the query text.

    Leave query empty to list all suppliers. Inactive suppliers are hidden
    unless include_inactive is true; inactive suppliers cannot receive orders.
    Returns at most 20 suppliers.
    """
    return procurement.list_suppliers(search=query or None, active_only=not include_inactive, limit=20)


@mcp.tool(
    annotations=ToolAnnotations(
        title="Create purchase order draft",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=False,
    ),
)
def create_purchase_order_draft(supplier_id: int, lines: list[OrderLine], note: str = "") -> dict:
    """Create a DRAFT purchase order for an active supplier.

    The draft is not sent to the supplier and does not commit any spend. A
    person must review and approve it in Neo ERP. Each call creates a new
    draft, so call it once per order. Drafts over 25,000 USD are refused; tell
    the user a person must raise those. Put the business reason in note.
    """
    total = sum((Decimal(str(line.unit_price)) * line.quantity for line in lines), Decimal("0"))
    if total > AGENT_DRAFT_LIMIT:
        raise ToolError(
            f"Draft total {total:.2f} USD is over the agent limit of {AGENT_DRAFT_LIMIT} USD. "
            "A person must raise this order."
        )
    try:
        po = procurement.create_purchase_order_draft(
            supplier_id,
            [line.model_dump() for line in lines],
            actor=AGENT_ACTOR,
            note=note,
        )
    except ValueError as exc:
        # Business-rule failures go back to the model as a readable error it can act on.
        raise ToolError(str(exc)) from exc
    po["next_step"] = "Draft saved. A person must approve it before it is sent to the supplier."
    return po


if __name__ == "__main__":
    mcp.run()  # stdio transport by default
