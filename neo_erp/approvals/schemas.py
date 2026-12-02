"""Request and response shapes for the approval queue API."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from neo_erp.approvals.models import ApprovalStatus
from neo_erp.procurement.schemas import PurchaseOrderUpdate


class Decision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class DecisionIn(BaseModel):
    """A person's decision on one queue item.

    - approve: optionally with `edits` (the same fields as editing the order),
      which are applied first, so "edit then approve" is one atomic step.
    - reject: `reason` is required, and edits are not allowed.
    """

    decision: Decision
    reason: str | None = Field(default=None, max_length=2000)
    edits: PurchaseOrderUpdate | None = None

    @model_validator(mode="after")
    def _check(self) -> "DecisionIn":
        if self.decision is Decision.REJECT:
            if not (self.reason and self.reason.strip()):
                raise ValueError("A reason is required to reject.")
            if self.edits is not None:
                raise ValueError("Edits can only be sent with an approval.")
        if self.edits is not None and not self.edits.model_fields_set:
            raise ValueError("`edits` is empty; leave it out to approve as drafted.")
        return self


class ApprovalRequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entity_type: str
    entity_id: str
    status: ApprovalStatus
    summary: str
    requested_by_id: str
    requested_by_type: str
    requested_at: datetime
    decided_by_id: str | None
    decided_by_type: str | None
    decided_at: datetime | None
    decision_reason: str | None
    edits: dict[str, Any] | None


class ApprovalRequestDetail(ApprovalRequestRead):
    """A queue item with the current state of the item it is about."""

    item: dict[str, Any] | None
