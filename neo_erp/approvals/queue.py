"""Opening and closing approval requests.

Called by module services (for example procurement) whenever an item enters
or leaves its "waiting for a person" state, so the queue can never drift from
the item's own status. It imports no module services, to avoid import cycles.
Like every service function, it writes audit entries but never commits.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from neo_erp.approvals.models import ApprovalRequest, ApprovalStatus
from neo_erp.common import audit
from neo_erp.common.actor import Actor


def find_pending(
    session: Session, entity_type: str, entity_id: str | int, *, for_update: bool = False
) -> ApprovalRequest | None:
    stmt = select(ApprovalRequest).where(
        ApprovalRequest.entity_type == entity_type,
        ApprovalRequest.entity_id == str(entity_id),
        ApprovalRequest.status == ApprovalStatus.PENDING.value,
    )
    if for_update:
        stmt = stmt.with_for_update()
    return session.scalar(stmt)


def open_request(
    session: Session, *, entity_type: str, entity_id: str | int, summary: str, actor: Actor
) -> ApprovalRequest:
    """Put an item in the queue. Returns the existing request if one is already open."""
    existing = find_pending(session, entity_type, entity_id)
    if existing is not None:
        return existing
    req = ApprovalRequest(
        entity_type=entity_type,
        entity_id=str(entity_id),
        status=ApprovalStatus.PENDING.value,
        summary=summary,
        requested_by_id=actor.id,
        requested_by_type=actor.type.value,
    )
    session.add(req)
    session.flush()
    audit.record(
        session,
        actor=actor,
        action="approval_request.open",
        entity_type="approval_request",
        entity_id=req.id,
        inputs={"entity_type": entity_type, "entity_id": str(entity_id)},
        outputs={"status": req.status, "summary": summary},
    )
    return req


def close_request(
    session: Session,
    *,
    entity_type: str,
    entity_id: str | int,
    status: ApprovalStatus,
    actor: Actor,
    reason: str | None = None,
) -> ApprovalRequest | None:
    """Record the outcome on the item's open request, if there is one."""
    req = find_pending(session, entity_type, entity_id, for_update=True)
    if req is None:
        return None
    req.status = status.value
    req.decided_by_id = actor.id
    req.decided_by_type = actor.type.value
    req.decided_at = session.scalar(select(func.now()))
    req.decision_reason = reason
    session.flush()
    audit.record(
        session,
        actor=actor,
        action=f"approval_request.{_ACTION[status]}",
        entity_type="approval_request",
        entity_id=req.id,
        inputs={"reason": reason, "edits": req.edits} if (reason or req.edits) else None,
        outputs={
            "status": req.status,
            "entity_type": req.entity_type,
            "entity_id": req.entity_id,
            "edited": req.edits is not None,
        },
        reason=reason,
    )
    return req


_ACTION = {
    ApprovalStatus.APPROVED: "approve",
    ApprovalStatus.REJECTED: "reject",
    ApprovalStatus.WITHDRAWN: "withdraw",
}
