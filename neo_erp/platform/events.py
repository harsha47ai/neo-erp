"""The event outbox: how one product tells others that something happened.

A product calls `emit()` inside its own transaction. Handlers in other
products register with `@handles("sales.order_confirmed")`. The event worker
(`python -m neo_erp.platform.worker`) calls `dispatch_pending()`, which runs
each handler in a savepoint and marks the event processed. A handler that
fails leaves the event pending with the error recorded, and it is retried
up to `MAX_ATTEMPTS` times.

Handlers must be idempotent: an event can be delivered more than once if
the worker stops between running a handler and committing.
"""

import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from neo_erp.common.audit import _jsonable
from neo_erp.platform.models import OutboxEvent

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5

Handler = Callable[[Session, OutboxEvent], None]
_handlers: dict[str, list[Handler]] = defaultdict(list)


def emit(session: Session, event_type: str, payload: dict[str, Any]) -> OutboxEvent:
    """Record an event in the caller's transaction. The caller commits."""
    if "." not in event_type:
        raise ValueError("event_type must look like '<product>.<what_happened>'")
    source = event_type.split(".", 1)[0]
    event = OutboxEvent(event_type=event_type, source=source, payload=_jsonable(payload))
    session.add(event)
    session.flush()
    return event


def handles(event_type: str) -> Callable[[Handler], Handler]:
    """Register a handler for an event type."""

    def register(fn: Handler) -> Handler:
        if fn not in _handlers[event_type]:
            _handlers[event_type].append(fn)
        return fn

    return register


def handlers_for(event_type: str) -> list[Handler]:
    return list(_handlers.get(event_type, []))


def clear_handlers() -> None:
    """Tests only."""
    _handlers.clear()


def dispatch_pending(session: Session, limit: int = 100) -> int:
    """Hand pending events to their handlers. Returns how many were processed.

    Rows are locked with SKIP LOCKED, so several workers can run at once
    without handling the same event twice. The caller commits.
    """
    events = session.scalars(
        select(OutboxEvent)
        .where(OutboxEvent.processed_at.is_(None), OutboxEvent.attempts < MAX_ATTEMPTS)
        .order_by(OutboxEvent.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    processed = 0
    for event in events:
        try:
            with session.begin_nested():
                for handler in handlers_for(event.event_type):
                    handler(session, event)
        except Exception as exc:  # noqa: BLE001 - any handler error is recorded, not raised
            event.attempts += 1
            event.last_error = f"{type(exc).__name__}: {exc}"[:2000]
            log.warning("event %s (%s) failed: %s", event.id, event.event_type, event.last_error)
            continue
        event.attempts += 1
        event.processed_at = func.now()
        processed += 1
    session.flush()
    return processed
