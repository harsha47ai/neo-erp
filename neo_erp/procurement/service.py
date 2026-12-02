"""Procurement business rules.

These plain functions are the single way to change procurement data. The HTTP
API calls them, and so will agent tools (MCP) and the approval queue. Each
function that changes data also writes an audit entry, but never commits:
the caller commits once, so the change and its audit entry are saved together.

Purchase order life cycle:

    draft ──submit──> pending_approval ──approve──> approved
      │                    │  └────────reject──> rejected
      └──cancel──┬─────────┘
                 └──> cancelled   (approved orders can also be cancelled)

Orders created by an agent skip `draft` and go straight to `pending_approval`,
because agents propose and people decide. Agents can never approve.
"""

from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from neo_erp.approvals import queue
from neo_erp.approvals.models import ApprovalStatus
from neo_erp.common import audit
from neo_erp.common.actor import Actor
from neo_erp.common.errors import Conflict, Forbidden, InvalidTransition, NotFound
from neo_erp.procurement.models import (
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseOrderStatus,
    Supplier,
    po_number_seq,
)
from neo_erp.procurement.schemas import (
    PurchaseOrderCreate,
    PurchaseOrderLineIn,
    PurchaseOrderRead,
    PurchaseOrderUpdate,
    SupplierCreate,
    SupplierRead,
    SupplierUpdate,
)

S = PurchaseOrderStatus
EDITABLE_STATUSES = {S.DRAFT, S.PENDING_APPROVAL}
CANCELLABLE_STATUSES = {S.DRAFT, S.PENDING_APPROVAL, S.APPROVED}
CENT = Decimal("0.01")


# ---------- Suppliers ----------


def _require_human(actor: Actor, what: str) -> None:
    # Supplier records are master data. Per docs/architecture.md, agents must go
    # through human approval to change them, which the approval queue will add.
    if actor.is_agent:
        raise Forbidden(f"Agents cannot {what} directly; a person must do it or approve it.")


def get_supplier(session: Session, supplier_id: int) -> Supplier | None:
    return session.get(Supplier, supplier_id)


def get_supplier_by_code(session: Session, code: str) -> Supplier | None:
    return session.scalar(select(Supplier).where(Supplier.code == code.upper()))


def list_suppliers(
    session: Session,
    *,
    active_only: bool = True,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Supplier]:
    stmt = select(Supplier)
    if active_only:
        stmt = stmt.where(Supplier.is_active.is_(True))
    if search:
        pattern = f"%{search}%"
        stmt = stmt.where(or_(Supplier.name.ilike(pattern), Supplier.code.ilike(pattern)))
    stmt = stmt.order_by(Supplier.name, Supplier.id).limit(limit).offset(offset)
    return list(session.scalars(stmt))


def create_supplier(session: Session, data: SupplierCreate, actor: Actor) -> Supplier:
    _require_human(actor, "create suppliers")
    if get_supplier_by_code(session, data.code) is not None:
        raise Conflict(f"Supplier code {data.code} already exists.")
    supplier = Supplier(**data.model_dump())
    session.add(supplier)
    try:
        session.flush()
    except IntegrityError as exc:  # race on the unique code
        raise Conflict(f"Supplier code {data.code} already exists.") from exc
    session.refresh(supplier)
    audit.record(
        session,
        actor=actor,
        action="supplier.create",
        entity_type="supplier",
        entity_id=supplier.id,
        inputs=data,
        outputs=SupplierRead.model_validate(supplier),
    )
    return supplier


def update_supplier(
    session: Session, supplier_id: int, data: SupplierUpdate, actor: Actor
) -> Supplier:
    _require_human(actor, "change suppliers")
    supplier = _get_supplier_or_404(session, supplier_id)
    before = SupplierRead.model_validate(supplier).model_dump(mode="json")
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(supplier, field, value)
    session.flush()
    session.refresh(supplier)
    after = SupplierRead.model_validate(supplier).model_dump(mode="json")
    audit.record(
        session,
        actor=actor,
        action="supplier.update",
        entity_type="supplier",
        entity_id=supplier.id,
        inputs=changes,
        outputs={"before": before, "after": after},
    )
    return supplier


