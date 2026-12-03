"""The append-only audit log.

Every change made by a person or an agent is written here in the same
transaction as the change itself. The table is append-only: a database
trigger (see the first migration) rejects UPDATE, DELETE and TRUNCATE.
"""

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import BigInteger, DateTime, Index, String, Text, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from neo_erp.common.actor import Actor
from neo_erp.common.db import Base
from neo_erp.common.request_context import request_id_var


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_entity", "entity_type", "entity_id"), {"schema": "platform"})

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    actor_id: Mapped[str] = mapped_column(String(200), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(20), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(100), nullable=False)
    inputs: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    outputs: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    reason: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(String(100))


def _jsonable(value: Any) -> Any:
    """Turn Pydantic models, decimals, dates and enums into plain JSON values."""
    if isinstance(value, BaseModel):
        return _jsonable(value.model_dump(mode="json"))
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, UUID):
        return str(value)
    return value


def record(
    session: Session,
    *,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: str | int,
    inputs: Any = None,
    outputs: Any = None,
    reason: str | None = None,
    request_id: str | None = None,
) -> AuditLog:
    """Add an audit entry to the session. It is saved when the caller commits.

    `action` is a dotted name such as "purchase_order.approve".
    `inputs` is what the actor asked for; `outputs` is what the system did.
    `request_id` defaults to the id of the current API request, if any.
    """
    entry = AuditLog(
        actor_id=actor.id,
        actor_type=actor.type.value,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        inputs=_jsonable(inputs),
        outputs=_jsonable(outputs),
        reason=reason,
        request_id=request_id if request_id is not None else request_id_var.get(),
    )
    session.add(entry)
    return entry


def list_entries(
    session: Session,
    *,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    actor_id: str | None = None,
    actor_type: str | None = None,
    action: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[AuditLog]:
    """Read audit entries, newest first, with optional filters."""
    stmt = select(AuditLog)
    if entity_type is not None:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        stmt = stmt.where(AuditLog.entity_id == str(entity_id))
    if actor_id is not None:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if actor_type is not None:
        stmt = stmt.where(AuditLog.actor_type == actor_type)
    if action is not None:
        stmt = stmt.where(AuditLog.action == action)
    stmt = stmt.order_by(AuditLog.id.desc()).limit(limit).offset(offset)
    return list(session.scalars(stmt))
