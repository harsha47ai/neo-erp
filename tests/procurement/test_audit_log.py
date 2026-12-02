import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from neo_erp.common import audit
from neo_erp.common.actor import Actor, ActorType
from tests.procurement.conftest import AGENT, APPROVER, HUMAN
from tests.procurement.test_purchase_orders import create_po


def test_every_change_is_audited(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    client.post(
        f"/procurement/purchase-orders/{po['id']}/reject",
        json={"reason": "Over budget"},
        headers={**APPROVER, "X-Request-ID": "req-123"},
    )
    entries = client.get(
        f"/audit-log?entity_type=purchase_order&entity_id={po['id']}"
    ).json()
    assert [e["action"] for e in entries] == ["purchase_order.reject", "purchase_order.create"]

    reject, create = entries
    assert reject["actor_id"] == "bob.manager@example.com"
    assert reject["actor_type"] == "human"
    assert reject["reason"] == "Over budget"
    assert reject["request_id"] == "req-123"
    assert reject["outputs"] == {"from_status": "pending_approval", "to_status": "rejected"}

    assert create["actor_type"] == "agent"
    assert create["inputs"]["supplier_id"] == supplier["id"]
    assert create["outputs"]["number"] == po["number"]
    assert create["request_id"]  # generated when the caller sends none

    supplier_entries = client.get("/audit-log?entity_type=supplier").json()
    assert supplier_entries[0]["action"] == "supplier.create"


def test_update_records_before_and_after(client, supplier):
    client.patch(f"/procurement/suppliers/{supplier['id']}", json={"name": "Acme Ltd"}, headers=HUMAN)
    entry = client.get("/audit-log?action=supplier.update").json()[0]
    assert entry["inputs"] == {"name": "Acme Ltd"}
    assert entry["outputs"]["before"]["name"] == "Acme Office Supplies"
    assert entry["outputs"]["after"]["name"] == "Acme Ltd"


def test_failed_change_leaves_no_audit_entry(client, supplier):
    po = create_po(client, supplier)
    client.post(f"/procurement/purchase-orders/{po['id']}/approve", headers=APPROVER)  # 409
    actions = [e["action"] for e in client.get(f"/audit-log?entity_id={po['id']}").json()]
    assert actions == ["purchase_order.create"]


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE platform.audit_log SET reason = 'tampered'",
        "DELETE FROM platform.audit_log",
        "TRUNCATE platform.audit_log",
    ],
)
def test_audit_log_is_append_only(session, sql):
    audit.record(
        session,
        actor=Actor(id="tester", type=ActorType.SYSTEM),
        action="test.event",
        entity_type="test",
        entity_id=1,
    )
    session.flush()
    with pytest.raises(DBAPIError, match="append-only"):
        with session.begin_nested():
            session.execute(text(sql))
    count = session.scalar(text("SELECT count(*) FROM platform.audit_log WHERE action = 'test.event'"))
    assert count == 1