def _get_supplier_or_404(session: Session, supplier_id: int) -> Supplier:
    supplier = get_supplier(session, supplier_id)
    if supplier is None:
        raise NotFound(f"Supplier {supplier_id} not found.")
    return supplier


# ---------- Purchase orders ----------


def get_purchase_order(session: Session, po_id: int) -> PurchaseOrder | None:
    return session.scalar(
        select(PurchaseOrder)
        .options(selectinload(PurchaseOrder.lines))
        .where(PurchaseOrder.id == po_id)
    )


def list_purchase_orders(
    session: Session,
    *,
    status: PurchaseOrderStatus | None = None,
    supplier_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[PurchaseOrder]:
    stmt = select(PurchaseOrder).options(selectinload(PurchaseOrder.lines))
    if status is not None:
        stmt = stmt.where(PurchaseOrder.status == status.value)
    if supplier_id is not None:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)
    stmt = stmt.order_by(PurchaseOrder.id.desc()).limit(limit).offset(offset)
    return list(session.scalars(stmt))


def _build_lines(lines: list[PurchaseOrderLineIn]) -> tuple[list[PurchaseOrderLine], Decimal]:
    built: list[PurchaseOrderLine] = []
    total = Decimal("0")
    for i, line in enumerate(lines, start=1):
        line_total = (line.quantity * line.unit_price).quantize(CENT, rounding=ROUND_HALF_UP)
        total += line_total
        built.append(
            PurchaseOrderLine(
                line_no=i,
                item_code=line.item_code,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                line_total=line_total,
            )
        )
    return built, total


def _snapshot(po: PurchaseOrder) -> dict:
    return PurchaseOrderRead.model_validate(po).model_dump(mode="json")


ENTITY = "purchase_order"

# When an order leaves pending_approval, its approval request closes with this outcome.
_QUEUE_OUTCOME = {
    S.APPROVED: ApprovalStatus.APPROVED,
    S.REJECTED: ApprovalStatus.REJECTED,
    S.CANCELLED: ApprovalStatus.WITHDRAWN,
}


def _queue_summary(po: PurchaseOrder) -> str:
    supplier = po.supplier
    n = len(po.lines)
    return (
        f"{po.number} to {supplier.name} ({supplier.code}): "
        f"{n} line{'s' if n != 1 else ''}, {po.currency} {po.total_amount}"
    )


def _open_approval(session: Session, po: PurchaseOrder, actor: Actor) -> None:
    queue.open_request(
        session, entity_type=ENTITY, entity_id=po.id, summary=_queue_summary(po), actor=actor
    )


def create_purchase_order_draft(
    session: Session, data: PurchaseOrderCreate, actor: Actor
) -> PurchaseOrder:
    """Create a new purchase order.

    A person gets a `draft` they can keep editing and then submit. An agent's
    order goes straight to `pending_approval` for a person to decide.
    """
    supplier = _get_supplier_or_404(session, data.supplier_id)
    if not supplier.is_active:
        raise Conflict(f"Supplier {supplier.code} is inactive.")

    number = f"PO-{session.scalar(select(po_number_seq.next_value())):06d}"
    lines, total = _build_lines(data.lines)
    status = S.PENDING_APPROVAL if actor.is_agent else S.DRAFT
    po = PurchaseOrder(
        number=number,
        supplier_id=supplier.id,
        status=status.value,
        currency=data.currency or supplier.currency,
        expected_delivery_date=data.expected_delivery_date,
        notes=data.notes,
        total_amount=total,
        created_by_id=actor.id,
        created_by_type=actor.type.value,
        lines=lines,
    )
    session.add(po)
    session.flush()
    session.refresh(po)
    audit.record(
        session,
        actor=actor,
        action="purchase_order.create",
        entity_type="purchase_order",
        entity_id=po.id,
        inputs=data,
        outputs=_snapshot(po),
    )
    if status is S.PENDING_APPROVAL:
        _open_approval(session, po, actor)
    return po


