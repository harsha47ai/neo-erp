import pytest
from sqlalchemy import select

from neo_erp.platform import events
from neo_erp.platform.events import MAX_ATTEMPTS, dispatch_pending, emit, handles
from neo_erp.platform.models import OutboxEvent


@pytest.fixture(autouse=True)
def no_handlers():
    events.clear_handlers()
    yield
    events.clear_handlers()


def pending(session):
    return session.scalars(select(OutboxEvent).where(OutboxEvent.processed_at.is_(None))).all()


def test_emit_records_event_with_source_and_json_payload(session):
    from decimal import Decimal

    event = emit(session, "sales.order_confirmed", {"order_id": 7, "total": Decimal("12.50")})
    assert event.id is not None
    assert event.source == "sales"
    assert event.payload == {"order_id": 7, "total": "12.50"}
    assert event.processed_at is None


def test_event_type_must_name_its_product(session):
    with pytest.raises(ValueError):
        emit(session, "order_confirmed", {})


def test_dispatch_runs_handlers_and_marks_processed(session):
    seen = []

    @handles("sales.order_confirmed")
    def reserve(s, event):
        seen.append(event.payload["order_id"])

    emit(session, "sales.order_confirmed", {"order_id": 1})
    emit(session, "sales.order_confirmed", {"order_id": 2})
    emit(session, "crm.lead_created", {"lead_id": 3})  # no handler: still processed

    assert dispatch_pending(session) == 3
    assert seen == [1, 2]
    assert pending(session) == []


def test_failing_handler_leaves_event_pending_and_rolls_back_its_work(session):
    @handles("sales.order_confirmed")
    def broken(s, event):
        emit(s, "inventory.reserved", {"order_id": event.payload["order_id"]})  # undone by the savepoint
        raise RuntimeError("warehouse offline")

    emit(session, "sales.order_confirmed", {"order_id": 9})
    assert dispatch_pending(session) == 0

    [event] = pending(session)
    assert event.event_type == "sales.order_confirmed"
    assert event.attempts == 1
    assert "warehouse offline" in event.last_error


def test_event_is_given_up_after_max_attempts(session):
    @handles("sales.order_confirmed")
    def broken(s, event):
        raise RuntimeError("nope")

    emit(session, "sales.order_confirmed", {"order_id": 1})
    for _ in range(MAX_ATTEMPTS + 2):
        dispatch_pending(session)
    [event] = pending(session)
    assert event.attempts == MAX_ATTEMPTS


def test_handler_registered_twice_runs_once(session):
    calls = []

    def h(s, event):
        calls.append(event.id)

    handles("hr.employee_hired")(h)
    handles("hr.employee_hired")(h)
    emit(session, "hr.employee_hired", {})
    dispatch_pending(session)
    assert len(calls) == 1
