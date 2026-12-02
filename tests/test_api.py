"""HTTP API tests, including a full agent run in mock mode and a human approval."""

ORDER_REQUEST = (
    "Customer Acme wants 30 units of SKU-1001 and 10 of SKU-2002 by Friday "
    "- can we fulfil it? draft the order"
)


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_products_stock_and_orders(client):
    r = client.post("/products", json={"sku": "SKU-7007", "name": "Picnic blanket", "unit_price_cents": 3499})
    assert r.status_code == 201
    r = client.post("/products/SKU-7007/stock-adjustments", json={"quantity": 20, "reason": "receipt"})
    assert r.json()["on_hand"] == 20

    r = client.post("/sales-orders", json={"customer_code": "BLUEJAY", "lines": [{"sku": "SKU-7007", "quantity": 25}]})
    order_id = r.json()["id"]
    r = client.post(f"/sales-orders/{order_id}/confirm")
    assert r.status_code == 409 and r.json()["error"] == "insufficient_stock"

    client.post("/products/SKU-7007/stock-adjustments", json={"quantity": 10, "reason": "receipt"})
    r = client.post(f"/sales-orders/{order_id}/confirm")
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    assert client.get("/products/SKU-7007/stock").json()["on_hand"] == 5


def test_validation_errors(client):
    assert client.post("/products/SKU-1001/stock-adjustments", json={"quantity": -500}).status_code == 400
    assert client.post("/agent/runs", json={"request": "", "requested_by": "user:x"}).status_code == 422


def test_agent_run_then_human_approval(client):
    r = client.post("/agent/runs", json={"request": ORDER_REQUEST, "requested_by": "user:priya"})
    assert r.status_code == 201
    run = r.json()
    assert run["status"] == "completed"
    assert run["report"]["outcome"] == "drafted_for_approval"
    approval_id = run["report"]["approval_ids"][0]
    assert [s["name"] for s in run["steps"] if s["kind"] == "tool_call"] == [
        "find_customer",
        "check_availability",
        "draft_sales_order",
    ]

    # An agent identity cannot approve.
    r = client.post(f"/approvals/{approval_id}/approve", json={"decided_by": "agent:order-desk"})
    assert r.status_code == 403

    # A person can.
    r = client.post(f"/approvals/{approval_id}/approve", json={"decided_by": "user:sam", "note": "OK to ship"})
    assert r.json()["status"] == "approved"
    assert client.get("/products/SKU-1001/stock").json()["on_hand"] == 90

    # The decision is part of the run's audit trail.
    steps = client.get(f"/agent/runs/{run['id']}").json()["steps"]
    assert steps[-1]["kind"] == "approval" and steps[-1]["output"]["decided_by"] == "user:sam"


def test_idempotency_key_header(client):
    body = {"request": ORDER_REQUEST, "requested_by": "user:priya"}
    a = client.post("/agent/runs", json=body, headers={"Idempotency-Key": "abc"}).json()
    b = client.post("/agent/runs", json=body, headers={"Idempotency-Key": "abc"}).json()
    assert a["id"] == b["id"]
    assert len(client.get("/sales-orders").json()) == 1


def test_front_end_is_served(client):
    home = client.get("/", follow_redirects=False)
    assert home.status_code in (302, 307) and home.headers["location"] == "/ui/"
    page = client.get("/ui/")
    assert page.status_code == 200 and "Ask the order desk" in page.text
    assert client.get("/ui/app.js").status_code == 200
