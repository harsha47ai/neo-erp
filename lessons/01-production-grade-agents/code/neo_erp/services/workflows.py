"""Use cases that combine several services: "prepare X for approval".

These are what the agent's write tools call. Each one produces a draft or a
proposal plus a pending approval, and commits them together.
"""

from datetime import date

from sqlmodel import Session

from neo_erp.models import ApprovalKind, Product
from neo_erp.services import approvals, inventory, sales
from neo_erp.services.errors import InsufficientStock


def draft_order_for_approval(
    session: Session,
    *,
    customer_code: str,
    lines: list[tuple[str, int]],
    created_by: str,
    requested_date: date | None = None,
    customer_note: str | None = None,
    idempotency_key: str | None = None,
    run_id: str | None = None,
) -> dict:
    """Draft an order that can be shipped from stock, and ask a person to confirm it."""
    availability = inventory.check_availability(session, lines)
    if not availability.fully_available:
        short = [line for line in availability.to_dict()["lines"] if line["shortfall"] > 0]
        raise InsufficientStock("Some lines cannot be shipped from current stock.", {"short_lines": short})

    order, created = sales.build_draft_order(
        session,
        customer_code=customer_code,
        lines=lines,
        created_by=created_by,
        requested_date=requested_date,
        customer_note=customer_note,
        idempotency_key=idempotency_key,
    )
    order_view = sales.order_to_dict(session, order)
    approval = approvals.request_approval(
        session,
        kind=ApprovalKind.confirm_sales_order,
        record_id=order.id,
        summary=f"Confirm {order_view['reference']} for {order_view['customer']['name']} "
        f"({len(order_view['lines'])} lines, total {order_view['total_cents'] / 100:.2f})",
        requested_by=created_by,
        run_id=run_id,
    )
    session.commit()
    return {"order": order_view, "approval_id": approval.id, "duplicate": not created}


def propose_reorder_for_approval(
    session: Session,
    *,
    sku: str,
    quantity: int,
    reason: str,
    created_by: str,
    idempotency_key: str | None = None,
    run_id: str | None = None,
) -> dict:
    proposal, created = inventory.create_reorder_proposal(
        session,
        sku=sku,
        quantity=quantity,
        reason=reason,
        created_by=created_by,
        idempotency_key=idempotency_key,
    )
    product = session.get(Product, proposal.product_id)
    approval = approvals.request_approval(
        session,
        kind=ApprovalKind.place_reorder,
        record_id=proposal.id,
        summary=f"Reorder {proposal.quantity} x {product.sku} ({product.name}): {reason}",
        requested_by=created_by,
        run_id=run_id,
    )
    session.commit()
    return {
        "proposal": {
            "id": proposal.id,
            "sku": product.sku,
            "quantity": proposal.quantity,
            "status": proposal.status.value,
            "reason": proposal.reason,
        },
        "approval_id": approval.id,
        "duplicate": not created,
    }
