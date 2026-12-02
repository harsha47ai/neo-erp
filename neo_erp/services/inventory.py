"""Inventory service: products, stock levels, movements, sales pace and reorders.

All inventory business rules live here. Routes and agent tools call these
functions; they never touch the tables directly.
"""

import math
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta

from sqlmodel import Session, col, func, or_, select

from neo_erp.models import (
    MovementReason,
    OrderStatus,
    Product,
    ReorderProposal,
    ReorderStatus,
    SalesOrder,
    SalesOrderLine,
    StockMovement,
    utcnow,
)
from neo_erp.services.errors import InvalidRequest, NotFound

# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------


def create_product(
    session: Session,
    *,
    sku: str,
    name: str,
    unit_price_cents: int,
    reorder_point: int = 0,
    reorder_qty: int = 0,
    lead_time_days: int = 7,
) -> Product:
    sku = sku.strip().upper()
    if session.exec(select(Product).where(Product.sku == sku)).first():
        raise InvalidRequest(f"A product with SKU {sku} already exists.")
    product = Product(
        sku=sku,
        name=name,
        unit_price_cents=unit_price_cents,
        reorder_point=reorder_point,
        reorder_qty=reorder_qty,
        lead_time_days=lead_time_days,
    )
    session.add(product)
    session.commit()
    session.refresh(product)
    return product


def list_products(session: Session) -> list[Product]:
    return list(session.exec(select(Product).order_by(Product.sku)))


def get_product(session: Session, sku: str) -> Product:
    product = session.exec(select(Product).where(Product.sku == sku.strip().upper())).first()
    if product is None:
        raise NotFound(f"No product with SKU {sku}.")
    return product


def search_products(session: Session, query: str, limit: int = 10) -> list[Product]:
    pattern = f"%{query.strip()}%"
    stmt = (
        select(Product)
        .where(or_(col(Product.sku).ilike(pattern), col(Product.name).ilike(pattern)))
        .order_by(Product.sku)
        .limit(limit)
    )
    return list(session.exec(stmt))


# ---------------------------------------------------------------------------
# Stock
# ---------------------------------------------------------------------------


def adjust_stock(
    session: Session,
    *,
    sku: str,
    quantity: int,
    reason: MovementReason = MovementReason.adjustment,
    reference: str | None = None,
) -> Product:
    """Add (positive) or remove (negative) stock. Stock can never go below zero."""
    if quantity == 0:
        raise InvalidRequest("Quantity must not be zero.")
    if reason == MovementReason.sale:
        raise InvalidRequest("Sales reduce stock through order confirmation, not manual adjustment.")
    product = get_product(session, sku)
    if product.on_hand + quantity < 0:
        raise InvalidRequest(
            f"Adjustment would make stock negative for {product.sku}.",
            {"on_hand": product.on_hand, "quantity": quantity},
        )
    product.on_hand += quantity
    session.add(StockMovement(product_id=product.id, quantity=quantity, reason=reason, reference=reference))
    session.commit()
    session.refresh(product)
    return product


def list_movements(session: Session, sku: str, limit: int = 50) -> list[StockMovement]:
    product = get_product(session, sku)
    stmt = (
        select(StockMovement)
        .where(StockMovement.product_id == product.id)
        .order_by(col(StockMovement.created_at).desc())
        .limit(limit)
    )
    return list(session.exec(stmt))


def quantity_in_open_drafts(session: Session, product_id: int) -> int:
    """Units sitting in draft orders that are not yet confirmed."""
    stmt = (
        select(func.coalesce(func.sum(SalesOrderLine.quantity), 0))
        .join(SalesOrder)
        .where(SalesOrderLine.product_id == product_id, SalesOrder.status == OrderStatus.draft)
    )
    return int(session.exec(stmt).one())


@dataclass
class StockLevel:
    sku: str
    name: str
    on_hand: int
    in_open_drafts: int
    reorder_point: int
    lead_time_days: int


def stock_level(session: Session, sku: str) -> StockLevel:
    product = get_product(session, sku)
    return StockLevel(
        sku=product.sku,
        name=product.name,
        on_hand=product.on_hand,
        in_open_drafts=quantity_in_open_drafts(session, product.id),
        reorder_point=product.reorder_point,
        lead_time_days=product.lead_time_days,
    )


@dataclass
class LineAvailability:
    sku: str
    requested: int
    on_hand: int
    shortfall: int
    earliest_restock_date: str | None  # only set when there is a shortfall


