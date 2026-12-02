"""Read-only HTTP API over the audit log. There is deliberately no write, update or delete endpoint."""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict

from neo_erp.api.deps import SessionDep, require
from neo_erp.common import audit

router = APIRouter(prefix="/audit-log", tags=["audit"])


class AuditEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    actor_id: str
    actor_type: str
    action: str
    entity_type: str
    entity_id: str
    inputs: Any
    outputs: Any
    reason: str | None
    request_id: str | None


@router.get("", response_model=list[AuditEntryRead])
def list_audit_entries(
    session: SessionDep,
    entity_type: str | None = None,
    entity_id: str | None = None,
    actor_id: str | None = None,
    actor_type: str | None = None,
    action: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    _=require("platform.audit:read"),
):
    return audit.list_entries(
        session,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_id=actor_id,
        actor_type=actor_type,
        action=action,
        limit=limit,
        offset=offset,
    )
