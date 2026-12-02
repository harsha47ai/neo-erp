"""Permissions for agents: what kind of record, which action, bound per run.

An agent is never given a person's account. It gets a fixed identity
("agent:order-desk") and a set of permissions written as `record:action`.
Each run can narrow that set further (read-only, one customer only), and the
result is frozen before the model is called. Nothing the model says or a tool
returns can change it.
"""

from dataclasses import dataclass

# Read permissions
PRODUCT_READ = "product:read"
STOCK_READ = "stock:read"
CUSTOMER_READ = "customer:read"
SALES_READ = "sales:read"
# Write permissions: these only ever create drafts or proposals
SALES_ORDER_DRAFT = "sales_order:draft"
REORDER_PROPOSE = "reorder:propose"

# Procurement (needs PostgreSQL; see docs/procurement.md)
SUPPLIER_READ = "supplier:read"
PURCHASE_ORDER_READ = "purchase_order:read"
PURCHASE_ORDER_DRAFT = "purchase_order:draft"  # an agent's order always waits in the approval queue

SALES_READ_PERMISSIONS = frozenset({PRODUCT_READ, STOCK_READ, CUSTOMER_READ, SALES_READ})
SALES_WRITE_PERMISSIONS = frozenset({SALES_ORDER_DRAFT, REORDER_PROPOSE})
PROCUREMENT_PERMISSIONS = frozenset({SUPPLIER_READ, PURCHASE_ORDER_READ, PURCHASE_ORDER_DRAFT})

READ_PERMISSIONS = SALES_READ_PERMISSIONS | {SUPPLIER_READ, PURCHASE_ORDER_READ}
WRITE_PERMISSIONS = SALES_WRITE_PERMISSIONS | {PURCHASE_ORDER_DRAFT}

# Deliberately absent: "sales_order:confirm", "reorder:place", "approval:decide", "purchase_order:approve".
# No agent profile can hold them; only people act on approvals.


# Actions only a person can take. Shown on the Agents screen so the boundary is visible.
HUMAN_ONLY_ACTIONS = (
    ("sales_order:confirm", "Confirm a sales order (takes stock)"),
    ("reorder:place", "Place a reorder with a supplier"),
    ("approval:decide", "Approve or reject anything an agent drafted"),
    ("purchase_order:approve", "Approve or reject a purchase order"),
)


@dataclass(frozen=True)
class AgentProfile:
    name: str
    permissions: frozenset[str]
    title: str = ""
    description: str = ""

    @property
    def identity(self) -> str:
        return f"agent:{self.name}"


ORDER_DESK = AgentProfile(
    name="order-desk",
    permissions=SALES_READ_PERMISSIONS | SALES_WRITE_PERMISSIONS,
    title="Order desk agent",
    description="Answers stock and order questions, drafts sales orders and proposes reorders. "
    "A person approves every draft before anything changes.",
)

# The MCP server (neo_erp/mcp_server.py): the order desk tools with the same permissions,
# plus procurement, used by an outside MCP client (Claude Desktop, Claude Code, ...) with its own model.
MCP_CLIENT = AgentProfile(
    name="mcp",
    permissions=READ_PERMISSIONS | WRITE_PERMISSIONS,
    title="MCP server",
    description="Gives Claude Desktop, Claude Code or any other MCP client the order desk tools, with the "
    "same permissions, plus suppliers and purchase orders. Everything it drafts waits for a person to approve it.",
)

# Every agent the app knows about, by name.
AGENTS: dict[str, AgentProfile] = {ORDER_DESK.name: ORDER_DESK, MCP_CLIENT.name: MCP_CLIENT}


@dataclass(frozen=True)
class RunScope:
    """The permissions and record bindings for one run."""

    permissions: frozenset[str]
    customer_code: str | None = None  # if set, drafts are only allowed for this customer

    @classmethod
    def for_run(cls, profile: AgentProfile, *, read_only: bool = False, customer_code: str | None = None) -> "RunScope":
        permissions = profile.permissions - WRITE_PERMISSIONS if read_only else profile.permissions
        return cls(permissions=frozenset(permissions), customer_code=customer_code.upper() if customer_code else None)

    def allows(self, permission: str) -> bool:
        return permission in self.permissions
