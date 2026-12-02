"""The service functions are the Python API that agent tools and the approval queue will call."""

from decimal import Decimal

import pytest

from neo_erp.common.actor import Actor, ActorType
from neo_erp.common.errors import Forbidden
from neo_erp.procurement import service
from neo_erp.procurement.schemas import PurchaseOrderCreate, PurchaseOrderLineIn, SupplierCreate

PERSON = Actor(id="alice@example.com", type=ActorType.HUMAN)
AGENT = Actor(id="po-drafting-agent", type=ActorType.AGENT)


def test_service_functions_without_http(session):
    s = service.create_supplier(session, SupplierCreate(code="NW", name="Northwind"), PERSON)
    assert service.get_supplier(session, s.id).code == "NW"
    assert [x.code for x in service.list_suppliers(session, search="north")] == ["NW"]

    po = service.create_purchase_order_draft(
        session,
        PurchaseOrderCreate(
            supplier_id=s.id,
            lines=[PurchaseOrderLineIn(description="Widget", quantity=Decimal("1.5"), unit_price=Decimal("2.33"))],
        ),
        AGENT,
    )
    assert po.status == "pending_approval"
    assert po.total_amount == Decimal("3.50")  # 1.5 x 2.33 = 3.495, rounded half up

    with pytest.raises(Forbidden):
        service.approve_purchase_order(session, po.id, AGENT)
    assert service.approve_purchase_order(session, po.id, PERSON).status == "approved"


def test_seed_runs_twice(engine, monkeypatch, session):
    """The seed script is idempotent."""
    from neo_erp.procurement import seed

    class _Maker:
        def __call__(self):
            return session

    monkeypatch.setattr(seed, "get_sessionmaker", lambda: _Maker())
    monkeypatch.setattr(session, "close", lambda: None)
    seed.run()
    seed.run()
    assert len(service.list_suppliers(session)) == 4
    assert len(service.list_purchase_orders(session)) == 3
