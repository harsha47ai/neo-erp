"""The one place lesson 04 talks to procurement.

The MCP server (`server.py`) only calls the three functions below. They return
plain dicts, so the server never depends on how procurement stores its data.

Today they call `procurement_stub.py`, an in-memory stand-in. When the Neo ERP
procurement core service is available (planned import path:
`neo_erp.procurement.service`), re-point these three functions at it. Nothing
else in the lesson needs to change. That is the point of an adapter.
"""

from __future__ import annotations

import procurement_stub as core

BACKEND = "in-memory stub (procurement_stub.py)"


def get_supplier(supplier_id: int) -> dict | None:
    supplier = core.get_supplier(supplier_id)
    return core.to_dict(supplier) if supplier else None


def list_suppliers(search: str | None = None, active_only: bool = True, limit: int = 20) -> list[dict]:
    return [core.to_dict(s) for s in core.list_suppliers(active_only=active_only, search=search, limit=limit)]


def create_purchase_order_draft(supplier_id: int, lines: list[dict], actor: str, note: str = "") -> dict:
    return core.to_dict(core.create_purchase_order_draft(supplier_id, lines, actor=actor, note=note))
