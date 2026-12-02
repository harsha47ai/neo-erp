"""Sales service: customers and sales orders.

Rules:
- An order starts as a draft. Drafts do not touch stock.
- Confirming an order takes stock out (one sale movement per line).
- Confirmation is all-or-nothing: if any line is short, nothing changes.
"""

from datetime import date

from sqlmodel import Session, col, or_, select

from neo_erp.models import (
    Customer,
    MovementReason,
    OrderStatus,
    Product,
    SalesOrder,
    SalesOrderLine,
    StockMovement,
    utcnow,
)
from neo_erp.services.errors import InsufficientStock, InvalidRequest, NotFound
from neo_erp.services.inventory import get_product

# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------


def create_customer(session: Session, *, code: str, name: str) -> Customer:
    code = code.strip().upper()
    if session.exec(select(Customer).where(Customer.code == code)).first():
        raise InvalidRequest(f"A customer with code {code} already exists.")
    customer = Customer(code=code, name=name)
    session.add(customer)
    session.commit()
    session.refresh(customer)
    return customer


def list_customers(session: Session) -> list[Customer]:
    return list(session.exec(select(Customer).order_by(Customer.code)))


def find_customers(session: Session, query: str, limit: int = 5) -> list[Customer]:
    pattern = f"%{query.strip()}%"
    stmt = (
        select(Customer)
        .where(or_(col(Customer.code).ilike(pattern), col(Customer.name).ilike(pattern)))
        .order_by(Customer.code)
        .limit(limit)
    )
    return list(session.exec(stmt))


def get_customer(session: Session, code: str) -> Customer:
    customer = session.exec(select(Customer).where(Customer.code == code.strip().upper())).first()
    if customer is None:
        raise NotFound(f"No customer with code {code}.")
    return customer


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------


def get_order(session: Session, order_id: int) -> SalesOrder:
    order = session.get(SalesOrder, order_id)
    if order is None:
        raise NotFound(f"No sales order {order_id}.")
    return order


def list_orders(session: Session, status: OrderStatus | None = None) -> list[SalesOrder]:
    stmt = select(SalesOrder).order_by(col(SalesOrder.id).desc())
    if status:
        stmt = stmt.where(SalesOrder.status == status)
    return list(session.exec(stmt))


def build_draft_order(
    session: Session,
    *,
    customer_code: str,
    lines: list[tuple[str, int]],
    created_by: str,
    requested_date: date | None = None,
    customer_note: str | None = None,
    idempotency_key: str | None = None,
) -> tuple[SalesOrder, bool]:
    """Create a draft order (not committed). Returns (order, created).

    If the idempotency key was used before, the existing order is returned
    instead of a duplicate.
    """
    if idempotency_key:
        existing = session.exec(select(SalesOrder).where(SalesOrder.idempotency_key == idempotency_key)).first()
        if existing:
            return existing, False

    if not lines:
        raise InvalidRequest("An order needs at least one line.")
    skus = [sku.strip().upper() for sku, _ in lines]
    if len(set(skus)) != len(skus):
        raise InvalidRequest("Each SKU may appear only once per order.")

    customer = get_customer(session, customer_code)
    order = SalesOrder(
        customer_id=customer.id,
        requested_date=requested_date,
        customer_note=customer_note,
        created_by=created_by,
        idempotency_key=idempotency_key,
    )
    session.add(order)
    session.flush()  # assigns order.id
    for sku, qty in lines:
        if qty <= 0:
            raise InvalidRequest(f"Quantity for {sku} must be positive.")
        product = get_product(session, sku)
        session.add(
            SalesOrderLine(
                order_id=order.id,
                product_id=product.id,
                quantity=qty,
                unit_price_cents=product.unit_price_cents,
            )
        )
    session.flush()
    session.refresh(order)
    return order, True


def create_draft_order(session: Session, **kwargs) -> SalesOrder:
    """Create and commit a draft order (used by people through the API)."""
    order, _ = build_draft_order(session, **kwargs)
    session.commit()
    session.refresh(order)
    return order


def confirm_order(session: Session, order_id: int) -> SalesOrder:
    """Confirm a draft: take stock out for every line, or change nothing.

    Does not commit, so callers (the API route or an approval) can commit the
    confirmation together with their own records.
    """
    order = get_order(session, order_id)
    if order.status != OrderStatus.draft:
        raise InvalidRequest(f"Order {order_id} is {order.status.value}; only drafts can be confirmed.")

    shortfalls = []
    for line in order.lines:
        product = session.get(Product, line.product_id)
        if product.on_hand < line.quantity:
            shortfalls.append({"sku": product.sku, "requested": line.quantity, "on_hand": product.on_hand})
    if shortfalls:
        raise InsufficientStock(f"Not enough stock to confirm order {order_id}.", {"shortfalls": shortfalls})

    for line in order.lines:
        product = session.get(Product, line.product_id)
        product.on_hand -= line.quantity
        session.add(product)
        session.add(
            StockMovement(
                product_id=product.id,
                quantity=-line.quantity,
                reason=MovementReason.sale,
                reference=f"SO-{order.id}",
            )
        )
    order.status = OrderStatus.confirmed
    order.confirmed_at = utcnow()
    session.add(order)
    return order


def cancel_order(session: Session, order_id: int) -> SalesOrder:
    order = get_order(session, order_id)
    if order.status != OrderStatus.draft:
        raise InvalidRequest(f"Order {order_id} is {order.status.value}; only drafts can be cancelled.")
    order.status = OrderStatus.cancelled
    session.add(order)
    return order


def order_to_dict(session: Session, order: SalesOrder) -> dict:
    customer = session.get(Customer, order.customer_id)
    lines = []
    for line in order.lines:
        product = session.get(Product, line.product_id)
        lines.append(
            {
                "sku": product.sku,
                "name": product.name,
                "quantity": line.quantity,
                "unit_price_cents": line.unit_price_cents,
                "line_total_cents": line.quantity * line.unit_price_cents,
            }
        )
    return {
        "id": order.id,
        "reference": f"SO-{order.id}",
        "customer": {"code": customer.code, "name": customer.name},
        "status": order.status.value,
        "requested_date": order.requested_date.isoformat() if order.requested_date else None,
        "customer_note": order.customer_note,
        "created_by": order.created_by,
        "lines": lines,
        "total_cents": sum(line["line_total_cents"] for line in lines),
    }