@dataclass
class AvailabilityResult:
    fully_available: bool
    lines: list[LineAvailability]

    def to_dict(self) -> dict:
        return asdict(self)


def check_availability(
    session: Session, lines: list[tuple[str, int]], today: date | None = None
) -> AvailabilityResult:
    """Can we ship these quantities from stock on hand right now?"""
    today = today or utcnow().date()
    results: list[LineAvailability] = []
    for sku, qty in lines:
        if qty <= 0:
            raise InvalidRequest(f"Quantity for {sku} must be positive.")
        product = get_product(session, sku)
        shortfall = max(0, qty - product.on_hand)
        restock = (today + timedelta(days=product.lead_time_days)).isoformat() if shortfall else None
        results.append(LineAvailability(product.sku, qty, product.on_hand, shortfall, restock))
    return AvailabilityResult(fully_available=all(r.shortfall == 0 for r in results), lines=results)


# ---------------------------------------------------------------------------
# Sales pace and reorders
# ---------------------------------------------------------------------------


@dataclass
class Velocity:
    sku: str
    name: str
    units_sold: int
    avg_daily_units: float
    on_hand: int
    days_of_cover: float | None  # None when nothing sold in the window
    runs_out_within_horizon: bool
    suggested_reorder_qty: int


def sales_velocity(
    session: Session,
    *,
    lookback_days: int = 30,
    horizon_days: int = 14,
    skus: list[str] | None = None,
    now: datetime | None = None,
) -> list[Velocity]:
    """Average daily sales over the lookback window and how long stock will last."""
    if lookback_days <= 0 or horizon_days <= 0:
        raise InvalidRequest("lookback_days and horizon_days must be positive.")
    now = now or utcnow()
    since = now - timedelta(days=lookback_days)
    products = [get_product(session, s) for s in skus] if skus else list_products(session)

    results: list[Velocity] = []
    for p in products:
        sold = session.exec(
            select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
                StockMovement.product_id == p.id,
                StockMovement.reason == MovementReason.sale,
                StockMovement.created_at >= since,
            )
        ).one()
        units_sold = -int(sold)  # sale movements are negative
        avg = units_sold / lookback_days
        cover = round(p.on_hand / avg, 1) if avg > 0 else None
        runs_out = cover is not None and cover <= horizon_days
        # Enough to cover the horizon plus the supplier lead time, at least the standard reorder qty.
        needed = math.ceil(avg * (horizon_days + p.lead_time_days)) - p.on_hand
        suggested = max(p.reorder_qty, needed) if runs_out else 0
        results.append(Velocity(p.sku, p.name, units_sold, round(avg, 2), p.on_hand, cover, runs_out, suggested))
    return results


def get_reorder(session: Session, proposal_id: int) -> ReorderProposal:
    proposal = session.get(ReorderProposal, proposal_id)
    if proposal is None:
        raise NotFound(f"No reorder proposal {proposal_id}.")
    return proposal


def create_reorder_proposal(
    session: Session,
    *,
    sku: str,
    quantity: int,
    reason: str,
    created_by: str,
    idempotency_key: str | None = None,
) -> tuple[ReorderProposal, bool]:
    """Create a reorder proposal. Returns (proposal, created). Idempotent on the key."""
    if idempotency_key:
        existing = session.exec(
            select(ReorderProposal).where(ReorderProposal.idempotency_key == idempotency_key)
        ).first()
        if existing:
            return existing, False
    if quantity <= 0:
        raise InvalidRequest("Reorder quantity must be positive.")
    product = get_product(session, sku)
    proposal = ReorderProposal(
        product_id=product.id,
        quantity=quantity,
        reason=reason,
        created_by=created_by,
        idempotency_key=idempotency_key,
    )
    session.add(proposal)
    session.flush()
    return proposal, True


def place_reorder(session: Session, proposal_id: int) -> ReorderProposal:
    """Mark a proposal as placed with the supplier. Called only after human approval."""
    proposal = get_reorder(session, proposal_id)
    if proposal.status != ReorderStatus.proposed:
        raise InvalidRequest(f"Reorder {proposal_id} is {proposal.status.value}, not proposed.")
    proposal.status = ReorderStatus.placed
    session.add(proposal)
    return proposal


def reject_reorder(session: Session, proposal_id: int) -> ReorderProposal:
    proposal = get_reorder(session, proposal_id)
    proposal.status = ReorderStatus.rejected
    session.add(proposal)
    return proposal
