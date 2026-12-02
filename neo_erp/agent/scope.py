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

READ_PERMISSIONS = frozenset({PRODUCT_READ, STOCK_READ, CUSTOMER_READ, SALES_READ})
WRITE_PERMISSIONS = frozenset({SALES_ORDER_DRAFT, REORDER_PROPOSE})

# Deliberately absent: "sales_order:confirm", "reorder:place", "approval:decide".
# No agent profile can hold them; only people act on approvals.


# Actions only a person can take. Shown on the Agents screen so the boundary is visible.
HUMAN_ONLY_ACTIONS = (
    ("sales_order:confirm", "Confirm a sales order (takes stock)"),
    ("reorder:place", "Place a reorder with a supplier"),
    ("approval:decide", "Approve or reject anything an agent drafted"),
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
    permissions=READ_PERMISSIONS | WRITE_PERMISSIONS,
    title="Order desk agent",
    description="Answers stock and order questions, drafts sales orders and proposes reorders. "
    "A person approves every draft before anything changes.",
)

# The MCP server (neo_erp/mcp_server.py): the same tools and permissions as the order
# desk, used by an outside MCP client (Claude Desktop, Claude Code, ...) with its own model.
MCP_CLIENT = AgentProfile(
    name="mcp",
    permissions=READ_PERMISSIONS | WRITE_PERMISSIONS,
    title="MCP server",
    description="Gives Claude Desktop, Claude Code or any other MCP client the order desk tools, with the "
    "same permissions. Drafts and proposals made through it wait for a person to approve them.",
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
