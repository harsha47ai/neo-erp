"""Request and response shapes for the procurement API (and for agent tools later)."""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from neo_erp.procurement.models import PurchaseOrderStatus


def _upper(v: str | None) -> str | None:
    return v.upper() if isinstance(v, str) else v


# ---------- Suppliers ----------


class SupplierBase(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = None
    country: str | None = Field(default=None, min_length=2, max_length=2, description="ISO country code")
    currency: str = Field(default="USD", min_length=3, max_length=3, description="ISO currency code")
    payment_terms_days: int = Field(default=30, ge=0, le=365)

    _norm = field_validator("country", "currency")(_upper)


class SupplierCreate(SupplierBase):
    code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")

    _norm_code = field_validator("code")(_upper)


class SupplierUpdate(BaseModel):
    """Only the fields that are sent are changed."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = None
    country: str | None = Field(default=None, min_length=2, max_length=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    is_active: bool | None = None

    _norm = field_validator("country", "currency")(_upper)


class SupplierRead(SupplierBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ---------- Purchase orders ----------


class PurchaseOrderLineIn(BaseModel):
    item_code: str | None = Field(default=None, max_length=64)
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=2)


class PurchaseOrderLineRead(PurchaseOrderLineIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    line_no: int
    line_total: Decimal


class PurchaseOrderCreate(BaseModel):
    supplier_id: int
    currency: str | None = Field(
        default=None, min_length=3, max_length=3, description="Defaults to the supplier's currency"
    )
    expected_delivery_date: date | None = None
    notes: str | None = None
    lines: list[PurchaseOrderLineIn] = Field(min_length=1)

    _norm = field_validator("currency")(_upper)


class PurchaseOrderUpdate(BaseModel):
    """Edit a draft or pending order. Sending `lines` replaces all lines."""

    expected_delivery_date: date | None = None
    notes: str | None = None
    lines: list[PurchaseOrderLineIn] | None = Field(default=None, min_length=1)


class PurchaseOrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    supplier_id: int
    status: PurchaseOrderStatus
    currency: str
    expected_delivery_date: date | None
    notes: str | None
    total_amount: Decimal
    created_by_id: str
    created_by_type: str
    created_at: datetime
    updated_at: datetime
    lines: list[PurchaseOrderLineRead]


class ReasonIn(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)


class RequiredReasonIn(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)
