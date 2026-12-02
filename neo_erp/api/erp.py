"""ERP routes. Thin: parse the request, call the service, shape the response."""

from fastapi import APIRouter, Depends
from sqlmodel import Session

from neo_erp.db import get_session
from neo_erp.models import MovementReason, OrderStatus
from neo_erp.schemas import CustomerCreate, OrderCreate, ProductCreate, StockAdjust
from neo_erp.services import inventory, sales

router = APIRouter(tags=["erp"])


@router.post("/products", status_code=201)
def create_product(body: ProductCreate, session: Session = Depends(get_session)):
    return inventory.create_product(session, **body.model_dump())


@router.get("/products")
def list_products(session: Session = Depends(get_session)):
    return inventory.list_products(session)


@router.get("/products/{sku}/stock")
def get_stock(sku: str, session: Session = Depends(get_session)):
    return inventory.stock_level(session, sku)


@router.post("/products/{sku}/stock-adjustments")
def adjust_stock(sku: str, body: StockAdjust, session: Session = Depends(get_session)):
    return inventory.adjust_stock(
        session, sku=sku, quantity=body.quantity, reason=MovementReason(body.reason), reference=body.reference
    )


@router.get("/products/{sku}/movements")
def list_movements(sku: str, session: Session = Depends(get_session)):
    return inventory.list_movements(session, sku)


@router.post("/customers", status_code=201)
def create_customer(body: CustomerCreate, session: Session = Depends(get_session)):
    return sales.create_customer(session, code=body.code, name=body.name)


@router.get("/customers")
def list_customers(session: Session = Depends(get_session)):
    return sales.list_customers(session)


@router.post("/sales-orders", status_code=201)
def create_order(body: OrderCreate, session: Session = Depends(get_session)):
    order = sales.create_draft_order(
        session,
        customer_code=body.customer_code,
        lines=[(line.sku, line.quantity) for line in body.lines],
        requested_date=body.requested_date,
        customer_note=body.customer_note,
        created_by=body.created_by,
    )
    return sales.order_to_dict(session, order)


@router.get("/sales-orders")
def list_orders(status: OrderStatus | None = None, session: Session = Depends(get_session)):
    return [sales.order_to_dict(session, o) for o in sales.list_orders(session, status)]


@router.get("/sales-orders/{order_id}")
def get_order(order_id: int, session: Session = Depends(get_session)):
    return sales.order_to_dict(session, sales.get_order(session, order_id))


@router.post("/sales-orders/{order_id}/confirm")
def confirm_order(order_id: int, session: Session = Depends(get_session)):
    """A person confirming an order directly. Agents cannot reach this; they go through /approvals."""
    order = sales.confirm_order(session, order_id)
    session.commit()
    session.refresh(order)
    return sales.order_to_dict(session, order)
