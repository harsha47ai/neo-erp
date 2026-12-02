"""Request bodies for the HTTP API (validated by Pydantic v2)."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProductCreate(Body):
    sku: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9-]+$")
    name: str = Field(min_length=1, max_length=200)
    unit_price_cents: int = Field(ge=0)
    reorder_point: int = Field(default=0, ge=0)
    reorder_qty: int = Field(default=0, ge=0)
    lead_time_days: int = Field(default=7, ge=0, le=365)


class StockAdjust(Body):
    quantity: int = Field(description="Positive adds stock, negative removes it.")
    reason: Literal["receipt", "adjustment"] = "adjustment"
    reference: str | None = Field(default=None, max_length=100)


class CustomerCreate(Body):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=1, max_length=200)


class OrderLineIn(Body):
    sku: str
    quantity: int = Field(gt=0)


class OrderCreate(Body):
    customer_code: str
    lines: list[OrderLineIn] = Field(min_length=1)
    requested_date: date | None = None
    customer_note: str | None = Field(default=None, max_length=500)
    created_by: str = Field(default="user:api", max_length=100)


class AgentRunCreate(Body):
    request: str = Field(min_length=1, max_length=4000)
    requested_by: str = Field(min_length=1, max_length=100, description="The person asking, e.g. user:priya")
    read_only: bool = Field(default=False, description="Narrow this run to read tools only.")
    customer_code: str | None = Field(default=None, description="Bind this run's drafts to one customer.")


class ApprovalDecision(Body):
    decided_by: str = Field(min_length=1, max_length=100, description="The person deciding, e.g. user:sam")
    note: str | None = Field(default=None, max_length=500)
