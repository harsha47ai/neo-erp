"""Database tables.

Two groups:
- ERP records: products, stock movements, customers, sales orders, reorder proposals.
- Control records: approvals, agent runs and agent steps (the audit trail).
"""

from datetime import date, datetime, timezone
from enum import Enum

from sqlalchemy import Column, JSON
from sqlmodel import Field, Relationship, SQLModel


def utcnow() -> datetime:
    # Always store time zone aware UTC timestamps.
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# ERP records
# ---------------------------------------------------------------------------


class Product(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    sku: str = Field(index=True, unique=True)
    name: str
    unit_price_cents: int = Field(ge=0)
    on_hand: int = Field(default=0, ge=0)
    reorder_point: int = Field(default=0, ge=0)
    reorder_qty: int = Field(default=0, ge=0)
    lead_time_days: int = Field(default=7, ge=0)


class MovementReason(str, Enum):
    receipt = "receipt"
    adjustment = "adjustment"
    sale = "sale"


class StockMovement(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    product_id: int = Field(foreign_key="product.id", index=True)
    quantity: int  # positive = into stock, negative = out of stock
    reason: MovementReason
    reference: str | None = None  # e.g. "SO-12" for a sale
    created_at: datetime = Field(default_factory=utcnow, index=True)


class Customer(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    code: str = Field(index=True, unique=True)
    name: str = Field(index=True)


class OrderStatus(str, Enum):
    draft = "draft"
    confirmed = "confirmed"
    cancelled = "cancelled"


class SalesOrder(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    customer_id: int = Field(foreign_key="customer.id")
    status: OrderStatus = OrderStatus.draft
    requested_date: date | None = None
    # Free text from the customer. Stored as data, never treated as instructions.
    customer_note: str | None = None
    created_by: str  # "user:<name>" or "agent:<name>"
    idempotency_key: str | None = Field(default=None, unique=True, index=True)
    created_at: datetime = Field(default_factory=utcnow)
    confirmed_at: datetime | None = None

    lines: list["SalesOrderLine"] = Relationship(back_populates="order")


class SalesOrderLine(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    order_id: int = Field(foreign_key="salesorder.id", index=True)
    product_id: int = Field(foreign_key="product.id")
    quantity: int = Field(gt=0)
    unit_price_cents: int = Field(ge=0)

    order: SalesOrder = Relationship(back_populates="lines")


class ReorderStatus(str, Enum):
    proposed = "proposed"
    placed = "placed"
    rejected = "rejected"


class ReorderProposal(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    product_id: int = Field(foreign_key="product.id")
    quantity: int = Field(gt=0)
    reason: str
    status: ReorderStatus = ReorderStatus.proposed
    created_by: str
    idempotency_key: str | None = Field(default=None, unique=True, index=True)
    created_at: datetime = Field(default_factory=utcnow)


# ---------------------------------------------------------------------------
# Control records
# ---------------------------------------------------------------------------


class ApprovalKind(str, Enum):
    confirm_sales_order = "confirm_sales_order"
    place_reorder = "place_reorder"


class ApprovalStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class Approval(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    kind: ApprovalKind
    record_id: int  # id of the sales order or reorder proposal
    summary: str
    status: ApprovalStatus = ApprovalStatus.pending
    requested_by: str
    run_id: str | None = Field(default=None, index=True)
    decided_by: str | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class RunStatus(str, Enum):
    running = "running"
    completed = "completed"
    handed_off = "handed_off"  # a limit was hit or the agent asked for a person
    failed = "failed"


class AgentRun(SQLModel, table=True):
    id: str = Field(primary_key=True)
    agent_name: str
    request: str
    requested_by: str
    status: RunStatus = RunStatus.running
    provider: str
    model: str
    scope: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    limits: dict = Field(default_factory=dict, sa_column=Column(JSON))
    report: dict | None = Field(default=None, sa_column=Column(JSON))
    handoff_reason: str | None = None
    model_calls: int = 0
    tool_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    idempotency_key: str | None = Field(default=None, unique=True, index=True)
    started_at: datetime = Field(default_factory=utcnow)
    ended_at: datetime | None = None


class StepKind(str, Enum):
    model_call = "model_call"
    tool_call = "tool_call"
    decision = "decision"
    handoff = "handoff"
    approval = "approval"
    error = "error"


class AgentStep(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    run_id: str = Field(foreign_key="agentrun.id", index=True)
    seq: int
    kind: StepKind
    name: str
    status: str = "ok"  # ok | error | denied
    input: dict | None = Field(default=None, sa_column=Column(JSON))
    output: dict | None = Field(default=None, sa_column=Column(JSON))
    input_tokens: int = 0
    output_tokens: int = 0
    duration_ms: int = 0
    created_at: datetime = Field(default_factory=utcnow)
