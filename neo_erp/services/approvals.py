"""Approvals: the only path from an agent's draft to a real business action.

Agents can *request* approval. Only a person can *decide*, through the
/approvals endpoints. The agent's tool registry has no access to `decide`.
"""

from sqlmodel import Session, col, select

from neo_erp.models import (
    AgentStep,
    Approval,
    ApprovalKind,
    ApprovalStatus,
    StepKind,
    utcnow,
)
from neo_erp.services import inventory, sales
from neo_erp.services.errors import BusinessError, NotAllowed, NotFound


def request_approval(
    session: Session,
    *,
    kind: ApprovalKind,
    record_id: int,
    summary: str,
    requested_by: str,
    run_id: str | None = None,
) -> Approval:
    """Create a pending approval, or return the pending one that already exists."""
    existing = session.exec(
        select(Approval).where(
            Approval.kind == kind,
            Approval.record_id == record_id,
            Approval.status == ApprovalStatus.pending,
        )
    ).first()
    if existing:
        return existing
    approval = Approval(kind=kind, record_id=record_id, summary=summary, requested_by=requested_by, run_id=run_id)
    session.add(approval)
    session.flush()
    return approval


def list_approvals(session: Session, status: ApprovalStatus | None = None) -> list[Approval]:
    stmt = select(Approval).order_by(col(Approval.id).desc())
    if status:
        stmt = stmt.where(Approval.status == status)
    return list(session.exec(stmt))


def get_approval(session: Session, approval_id: int) -> Approval:
    approval = session.get(Approval, approval_id)
    if approval is None:
        raise NotFound(f"No approval {approval_id}.")
    return approval


def decide(session: Session, approval_id: int, *, approve: bool, decided_by: str, note: str | None = None) -> Approval:
    """Approve (and carry out) or reject a pending request. People only."""
    if not decided_by or decided_by.lower().startswith("agent:"):
        # Separation of duties: an agent identity can never approve anything.
        raise NotAllowed("Approvals must be decided by a person, not an agent.")

    approval = get_approval(session, approval_id)
    if approval.status != ApprovalStatus.pending:
        raise NotAllowed(f"Approval {approval_id} is already {approval.status.value}.")

    try:
        if approve:
            if approval.kind == ApprovalKind.confirm_sales_order:
                sales.confirm_order(session, approval.record_id)
            elif approval.kind == ApprovalKind.place_reorder:
                inventory.place_reorder(session, approval.record_id)
            approval.status = ApprovalStatus.approved
        else:
            if approval.kind == ApprovalKind.confirm_sales_order:
                sales.cancel_order(session, approval.record_id)
            elif approval.kind == ApprovalKind.place_reorder:
                inventory.reject_reorder(session, approval.record_id)
            approval.status = ApprovalStatus.rejected
    except BusinessError:
        # Nothing half-done: undo and leave the approval pending for another try.
        session.rollback()
        raise

    approval.decided_by = decided_by
    approval.decided_at = utcnow()
    approval.decision_note = note
    session.add(approval)

    if approval.run_id:
        _record_on_run(session, approval)
    session.commit()
    session.refresh(approval)
    return approval


def _record_on_run(session: Session, approval: Approval) -> None:
    """Add the human decision to the agent run's audit trail."""
    last = session.exec(
        select(AgentStep).where(AgentStep.run_id == approval.run_id).order_by(col(AgentStep.seq).desc())
    ).first()
    session.add(
        AgentStep(
            run_id=approval.run_id,
            seq=(last.seq + 1) if last else 1,
            kind=StepKind.approval,
            name=approval.kind.value,
            input={"approval_id": approval.id, "record_id": approval.record_id},
            output={
                "decision": approval.status.value,
                "decided_by": approval.decided_by,
                "note": approval.decision_note,
            },
        )
    )
