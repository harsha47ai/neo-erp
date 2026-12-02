"""HTTP API for the approval queue. Thin: validate input, call the service, commit.

People work through `GET /approval-queue` and decide with `POST /approval-queue/{id}/decision`.
Agents learn the outcome of what they proposed with
`GET /approval-queue?requested_by_id=<agent>&status=approved` (or by entity).
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from neo_erp.api.deps import ActorDep, SessionDep
from neo_erp.approvals import service
from neo_erp.approvals.models import ApprovalStatus
from neo_erp.approvals.schemas import ApprovalRequestDetail, ApprovalRequestRead, DecisionIn

router = APIRouter(prefix="/approval-queue", tags=["approvals"])


def _detail(session, req) -> ApprovalRequestDetail:
    base = ApprovalRequestRead.model_validate(req).model_dump()
    return ApprovalRequestDetail(**base, item=service.load_item(session, req))


@router.get("", response_model=list[ApprovalRequestRead])
def list_approvals(
    session: SessionDep,
    status: Annotated[
        ApprovalStatus | None, Query(description="Defaults to pending")
    ] = ApprovalStatus.PENDING,
    any_status: Annotated[bool, Query(alias="any", description="true lists every status")] = False,
    entity_type: str | None = None,
    entity_id: str | None = None,
    requested_by_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return service.list_requests(
        session,
        status=None if any_status else status,
        entity_type=entity_type,
        entity_id=entity_id,
        requested_by_id=requested_by_id,
        limit=limit,
        offset=offset,
    )


@router.get("/{request_id}", response_model=ApprovalRequestDetail)
def get_approval(request_id: int, session: SessionDep):
    req = service.get_request(session, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail=f"Approval request {request_id} not found.")
    return _detail(session, req)


@router.post("/{request_id}/decision", response_model=ApprovalRequestDetail)
def decide(request_id: int, data: DecisionIn, session: SessionDep, actor: ActorDep):
    req = service.decide(session, request_id, data, actor)
    session.commit()
    return _detail(session, req)
