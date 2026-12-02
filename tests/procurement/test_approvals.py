"""The approval queue: agents propose, people approve, edit or reject, and it is all audited."""

from tests.procurement.conftest import AGENT, APPROVER, HUMAN
from tests.procurement.test_purchase_orders import create_po


def queue(client, **params):
    r = client.get("/approval-queue", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def request_for(client, po):
    items = queue(client, entity_type="purchase_order", entity_id=str(po["id"]), any="true")
    assert len(items) == 1, items
    return items[0]


def decide(client, req_id, body, headers=APPROVER):
    return client.post(f"/approval-queue/{req_id}/decision", json=body, headers=headers)


def audit_actions(client, entity_type, entity_id):
    r = client.get("/audit-log", params={"entity_type": entity_type, "entity_id": str(entity_id)})
    return [e["action"] for e in reversed(r.json())]


def test_agent_draft_joins_the_queue(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    req = request_for(client, po)
    assert req["status"] == "pending"
    assert req["requested_by_id"] == "po-drafting-agent"
    assert req["requested_by_type"] == "agent"
    assert req["summary"] == f"{po['number']} to Acme Office Supplies (ACME): 2 lines, USD 57.40"
    assert req in queue(client)  # default view: pending items

    detail = client.get(f"/approval-queue/{req['id']}").json()
    assert detail["item"]["number"] == po["number"]
    assert audit_actions(client, "approval_request", req["id"]) == ["approval_request.open"]


def test_human_draft_joins_only_when_submitted(client, supplier):
    po = create_po(client, supplier)
    assert queue(client, entity_id=str(po["id"])) == []
    client.post(f"/procurement/purchase-orders/{po['id']}/submit", headers=HUMAN)
    assert request_for(client, po)["requested_by_id"] == "alice@example.com"


def test_queue_is_oldest_first(client, supplier):
    first = create_po(client, supplier, headers=AGENT)
    second = create_po(client, supplier, headers=AGENT)
    ids = [int(r["entity_id"]) for r in queue(client)]
    assert ids.index(first["id"]) < ids.index(second["id"])


def test_approve(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    req = request_for(client, po)
    r = decide(client, req["id"], {"decision": "approve", "reason": "Within budget"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "approved"
    assert body["decided_by_id"] == "bob.manager@example.com"
    assert body["decision_reason"] == "Within budget"
    assert body["decided_at"] is not None
    assert body["edits"] is None
    assert body["item"]["status"] == "approved"
    assert queue(client, entity_id=str(po["id"])) == []

    assert audit_actions(client, "purchase_order", po["id"]) == [
        "purchase_order.create",
        "purchase_order.approve",
    ]
    assert audit_actions(client, "approval_request", req["id"]) == [
        "approval_request.open",
        "approval_request.approve",
    ]


def test_edit_then_approve_is_one_step(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    req = request_for(client, po)
    edits = {"lines": [{"description": "A4 paper", "quantity": "5", "unit_price": "4.99"}]}
    r = decide(client, req["id"], {"decision": "approve", "edits": edits})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "approved"
    assert body["edits"]["lines"][0]["quantity"] == "5"
    assert body["item"]["total_amount"] == "24.95"
    assert body["item"]["status"] == "approved"

    actions = audit_actions(client, "purchase_order", po["id"])
    assert actions == ["purchase_order.create", "purchase_order.update", "purchase_order.approve"]
    entries = client.get(
        "/audit-log", params={"entity_type": "purchase_order", "entity_id": str(po["id"])}
    ).json()
    update = next(e for e in entries if e["action"] == "purchase_order.update")
    assert update["actor_id"] == "bob.manager@example.com"  # the person, not the agent
    assert update["outputs"]["before"]["total_amount"] == "57.40"
    assert update["outputs"]["after"]["total_amount"] == "24.95"
    closing = client.get(
        "/audit-log", params={"entity_type": "approval_request", "entity_id": str(req["id"])}
    ).json()[0]
    assert closing["outputs"]["edited"] is True


def test_reject_needs_a_reason(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    req = request_for(client, po)
    assert decide(client, req["id"], {"decision": "reject"}).status_code == 422
    assert decide(client, req["id"], {"decision": "reject", "reason": " "}).status_code == 422
    r = decide(client, req["id"], {"decision": "reject", "reason": "Wrong supplier"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "rejected"
    assert r.json()["item"]["status"] == "rejected"
    entry = client.get(
        "/audit-log", params={"entity_type": "approval_request", "entity_id": str(req["id"])}
    ).json()[0]
    assert entry["action"] == "approval_request.reject"
    assert entry["reason"] == "Wrong supplier"


def test_reject_cannot_carry_edits(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    req = request_for(client, po)
    body = {"decision": "reject", "reason": "no", "edits": {"notes": "x"}}
    assert decide(client, req["id"], body).status_code == 422


def test_agents_cannot_decide(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    req = request_for(client, po)
    assert decide(client, req["id"], {"decision": "approve"}, headers=AGENT).status_code == 403
    assert request_for(client, po)["status"] == "pending"


def test_cannot_decide_twice(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    req = request_for(client, po)
    assert decide(client, req["id"], {"decision": "approve"}).status_code == 200
    r = decide(client, req["id"], {"decision": "reject", "reason": "changed my mind"})
    assert r.status_code == 409


def test_withdrawn_request_cannot_be_decided(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    req = request_for(client, po)
    # Cancel the order behind the queue's back, then try to edit and approve it.
    client.post(
        f"/procurement/purchase-orders/{po['id']}/cancel", json={"reason": "dup"}, headers=HUMAN
    )
    assert request_for(client, po)["status"] == "withdrawn"
    r = decide(client, req["id"], {"decision": "approve", "edits": {"notes": "x"}})
    assert r.status_code == 409


def test_direct_po_endpoints_keep_queue_in_step(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    r = client.post(f"/procurement/purchase-orders/{po['id']}/approve", headers=APPROVER)
    assert r.status_code == 200
    req = request_for(client, po)
    assert req["status"] == "approved"
    assert req["decided_by_id"] == "bob.manager@example.com"


def test_editing_a_pending_order_refreshes_the_summary(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    client.patch(
        f"/procurement/purchase-orders/{po['id']}",
        json={"lines": [{"description": "Pens", "quantity": "1", "unit_price": "2.50"}]},
        headers=HUMAN,
    )
    assert request_for(client, po)["summary"].endswith("1 line, USD 2.50")


def test_agent_can_see_outcomes_of_its_proposals(client, supplier):
    a = create_po(client, supplier, headers=AGENT)
    b = create_po(client, supplier, headers=AGENT)
    decide(client, request_for(client, a)["id"], {"decision": "approve"})
    decide(client, request_for(client, b)["id"], {"decision": "reject", "reason": "Too much"})
    mine = queue(client, requested_by_id="po-drafting-agent", any="true")
    outcomes = {int(r["entity_id"]): (r["status"], r["decision_reason"]) for r in mine}
    assert outcomes[a["id"]] == ("approved", None)
    assert outcomes[b["id"]] == ("rejected", "Too much")


def test_unknown_request(client):
    assert client.get("/approval-queue/999999").status_code == 404
    assert decide(client, 999999, {"decision": "approve"}).status_code == 404
