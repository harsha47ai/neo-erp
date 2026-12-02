import pytest

from neo_erp.config import get_settings
from neo_erp.platform import identity
from neo_erp.platform.models import User
from neo_erp.platform.security import hash_password

HUMAN = {"X-Actor-Id": "alice@example.com"}
PASSWORD = "correct horse"


@pytest.fixture
def users(session):
    identity.ensure_default_roles(session)
    for email, roles in [("admin@example.com", ["admin"]), ("buyer@example.com", ["buyer"]),
                         ("viewer@example.com", ["viewer"])]:
        session.add(User(email=email, name=email, roles=roles, password_hash=hash_password(PASSWORD)))
    session.flush()


@pytest.fixture
def token_mode(monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_mode", "token")


def bearer(client, email):
    r = client.post("/platform/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_partner_crud_in_headers_mode(client):
    r = client.post("/platform/partners", headers=HUMAN, json={
        "code": "acme", "name": "Acme", "is_customer": True, "country": "us", "credit_limit": "1000.50",
    })
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["code"] == "ACME" and p["country"] == "US" and p["credit_limit"] == "1000.50"

    assert client.post("/platform/partners", headers=HUMAN, json={"code": "ACME", "name": "Again", "is_customer": True}).status_code == 409
    assert client.post("/platform/partners", headers=HUMAN, json={"code": "NOROLE", "name": "x"}).status_code == 422

    r = client.patch(f"/platform/partners/{p['id']}", headers=HUMAN, json={"is_supplier": True})
    assert r.json()["is_supplier"] is True
    r = client.patch(f"/platform/partners/{p['id']}", headers=HUMAN, json={"is_customer": False, "is_supplier": False})
    assert r.status_code == 409

    suppliers = client.get("/platform/partners?role=supplier", headers=HUMAN).json()
    assert [s["code"] for s in suppliers] == ["ACME"]
    audit = client.get(f"/audit-log?entity_type=partner&entity_id={p['id']}").json()
    assert {e["action"] for e in audit} == {"partner.create", "partner.update"}


def test_login_me_and_logout(client, users):
    headers = bearer(client, "buyer@example.com")
    me = client.get("/platform/me", headers=headers).json()
    assert me["email"] == "buyer@example.com" and "procurement.purchase_order:write" in me["permissions"]
    assert client.post("/platform/auth/logout", headers=headers).status_code == 204
    assert client.get("/platform/me", headers=headers).status_code == 401


def test_wrong_password_is_401_without_saying_which_part(client, users):
    r = client.post("/platform/auth/login", json={"email": "nobody@example.com", "password": "x"})
    assert r.status_code == 401
    r2 = client.post("/platform/auth/login", json={"email": "buyer@example.com", "password": "x"})
    assert r2.status_code == 401 and r.json() == r2.json()


def test_token_mode_requires_sign_in(client, users, token_mode):
    assert client.get("/platform/partners", headers=HUMAN).status_code == 401
    assert client.get("/audit-log").status_code == 401
    assert client.get("/platform/partners", headers=bearer(client, "viewer@example.com")).status_code == 200


def test_token_mode_checks_permissions(client, users, token_mode):
    viewer, buyer, admin = (bearer(client, f"{u}@example.com") for u in ("viewer", "buyer", "admin"))
    body = {"code": "NEWCO", "name": "New Co", "is_supplier": True}
    assert client.post("/platform/partners", headers=viewer, json=body).status_code == 403
    r = client.post("/platform/partners", headers=buyer, json=body)
    assert r.status_code == 201
    # The audit log records the signed-in user, not a header.
    [entry] = client.get(f"/audit-log?entity_type=partner&entity_id={r.json()['id']}", headers=viewer).json()
    assert entry["actor_id"] == "buyer@example.com"

    assert client.get("/platform/users", headers=buyer).status_code == 403
    new_user = {"email": "new@example.com", "name": "New", "password": "long enough", "roles": ["viewer"]}
    assert client.post("/platform/users", headers=buyer, json=new_user).status_code == 403
    assert client.post("/platform/users", headers=admin, json=new_user).status_code == 201
    assert "new@example.com" in [u["email"] for u in client.get("/platform/users", headers=admin).json()]


def test_seed_is_repeatable(session):
    from sqlalchemy import func, select

    from neo_erp.platform.models import Partner
    from neo_erp.platform.seed import seed

    seed(session)
    seed(session)
    assert session.scalar(select(func.count()).select_from(User).where(User.email == "admin@neo.example")) == 1
    assert session.scalar(select(func.count()).select_from(Partner).where(Partner.code == "ACME")) == 1
