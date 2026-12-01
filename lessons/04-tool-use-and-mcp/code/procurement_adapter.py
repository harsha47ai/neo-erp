"""The one place lesson 04 talks to procurement.

The MCP server (`server.py`) only calls the three functions below. They take
and return plain Python values, so the server doesn't care where procurement
data lives. Business-rule failures are raised as ValueError with a message a
person (or a model) can understand.

Two backends:

- "stub" (default): `procurement_stub.py`, in memory. Nothing to install.
- "core": the real Neo ERP procurement core service (`core/` at the repo root),
  backed by PostgreSQL, with every change written to the audit log.

Choose with an environment variable:

    NEO_LESSON_BACKEND=core python try_tools.py
"""

from __future__ import annotations

import os

AGENT_ID = "procurement-assistant"  # who the audit log says made each change
BACKEND = os.environ.get("NEO_LESSON_BACKEND", "stub").lower()

if BACKEND == "core":
    from neo_erp.common.actor import Actor, ActorType
    from neo_erp.common.db import get_sessionmaker
    from neo_erp.common.errors import DomainError
    from neo_erp.procurement import service
    from neo_erp.procurement.schemas import PurchaseOrderCreate, PurchaseOrderRead, SupplierRead
    from pydantic import ValidationError

    AGENT = Actor(id=AGENT_ID, type=ActorType.AGENT)
    _SUPPLIER_FIELDS = {"id", "code", "name", "country", "currency", "payment_terms_days", "is_active"}

    def _supplier(s) -> dict:
        return SupplierRead.model_validate(s).model_dump(mode="json", include=_SUPPLIER_FIELDS)

    def get_supplier(supplier_id: int) -> dict | None:
        with get_sessionmaker()() as session:
            supplier = service.get_supplier(session, supplier_id)
            return _supplier(supplier) if supplier else None

    def list_suppliers(search: str | None = None, active_only: bool = True, limit: int = 20) -> list[dict]:
        with get_sessionmaker()() as session:
            return [_supplier(s) for s in service.list_suppliers(session, active_only=active_only, search=search, limit=limit)]

    def create_purchase_order_draft(supplier_id: int, lines: list[dict], notes: str | None = None) -> dict:
        try:
            data = PurchaseOrderCreate(supplier_id=supplier_id, lines=lines, notes=notes)
        except ValidationError as exc:
            raise ValueError(str(exc)) from exc
        with get_sessionmaker()() as session:
            try:
                po = service.create_purchase_order_draft(session, data, AGENT)
            except DomainError as exc:
                raise ValueError(str(exc)) from exc
            # The service adds the order and its audit entry; the caller commits both together.
            session.commit()
            result = PurchaseOrderRead.model_validate(po).model_dump(mode="json", exclude={"updated_at", "expected_delivery_date"})
            for line in result["lines"]:
                line.pop("id", None)
                line.pop("item_code", None)
            return result

elif BACKEND == "stub":
    import procurement_stub as _stub

    def get_supplier(supplier_id: int) -> dict | None:
        return _stub.get_supplier(supplier_id)

    def list_suppliers(search: str | None = None, active_only: bool = True, limit: int = 20) -> list[dict]:
        return _stub.list_suppliers(active_only=active_only, search=search, limit=limit)

    def create_purchase_order_draft(supplier_id: int, lines: list[dict], notes: str | None = None) -> dict:
        return _stub.create_purchase_order_draft(supplier_id, lines, actor_id=AGENT_ID, notes=notes)

else:
    raise SystemExit(f"NEO_LESSON_BACKEND must be 'stub' or 'core', not {BACKEND!r}.")
