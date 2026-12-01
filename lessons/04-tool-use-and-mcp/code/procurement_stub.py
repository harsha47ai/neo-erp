"""A tiny in-memory stand-in for the Neo ERP procurement core.

It exists so lesson 04 runs with nothing but Python: no database, no Docker.
It copies the core's rules that matter for this lesson (inactive suppliers
can't receive orders, an agent's order waits for a person's approval) and
returns records in the same shape as the core's read schemas. The data is
fictional and matches the core's seed data, plus one inactive supplier.

To run the lesson against the real core service instead, see
`procurement_adapter.py`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _supplier(id, code, name, country, currency, terms, active=True) -> dict:
    return {
        "id": id, "code": code, "name": name, "country": country, "currency": currency,
        "payment_terms_days": terms, "is_active": active,
    }


SUPPLIERS: dict[int, dict] = {
    s["id"]: s
    for s in [
        _supplier(1, "ACME-OFFICE", "Acme Office Supplies", "US", "USD", 30),
        _supplier(2, "NORTHWIND-IT", "Northwind IT Hardware", "GB", "GBP", 45),
        _supplier(3, "BLUEPEAK-PKG", "Bluepeak Packaging", "DE", "EUR", 30),
        _supplier(4, "SUNRISE-CLEAN", "Sunrise Cleaning Services", "IN", "INR", 15),
        _supplier(5, "OLDMILL-PAPER", "Old Mill Paper Traders", "US", "USD", 60, active=False),
    ]
}

PURCHASE_ORDERS: dict[int, dict] = {}
_next_po_id = 1


def get_supplier(supplier_id: int) -> dict | None:
    supplier = SUPPLIERS.get(supplier_id)
    return dict(supplier) if supplier else None


def list_suppliers(*, active_only: bool = True, search: str | None = None, limit: int = 50) -> list[dict]:
    results = [s for s in SUPPLIERS.values() if s["is_active"] or not active_only]
    if search:
        needle = search.lower()
        results = [s for s in results if needle in s["name"].lower() or needle in s["code"].lower()]
    return [dict(s) for s in sorted(results, key=lambda s: s["name"])[:limit]]


def create_purchase_order_draft(supplier_id: int, lines: list[dict], *, actor_id: str, notes: str | None) -> dict:
    """Create an agent's purchase order. Like the core, it waits for a person's approval."""
    global _next_po_id
    supplier = SUPPLIERS.get(supplier_id)
    if supplier is None:
        raise ValueError(f"Supplier {supplier_id} not found.")
    if not supplier["is_active"]:
        raise ValueError(f"Supplier {supplier['code']} is inactive.")
    if not lines:
        raise ValueError("A purchase order needs at least one line.")

    built, total = [], Decimal("0")
    for line_no, line in enumerate(lines, start=1):
        quantity, unit_price = Decimal(str(line["quantity"])), Decimal(str(line["unit_price"]))
        line_total = (quantity * unit_price).quantize(CENT, rounding=ROUND_HALF_UP)
        total += line_total
        built.append({
            "line_no": line_no, "description": line["description"],
            "quantity": str(quantity), "unit_price": str(unit_price.quantize(CENT)), "line_total": str(line_total),
        })

    po_id, _next_po_id = _next_po_id, _next_po_id + 1
    po = {
        "id": po_id, "number": f"PO-{po_id:06d}", "supplier_id": supplier_id,
        "status": "pending_approval", "currency": supplier["currency"], "notes": notes,
        "total_amount": str(total), "created_by_id": actor_id, "created_by_type": "agent",
        "created_at": _now(), "lines": built,
    }
    PURCHASE_ORDERS[po_id] = po
    return dict(po)
