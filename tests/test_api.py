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


def test_agents_screen_lists_tools_and_permissions(client):
    agents = client.get("/agent/agents").json()
    desk = next(a for a in agents if a["name"] == "order-desk")
    tools = {t["name"]: t for t in desk["tools"]}
    assert tools["get_stock"]["access"] == "read_only"
    assert tools["get_stock"]["needs_human_approval"] is False
    assert tools["get_stock"]["input_schema"]["properties"]["sku"]
    assert tools["draft_sales_order"]["access"] == "draft_needs_approval"
    assert tools["draft_sales_order"]["needs_human_approval"] is True
    assert "sales_order:confirm" in {h["permission"] for h in desk["human_only"]}
    assert not set(desk["permissions"]) & {"sales_order:confirm", "reorder:place", "approval:decide"}


def test_model_check_in_mock_mode_says_not_live(client):
    check = client.post("/agent/model-check").json()
    assert check["live"] is False and check["provider"] == "mock"


def test_model_check_live_and_never_leaks_the_key(engine, settings, make_runner):
    from fastapi.testclient import TestClient

    from neo_erp.agent.llm import LLMError, LLMResponse
    from neo_erp.agent.mock_llm import ScriptedLLM
    from neo_erp.api.agent import get_runner
    from neo_erp.main import create_app

    class FakeLive(ScriptedLLM):
        provider = "anthropic"
        model = "claude-test"

    secret = "sk-ant-secret-123"
    settings.anthropic_api_key = secret
    llm = FakeLive([LLMResponse("OK", [], "end_turn", 12, 1), LLMError(f"bad key {secret}")])
    app = create_app()
    runner = make_runner(llm)
    app.dependency_overrides[get_runner] = lambda: runner
    with TestClient(app) as c:
        ok = c.post("/agent/model-check").json()
        assert ok["live"] is True and ok["model"] == "claude-test" and ok["reply"] == "OK"
        assert llm.requests[0].tools == []  # no tools on a health check
        bad = c.post("/agent/model-check")
        assert bad.json()["live"] is False
        assert secret not in bad.text


def test_agents_screen_lists_the_mcp_server(client):
    agents = {a["name"]: a for a in client.get("/agent/agents").json()}
    mcp = agents["mcp"]
    assert mcp["kind"] == "mcp" and mcp["provider"] == "mcp"
    assert mcp["connect"] == "python -m neo_erp.mcp_server"
    # The order desk's tools and permissions, minus the runner's own submit_report. Procurement
    # is added on PostgreSQL only, and these tests use SQLite.
    desk_tools = {t["name"] for t in agents["order-desk"]["tools"]} - {"submit_report"}
    assert {t["name"] for t in mcp["tools"]} == desk_tools
    assert set(agents["order-desk"]["permissions"]) < set(mcp["permissions"])
    assert all(t["needs_human_approval"] == t["access"].startswith("draft") for t in mcp["tools"])
