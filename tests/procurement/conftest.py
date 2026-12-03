"""Procurement tests run against PostgreSQL (the audit trigger needs one); see tests/postgres.py."""

import pytest

from tests.postgres import client, engine, session  # noqa: F401

HUMAN = {"X-Actor-Id": "alice@example.com", "X-Actor-Type": "human"}
APPROVER = {"X-Actor-Id": "bob.manager@example.com", "X-Actor-Type": "human"}
AGENT = {"X-Actor-Id": "po-drafting-agent", "X-Actor-Type": "agent"}


@pytest.fixture
def supplier(client):
    r = client.post(
        "/procurement/suppliers",
        json={"code": "acme", "name": "Acme Office Supplies", "currency": "usd", "country": "us"},
        headers=HUMAN,
    )
    assert r.status_code == 201, r.text
    return r.json()
