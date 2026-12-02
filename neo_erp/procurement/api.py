"""HTTP API for procurement. Thin: validate input, call the service, commit."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from neo_erp.api.deps import ActorDep, SessionDep
from neo_erp.procurement import service
from neo_erp.procurement.models import PurchaseOrderStatus
from neo_erp.procurement.schemas import (
    PurchaseOrderCreate,
    PurchaseOrderRead,
    PurchaseOrderUpdate,
    ReasonIn,
    RequiredReasonIn,
    SupplierCreate,
    SupplierRead,
    SupplierUpdate,
)

router = APIRouter(prefix="/procurement", tags=["procurement"])

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


# ---------- Suppliers ----------


@router.get("/suppliers", response_model=list[SupplierRead])
def list_suppliers(
    session: SessionDep,
    active_only: bool = True,
    search: str | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    return service.list_suppliers(
        session, active_only=active_only, search=search, limit=limit, offset=offset
    )


@router.post("/suppliers", response_model=SupplierRead, status_code=status.HTTP_201_CREATED)
def create_supplier(data: SupplierCreate, session: SessionDep, actor: ActorDep):
    supplier = service.create_supplier(session, data, actor)
    session.commit()
    return supplier


@router.get("/suppliers/{supplier_id}", response_model=SupplierRead)
def get_supplier(supplier_id: int, session: SessionDep):
    supplier = service.get_supplier(session, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=404, detail=f"Supplier {supplier_id} not found.")
    return supplier


@router.patch("/suppliers/{supplier_id}", response_model=SupplierRead)
def update_supplier(supplier_id: int, data: SupplierUpdate, session: SessionDep, actor: ActorDep):
    supplier = service.update_supplier(session, supplier_id, data, actor)
    session.commit()
    return supplier


# ---------- Purchase orders ----------


@router.get("/purchase-orders", response_model=list[PurchaseOrderRead])
def list_purchase_orders(
    session: SessionDep,
    status: PurchaseOrderStatus | None = None,
    supplier_id: int | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    return service.list_purchase_orders(
        session, status=status, supplier_id=supplier_id, limit=limit, offset=offset
    )


@router.post(
    "/purchase-orders", response_model=PurchaseOrderRead, status_code=status.HTTP_201_CREATED
)
def create_purchase_order(data: PurchaseOrderCreate, session: SessionDep, actor: ActorDep):
    po = service.create_purchase_order_draft(session, data, actor)
    session.commit()
    return po


@router.get("/purchase-orders/{po_id}", response_model=PurchaseOrderRead)
def get_purchase_order(po_id: int, session: SessionDep):
    po = service.get_purchase_order(session, po_id)
    if po is None:
        raise HTTPException(status_code=404, detail=f"Purchase order {po_id} not found.")
    return po


@router.patch("/purchase-orders/{po_id}", response_model=PurchaseOrderRead)
def update_purchase_order(
    po_id: int, data: PurchaseOrderUpdate, session: SessionDep, actor: ActorDep
):
    po = service.update_purchase_order(session, po_id, data, actor)
    session.commit()
    return po


@router.post("/purchase-orders/{po_id}/submit", response_model=PurchaseOrderRead)
def submit_purchase_order(
    po_id: int, session: SessionDep, actor: ActorDep, body: ReasonIn | None = None
):
    po = service.submit_purchase_order(session, po_id, actor, body.reason if body else None)
    session.commit()
    return po


@router.post("/purchase-orders/{po_id}/approve", response_model=PurchaseOrderRead)
def approve_purchase_order(
    po_id: int, session: SessionDep, actor: ActorDep, body: ReasonIn | None = None
):
    po = service.approve_purchase_order(session, po_id, actor, body.reason if body else None)
    session.commit()
    return po


@router.post("/purchase-orders/{po_id}/reject", response_model=PurchaseOrderRead)
def reject_purchase_order(
    po_id: int, body: RequiredReasonIn, session: SessionDep, actor: ActorDep
):
    po = service.reject_purchase_order(session, po_id, actor, body.reason)
    session.commit()
    return po


@router.post("/purchase-orders/{po_id}/cancel", response_model=PurchaseOrderRead)
def cancel_purchase_order(
    po_id: int, body: RequiredReasonIn, session: SessionDep, actor: ActorDep
):
    po = service.cancel_purchase_order(session, po_id, actor, body.reason)
    session.commit()
    return po
