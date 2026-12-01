"""A tiny in-memory stand-in for the Neo ERP procurement core.

This file exists only so lesson 04 runs on its own. When the real procurement
core service lands, `procurement_adapter.py` switches to it and this file can
be deleted. The data is fictional.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from decimal import Decimal


@dataclass
class Supplier:
    id: int
    name: str
    category: str
    country: str
    payment_terms: str
    active: bool = True


@dataclass
class PurchaseOrderLine:
    item: str
    quantity: int
    unit_price: Decimal

    @property
    def total(self) -> Decimal:
        return self.unit_price * self.quantity


@dataclass
class PurchaseOrder:
    id: int
    supplier_id: int
    lines: list[PurchaseOrderLine]
    status: str
    created_by: str
    created_at: str
    note: str = ""
    currency: str = "USD"

    @property
    def total(self) -> Decimal:
        return sum((line.total for line in self.lines), Decimal("0"))


SUPPLIERS: dict[int, Supplier] = {
    s.id: s
    for s in [
        Supplier(1, "Northwind Office Supplies", "office supplies", "US", "Net 30"),
        Supplier(2, "Bluepeak Industrial Parts", "machine parts", "DE", "Net 45"),
        Supplier(3, "Greenleaf Packaging Co.", "packaging", "IN", "Net 30"),
        Supplier(4, "Harbor Lane IT Services", "IT hardware", "GB", "Net 15"),
        Supplier(5, "Old Mill Paper Traders", "office supplies", "US", "Net 60", active=False),
    ]
}

PURCHASE_ORDERS: dict[int, PurchaseOrder] = {}
_next_po_id = 1001


def get_supplier(supplier_id: int) -> Supplier | None:
    return SUPPLIERS.get(supplier_id)


def list_suppliers(*, active_only: bool = True, search: str | None = None, limit: int = 50) -> list[Supplier]:
    results = [s for s in SUPPLIERS.values() if s.active or not active_only]
    if search:
        needle = search.lower()
        results = [s for s in results if needle in s.name.lower() or needle in s.category.lower()]
    return results[:limit]


def create_purchase_order_draft(
    supplier_id: int, lines: list[dict], *, actor: str, note: str = ""
) -> PurchaseOrder:
    """Create a purchase order in `draft` status. Drafts never commit spend."""
    global _next_po_id
    supplier = SUPPLIERS.get(supplier_id)
    if supplier is None:
        raise ValueError(f"Supplier {supplier_id} does not exist.")
    if not supplier.active:
        raise ValueError(f"Supplier {supplier_id} ({supplier.name}) is inactive and cannot receive orders.")
    if not lines:
        raise ValueError("A purchase order needs at least one line.")

    parsed = []
    for line in lines:
        quantity = int(line["quantity"])
        unit_price = Decimal(str(line["unit_price"]))
        if quantity <= 0:
            raise ValueError(f"Quantity must be positive (got {quantity} for {line['item']!r}).")
        if unit_price < 0:
            raise ValueError(f"Unit price cannot be negative (got {unit_price} for {line['item']!r}).")
        parsed.append(PurchaseOrderLine(str(line["item"]), quantity, unit_price))

    po = PurchaseOrder(
        id=_next_po_id,
        supplier_id=supplier_id,
        lines=parsed,
        status="draft",
        created_by=actor,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        note=note,
    )
    PURCHASE_ORDERS[po.id] = po
    _next_po_id += 1
    return po


def money(amount: Decimal) -> str:
    return f"{amount:.2f}"


def to_dict(obj) -> dict:
    """Plain-dict view of a stub record, with decimals as strings."""
    data = asdict(obj)
    if isinstance(obj, PurchaseOrder):
        data["total"] = money(obj.total)
        for line, src in zip(data["lines"], obj.lines):
            line["unit_price"] = money(src.unit_price)
            line["total"] = money(src.total)
    return data
