from tests.procurement.conftest import AGENT, HUMAN


def test_create_supplier_normalises_codes(supplier):
    assert supplier["code"] == "ACME"
    assert supplier["currency"] == "USD"
    assert supplier["country"] == "US"
    assert supplier["is_active"] is True


def test_duplicate_code_is_rejected(client, supplier):
    r = client.post("/procurement/suppliers", json={"code": "ACME", "name": "Other"}, headers=HUMAN)
    assert r.status_code == 409


def test_actor_header_is_required(client):
    r = client.post("/procurement/suppliers", json={"code": "X1", "name": "X"})
    assert r.status_code == 400


def test_agents_cannot_change_master_data(client, supplier):
    r = client.post("/procurement/suppliers", json={"code": "AGT", "name": "Agent Co"}, headers=AGENT)
    assert r.status_code == 403
    r = client.patch(f"/procurement/suppliers/{supplier['id']}", json={"name": "X"}, headers=AGENT)
    assert r.status_code == 403


def test_update_and_deactivate(client, supplier):
    r = client.patch(
        f"/procurement/suppliers/{supplier['id']}",
        json={"payment_terms_days": 60, "is_active": False},
        headers=HUMAN,
    )
    assert r.status_code == 200
    assert r.json()["payment_terms_days"] == 60
    # Inactive suppliers are hidden by default
    assert client.get("/procurement/suppliers").json() == []
    assert len(client.get("/procurement/suppliers?active_only=false").json()) == 1


def test_search_and_get(client, supplier):
    assert len(client.get("/procurement/suppliers?search=office").json()) == 1
    assert client.get("/procurement/suppliers?search=nothing").json() == []
    assert client.get(f"/procurement/suppliers/{supplier['id']}").json()["name"] == "Acme Office Supplies"
    assert client.get("/procurement/suppliers/999999").status_code == 404