def update_purchase_order(
    session: Session, po_id: int, data: PurchaseOrderUpdate, actor: Actor
) -> PurchaseOrder:
    """Edit an order that is still a draft or waiting for approval."""
    po = _get_po_or_404(session, po_id)
    if S(po.status) not in EDITABLE_STATUSES:
        raise InvalidTransition(f"{po.number} is {po.status} and can no longer be edited.")
    before = _snapshot(po)
    changes = data.model_dump(exclude_unset=True)
    if "expected_delivery_date" in changes:
        po.expected_delivery_date = data.expected_delivery_date
    if "notes" in changes:
        po.notes = data.notes
    if data.lines is not None:
        po.lines.clear()
        session.flush()  # delete old lines before re-using line numbers
        lines, total = _build_lines(data.lines)
        po.lines.extend(lines)
        po.total_amount = total
    session.flush()
    session.refresh(po)
    audit.record(
        session,
        actor=actor,
        action="purchase_order.update",
        entity_type="purchase_order",
        entity_id=po.id,
        inputs=data.model_dump(mode="json", exclude_unset=True),
        outputs={"before": before, "after": _snapshot(po)},
    )
    if S(po.status) is S.PENDING_APPROVAL:
        pending = queue.find_pending(session, ENTITY, po.id)
        if pending is not None:  # keep the queue's one-line summary in step with the order
            pending.summary = _queue_summary(po)
            session.flush()
    return po


def _transition(
    session: Session,
    po_id: int,
    actor: Actor,
    *,
    action: str,
    allowed_from: set[PurchaseOrderStatus],
    to: PurchaseOrderStatus,
    reason: str | None,
) -> PurchaseOrder:
    po = _get_po_or_404(session, po_id)
    current = S(po.status)
    if current not in allowed_from:
        allowed = ", ".join(sorted(s.value for s in allowed_from))
        raise InvalidTransition(
            f"Cannot {action} {po.number}: it is {current.value} (needs one of: {allowed})."
        )
    po.status = to.value
    session.flush()
    session.refresh(po)
    audit.record(
        session,
        actor=actor,
        action=f"purchase_order.{action}",
        entity_type="purchase_order",
        entity_id=po.id,
        inputs={"reason": reason} if reason else None,
        outputs={"from_status": current.value, "to_status": to.value},
        reason=reason,
    )
    if to is S.PENDING_APPROVAL:
        _open_approval(session, po, actor)
    elif current is S.PENDING_APPROVAL and to in _QUEUE_OUTCOME:
        queue.close_request(
            session, entity_type=ENTITY, entity_id=po.id,
            status=_QUEUE_OUTCOME[to], actor=actor, reason=reason,
        )
    return po


def submit_purchase_order(
    session: Session, po_id: int, actor: Actor, reason: str | None = None
) -> PurchaseOrder:
    return _transition(
        session, po_id, actor, action="submit",
        allowed_from={S.DRAFT}, to=S.PENDING_APPROVAL, reason=reason,
    )


def approve_purchase_order(
    session: Session, po_id: int, actor: Actor, reason: str | None = None
) -> PurchaseOrder:
    if actor.is_agent:
        raise Forbidden("Agents cannot approve purchase orders; a person must decide.")
    return _transition(
        session, po_id, actor, action="approve",
        allowed_from={S.PENDING_APPROVAL}, to=S.APPROVED, reason=reason,
    )


def reject_purchase_order(
    session: Session, po_id: int, actor: Actor, reason: str
) -> PurchaseOrder:
    if actor.is_agent:
        raise Forbidden("Agents cannot reject purchase orders; a person must decide.")
    return _transition(
        session, po_id, actor, action="reject",
        allowed_from={S.PENDING_APPROVAL}, to=S.REJECTED, reason=reason,
    )


def cancel_purchase_order(
    session: Session, po_id: int, actor: Actor, reason: str
) -> PurchaseOrder:
    po = _get_po_or_404(session, po_id)
    if actor.is_agent and S(po.status) is S.APPROVED:
        raise Forbidden("Agents cannot cancel an approved purchase order.")
    return _transition(
        session, po_id, actor, action="cancel",
        allowed_from=CANCELLABLE_STATUSES, to=S.CANCELLED, reason=reason,
    )


def _get_po_or_404(session: Session, po_id: int) -> PurchaseOrder:
    po = get_purchase_order(session, po_id)
    if po is None:
        raise NotFound(f"Purchase order {po_id} not found.")
    return po
