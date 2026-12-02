from tests.procurement.conftest import AGENT, APPROVER, HUMAN

LINES = [
    {"item_code": "PAPER", "description": "A4 paper", "quantity": "10", "unit_price": "4.99"},
    {"description": "Pens", "quantity": "3", "unit_price": "2.50"},
]


def create_po(client, supplier, headers=HUMAN, **extra):
    r = client.post(
        "/procurement/purchase-orders",
        json={"supplier_id": supplier["id"], "lines": LINES, **extra},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_human_creates_draft_with_totals(client, supplier):
    po = create_po(client, supplier)
    assert po["status"] == "draft"
    assert po["number"].startswith("PO-")
    assert po["currency"] == "USD"  # from the supplier
    assert po["total_amount"] == "57.40"
    assert [line["line_no"] for line in po["lines"]] == [1, 2]
    assert po["created_by_type"] == "human"


def test_agent_draft_goes_to_pending_approval(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    assert po["status"] == "pending_approval"
    assert po["created_by_id"] == "po-drafting-agent"


def test_full_approval_flow(client, supplier):
    po = create_po(client, supplier)
    r = client.post(f"/procurement/purchase-orders/{po['id']}/submit", headers=HUMAN)
    assert r.json()["status"] == "pending_approval"
    r = client.post(
        f"/procurement/purchase-orders/{po['id']}/approve", json={"reason": "OK"}, headers=APPROVER
    )
    assert r.status_code == 200
    assert r.json()["status"] == "approved"
    # Approved orders are locked
    r = client.patch(f"/procurement/purchase-orders/{po['id']}", json={"notes": "x"}, headers=HUMAN)
    assert r.status_code == 409


def test_agents_cannot_approve_or_reject(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    r = client.post(f"/procurement/purchase-orders/{po['id']}/approve", headers=AGENT)
    assert r.status_code == 403
    r = client.post(
        f"/procurement/purchase-orders/{po['id']}/reject", json={"reason": "no"}, headers=AGENT
    )
    assert r.status_code == 403


def test_reject_needs_reason(client, supplier):
    po = create_po(client, supplier, headers=AGENT)
    r = client.post(f"/procurement/purchase-orders/{po['id']}/reject", json={}, headers=APPROVER)
    assert r.status_code == 422
    r = client.post(
        f"/procurement/purchase-orders/{po['id']}/reject",
        json={"reason": "Wrong supplier"},
        headers=APPROVER,
    )
    assert r.json()["status"] == "rejected"


def test_invalid_transitions(client, supplier):
    po = create_po(client, supplier)
    # Cannot approve a draft that has not been submitted
    r = client.post(f"/procurement/purchase-orders/{po['id']}/approve", headers=APPROVER)
    assert r.status_code == 409
    client.post(f"/procurement/purchase-orders/{po['id']}/cancel", json={"reason": "dup"}, headers=HUMAN)
    r = client.post(f"/procurement/purchase-orders/{po['id']}/submit", headers=HUMAN)
    assert r.status_code == 409


def test_edit_replaces_lines_and_recalculates(client, supplier):
    po = create_po(client, supplier, headers=AGENT)  # pending_approval is editable
    r = client.patch(
        f"/procurement/purchase-orders/{po['id']}",
        json={"lines": [{"description": "Paper", "quantity": "2", "unit_price": "5"}], "notes": "fewer"},
        headers=APPROVER,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_amount"] == "10.00"
    assert len(body["lines"]) == 1 and body["lines"][0]["line_no"] == 1
    assert body["notes"] == "fewer"


def test_validation(client, supplier):
    r = client.post(
        "/procurement/purchase-orders",
        json={"supplier_id": supplier["id"], "lines": []},
        headers=HUMAN,
    )
    assert r.status_code == 422
    bad = [{"description": "x", "quantity": "0", "unit_price": "1"}]
    r = client.post(
        "/procurement/purchase-orders",
        json={"supplier_id": supplier["id"], "lines": bad},
        headers=HUMAN,
    )
    assert r.status_code == 422
    r = client.post(
        "/procurement/purchase-orders", json={"supplier_id": 999999, "lines": LINES}, headers=HUMAN
    )
    assert r.status_code == 404


def test_inactive_supplier_blocks_new_orders(client, supplier):
    client.patch(f"/procurement/suppliers/{supplier['id']}", json={"is_active": False}, headers=HUMAN)
    r = client.post(
        "/procurement/purchase-orders",
        json={"supplier_id": supplier["id"], "lines": LINES},
        headers=HUMAN,
    )
    assert r.status_code == 409


def test_list_filters(client, supplier):
    create_po(client, supplier)
    create_po(client, supplier, headers=AGENT)
    pending = client.get("/procurement/purchase-orders?status=pending_approval").json()
    assert len(pending) == 1 and pending[0]["created_by_type"] == "agent"
    assert len(client.get(f"/procurement/purchase-orders?supplier_id={supplier['id']}").json()) == 2
