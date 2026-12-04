"""Procurement through the MCP server: an MCP client can look suppliers up and draft
purchase orders, and every draft waits in the approval queue for a person."""

import json

import anyio
import pytest
from mcp import Client
from sqlalchemy import select
from sqlmodel import Session

from neo_erp.agent import scope
from neo_erp.agent.runner import AgentRunner  # noqa: F401  (registers the agent tables' models)
from neo_erp.approvals.models import ApprovalRequest
from neo_erp.common.actor import Actor
from neo_erp.common.audit import AuditLog
from neo_erp.mcp_server import NeoErpMcp, build_server
from neo_erp.procurement import service
from neo_erp.procurement.models import PurchaseOrder
from neo_erp.procurement.schemas import SupplierCreate, SupplierUpdate

ALICE = Actor(id="alice@example.com")
LINES = [{"description": "A4 copy paper, box of 5 reams", "quantity": 4, "unit_price": "21.50"}]


@pytest.fixture
def factory(engine):
    """Sessions that share one connection; everything is rolled back at the end."""
    connection = engine.connect()
    outer = connection.begin()
    yield lambda: Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
    outer.rollback()
    connection.close()


@pytest.fixture
def suppliers(factory):
    with factory() as s:
        active = service.create_supplier(s, SupplierCreate(code="paper", name="Paper Co", currency="EUR",
                                                           country="DE"), ALICE)
        closed = service.create_supplier(s, SupplierCreate(code="gone", name="Gone Ltd", currency="EUR",
                                                           country="DE"), ALICE)
        service.update_supplier(s, closed.id, SupplierUpdate(is_active=False), ALICE)
        s.commit()
        return {"active": active.id, "inactive": closed.id}


def call(app, *calls):
    async def go():
        async with Client(build_server(app)) as client:
            return [await client.call_tool(name, args) for name, args in calls]

    return anyio.run(go)


def body(result) -> dict:
    return json.loads(result.content[0].text)


def draft(supplier_id, lines=LINES):
    return ("draft_purchase_order", {"supplier_id": supplier_id, "lines": lines, "notes": "Office restock"})


def test_procurement_tools_are_listed_on_postgres(factory):
    async def go():
        async with Client(build_server(NeoErpMcp(factory))) as client:
            return {t.name: t for t in (await client.list_tools()).tools}

    tools = anyio.run(go)
    assert {"search_suppliers", "get_supplier", "list_purchase_orders", "draft_purchase_order"} <= set(tools)
    assert tools["draft_purchase_order"].annotations.destructive_hint is False
    assert not any("approve" in name or "reject" in name for name in tools)


def test_draft_goes_to_the_approval_queue(factory, suppliers):
    app = NeoErpMcp(factory)
    found, drafted, listed = call(app, ("search_suppliers", {"query": "paper"}), draft(suppliers["active"]),
                                  ("list_purchase_orders", {"status": "pending_approval"}))
    assert [s["code"] for s in body(found)["suppliers"]] == ["PAPER"]
    assert not drafted.is_error, drafted.content[0].text
    out = body(drafted)
    po = out["purchase_order"]
    assert po["status"] == "pending_approval"
    assert po["total_amount"] == "86.00" and po["currency"] == "EUR"
    assert po["created_by_id"] == "agent:mcp" and po["created_by_type"] == "agent"
    assert out["approve_in"] == "Neo ERP, Approval queue"
    assert [p["id"] for p in body(listed)["purchase_orders"]] == [po["id"]]

    with factory() as s:
        req = s.get(ApprovalRequest, out["approval_request_id"])
        assert (req.status, req.entity_id, req.requested_by_id) == ("pending", str(po["id"]), "agent:mcp")
        actions = s.scalars(select(AuditLog.action).where(AuditLog.actor_id == "agent:mcp")).all()
        assert "purchase_order.create" in actions and "approval_request.open" in actions


def test_same_draft_twice_in_a_session_is_made_once(factory, suppliers):
    first, second = call(NeoErpMcp(factory), draft(suppliers["active"]), draft(suppliers["active"]))
    assert body(second)["duplicate"] is True
    assert body(first)["purchase_order"]["id"] == body(second)["purchase_order"]["id"]
    with factory() as s:
        assert len(s.scalars(select(PurchaseOrder)).all()) == 1


def test_large_orders_and_inactive_suppliers_are_refused(factory, suppliers):
    big = [{"description": "Forklift", "quantity": 1, "unit_price": "30000.00"}]
    too_big, inactive, missing = call(NeoErpMcp(factory), draft(suppliers["active"], big),
                                      draft(suppliers["inactive"]), ("get_supplier", {"supplier_id": 999999}))
    assert too_big.is_error and "person must raise" in body(too_big)["message"]
    assert inactive.is_error and "inactive" in body(inactive)["message"]
    assert missing.is_error and body(missing)["error"] == "not_found"
    with factory() as s:
        assert s.scalars(select(PurchaseOrder)).all() == []


def test_read_only_session_cannot_draft(factory, suppliers):
    (result,) = call(NeoErpMcp(factory, read_only=True), draft(suppliers["active"]))
    assert result.is_error and body(result)["error"] == "permission_denied"


def test_order_desk_agent_has_no_procurement_permissions():
    assert not scope.ORDER_DESK.permissions & scope.PROCUREMENT_PERMISSIONS
