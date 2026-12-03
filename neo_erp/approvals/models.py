"""The approval_request table: one row per item waiting for (or given) a person's decision."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from neo_erp.common.db import Base


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"  # the item was cancelled before anyone decided


class ApprovalRequest(Base):
    __tablename__ = "approval_request"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'withdrawn')", name="status_valid"
        ),
        # At most one open request per item.
        Index(
            "uq_approval_request_one_pending",
            "entity_type",
            "entity_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_approval_request_status", "status"),
        Index("ix_approval_request_requested_by_id", "requested_by_id"),
        {"schema": "platform"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ApprovalStatus.PENDING.value
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)

    requested_by_id: Mapped[str] = mapped_column(String(200), nullable=False)
    requested_by_type: Mapped[str] = mapped_column(String(20), nullable=False)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    decided_by_id: Mapped[str | None] = mapped_column(String(200))
    decided_by_type: Mapped[str | None] = mapped_column(String(20))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    # Changes the decider made before approving (what was asked for), if any.
    edits: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
