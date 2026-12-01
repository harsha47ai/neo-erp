"""Business rules in the service layer. No AI involved."""

from datetime import date

import pytest

from neo_erp.models import ApprovalKind, ApprovalStatus, MovementReason, OrderStatus, ReorderStatus
from neo_erp.services import approvals, inventory, sales, workflows
from neo_erp.services.errors import InsufficientStock, InvalidRequest, NotAllowed, NotFound

# ----------------------------------------------------------------- stock


def test_adjust_stock_adds_and_removes(session):
    assert inventory.adjust_stock(session, sku="SKU-1001", quantity=10, reason=MovementReason.receipt).on_hand == 130
    assert inventory.adjust_stock(session, sku="SKU-1001", quantity=-5).on_hand == 125


def test_stock_cannot_go_negative(session):
    with pytest.raises(InvalidRequest):
        inventory.adjust_stock(session, sku="SKU-4004", quantity=-19)
    assert inventory.get_product(session, "SKU-4004").on_hand == 18


def test_sales_cannot_be_entered_as_manual_adjustments(session):
    with pytest.raises(InvalidRequest):
        inventory.adjust_stock(session, sku="SKU-1001", quantity=-1, reason=MovementReason.sale)


def test_check_availability_reports_shortfall_and_restock_date(session):
    result = inventory.check_availability(session, [("SKU-1001", 30), ("SKU-4004", 50)], today=date(2026, 1, 5))
    assert not result.fully_available
    ok, short = result.lines
    assert ok.shortfall == 0 and ok.earliest_restock_date is None
    assert short.shortfall == 32
    assert short.earliest_restock_date == "2026-01-10"  # 5-day lead time


def test_sales_velocity_flags_products_running_out(session):
    rows = {r.sku: r for r in inventory.sales_velocity(session, horizon_days=14)}
    assert rows["SKU-1001"].avg_daily_units == 4.0
    assert rows["SKU-1001"].runs_out_within_horizon is False
    assert rows["SKU-2002"].days_of_cover == 12.5 and rows["SKU-2002"].runs_out_within_horizon
    assert rows["SKU-4004"].runs_out_within_horizon
    assert rows["SKU-4004"].suggested_reorder_qty == 90  # at least the standard reorder quantity


def test_unknown_product(session):
    with pytest.raises(NotFound):
        inventory.get_product(session, "SKU-9999")


# ----------------------------------------------------------------- orders


def _draft(session, lines, **kw):
    return sales.create_draft_order(session, customer_code="ACME", lines=lines, created_by="user:test", **kw)


def test_confirm_takes_stock_out_and_records_movements(session):
    order = _draft(session, [("SKU-1001", 30), ("SKU-2002", 10)])
    sales.confirm_order(session, order.id)
    session.commit()
    assert order.status == OrderStatus.confirmed
    assert inventory.get_product(session, "SKU-1001").on_hand == 90
    assert inventory.get_product(session, "SKU-2002").on_hand == 15
    latest = inventory.list_movements(session, "SKU-1001")[0]
    assert latest.quantity == -30 and latest.reference == f"SO-{order.id}"


def test_confirm_is_all_or_nothing_when_stock_is_short(session):
    order = _draft(session, [("SKU-1001", 30), ("SKU-4004", 50)])
    with pytest.raises(InsufficientStock) as err:
        sales.confirm_order(session, order.id)
    session.rollback()
    assert err.value.details["shortfalls"][0]["sku"] == "SKU-4004"
    assert inventory.get_product(session, "SKU-1001").on_hand == 120  # untouched
    assert sales.get_order(session, order.id).status == OrderStatus.draft


def test_only_drafts_can_be_confirmed(session):
    order = _draft(session, [("SKU-1001", 1)])
    sales.confirm_order(session, order.id)
    session.commit()
    with pytest.raises(InvalidRequest):
        sales.confirm_order(session, order.id)


def test_order_rejects_duplicate_skus_and_unknown_customer(session):
    with pytest.raises(InvalidRequest):
        _draft(session, [("SKU-1001", 1), ("SKU-1001", 2)])
    with pytest.raises(NotFound):
        sales.create_draft_order(session, customer_code="NOPE", lines=[("SKU-1001", 1)], created_by="user:test")


def test_draft_order_is_idempotent(session):
    a = _draft(session, [("SKU-1001", 1)], idempotency_key="k1")
    b = _draft(session, [("SKU-1001", 1)], idempotency_key="k1")
    assert a.id == b.id


# ----------------------------------------------------------------- approvals


def test_agent_identity_can_never_decide_an_approval(session):
    result = workflows.draft_order_for_approval(
        session, customer_code="ACME", lines=[("SKU-1001", 5)], created_by="agent:order-desk"
    )
    with pytest.raises(NotAllowed):
        approvals.decide(session, result["approval_id"], approve=True, decided_by="agent:order-desk")
    assert sales.get_order(session, result["order"]["id"]).status == OrderStatus.draft


def test_approving_confirms_the_order(session):
    result = workflows.draft_order_for_approval(
        session, customer_code="ACME", lines=[("SKU-1001", 5)], created_by="agent:order-desk"
    )
    approval = approvals.decide(session, result["approval_id"], approve=True, decided_by="user:sam")
    assert approval.status == ApprovalStatus.approved
    assert sales.get_order(session, result["order"]["id"]).status == OrderStatus.confirmed
    assert inventory.get_product(session, "SKU-1001").on_hand == 115


def test_rejecting_cancels_the_draft(session):
    result = workflows.draft_order_for_approval(
        session, customer_code="ACME", lines=[("SKU-1001", 5)], created_by="agent:order-desk"
    )
    approvals.decide(session, result["approval_id"], approve=False, decided_by="user:sam", note="Customer withdrew")
    assert sales.get_order(session, result["order"]["id"]).status == OrderStatus.cancelled


def test_approval_fails_cleanly_if_stock_changed_since_the_draft(session):
    result = workflows.draft_order_for_approval(
        session, customer_code="ACME", lines=[("SKU-4004", 18)], created_by="agent:order-desk"
    )
    inventory.adjust_stock(session, sku="SKU-4004", quantity=-10, reason=MovementReason.adjustment)
    with pytest.raises(InsufficientStock):
        approvals.decide(session, result["approval_id"], approve=True, decided_by="user:sam")
    assert approvals.get_approval(session, result["approval_id"]).status == ApprovalStatus.pending


def test_reorder_needs_approval_to_be_placed(session):
    result = workflows.propose_reorder_for_approval(
        session, sku="SKU-4004", quantity=90, reason="low cover", created_by="agent:order-desk"
    )
    assert inventory.get_reorder(session, result["proposal"]["id"]).status == ReorderStatus.proposed
    approval = approvals.get_approval(session, result["approval_id"])
    assert approval.kind == ApprovalKind.place_reorder
    approvals.decide(session, approval.id, approve=True, decided_by="user:sam")
    assert inventory.get_reorder(session, result["proposal"]["id"]).status == ReorderStatus.placed
