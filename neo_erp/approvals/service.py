"""The approval queue: list what is waiting for a person, and record their decision.

The queue itself only tracks requests. The actual change (approving, editing
or rejecting a purchase order) is done by the owning module's service, which
also closes the request, so the item and its request always agree. Every step
is written to the audit log in the same transaction. Nothing here commits.
"""

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from neo_erp.approvals.models import ApprovalRequest, ApprovalStatus
from neo_erp.approvals.schemas import Decision, DecisionIn
from neo_erp.common.actor import Actor
from neo_erp.common.errors import Forbidden, InvalidTransition, NotFound
from neo_erp.procurement import service as procurement
from neo_erp.procurement.schemas import PurchaseOrderRead


@dataclass(frozen=True)
class _Handler:
    """How to act on one kind of queue item. New modules register their own."""

    load: Callable[[Session, int], dict | None]
    edit: Callable[[Session, int, object, Actor], object]
    approve: Callable[[Session, int, Actor, str | None], object]
    reject: Callable[[Session, int, Actor, str], object]


def _load_po(session: Session, po_id: int) -> dict | None:
    po = procurement.get_purchase_order(session, po_id)
    return PurchaseOrderRead.model_validate(po).model_dump(mode="json") if po else None


HANDLERS: dict[str, _Handler] = {
    "purchase_order": _Handler(
        load=_load_po,
        edit=procurement.update_purchase_order,
        approve=procurement.approve_purchase_order,
        reject=procurement.reject_purchase_order,
    ),
}


def list_requests(
    session: Session,
    *,
    status: ApprovalStatus | None = ApprovalStatus.PENDING,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    requested_by_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[ApprovalRequest]:
    """Pending items oldest first (first in, first out); decided items newest first."""
    stmt = select(ApprovalRequest)
    if status is not None:
        stmt = stmt.where(ApprovalRequest.status == status.value)
    if entity_type is not None:
        stmt = stmt.where(ApprovalRequest.entity_type == entity_type)
    if entity_id is not None:
        stmt = stmt.where(ApprovalRequest.entity_id == str(entity_id))
    if requested_by_id is not None:
        stmt = stmt.where(ApprovalRequest.requested_by_id == requested_by_id)
    if status is ApprovalStatus.PENDING:
        stmt = stmt.order_by(ApprovalRequest.requested_at, ApprovalRequest.id)
    else:
        stmt = stmt.order_by(ApprovalRequest.id.desc())
    return list(session.scalars(stmt.limit(limit).offset(offset)))


def get_request(session: Session, request_id: int) -> ApprovalRequest | None:
    return session.get(ApprovalRequest, request_id)


def load_item(session: Session, req: ApprovalRequest) -> dict | None:
    handler = HANDLERS.get(req.entity_type)
    return handler.load(session, int(req.entity_id)) if handler else None


def decide(session: Session, request_id: int, data: DecisionIn, actor: Actor) -> ApprovalRequest:
    """Approve (optionally with edits) or reject one pending request.

    Only people may decide. The row is locked, so two people deciding at once
    cannot both succeed: the second sees it is no longer pending.
    """
    if actor.is_agent:
        raise Forbidden("Agents cannot decide approval requests; a person must decide.")
    req = session.scalar(
        select(ApprovalRequest).where(ApprovalRequest.id == request_id).with_for_update()
    )
    if req is None:
        raise NotFound(f"Approval request {request_id} not found.")
    if req.status != ApprovalStatus.PENDING.value:
        raise InvalidTransition(f"Approval request {request_id} is already {req.status}.")
    handler = HANDLERS.get(req.entity_type)
    if handler is None:
        raise InvalidTransition(f"No handler for {req.entity_type} approvals.")
    entity_id = int(req.entity_id)

    if data.decision is Decision.APPROVE:
        if data.edits is not None:
            req.edits = data.edits.model_dump(mode="json", exclude_unset=True)
            session.flush()
            handler.edit(session, entity_id, data.edits, actor)
        handler.approve(session, entity_id, actor, data.reason)
    else:
        handler.reject(session, entity_id, actor, data.reason)

    session.refresh(req)
    return req
