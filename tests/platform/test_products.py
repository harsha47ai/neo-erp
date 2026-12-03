import pytest
from fastapi.testclient import TestClient

from neo_erp.main import create_app
from neo_erp.platform.products import BY_KEY, PRODUCTS, SCHEMAS, parse_selection


def paths(app):
    return set(app.openapi()["paths"])


def test_registry_lists_every_product_in_build_order():
    assert [p.key for p in PRODUCTS] == [
        "inventory", "sales", "procurement", "finance", "crm", "hr", "manufacturing",
    ]
    assert SCHEMAS[0] == "platform"
    assert len(set(SCHEMAS)) == len(SCHEMAS)


def test_products_only_depend_on_products_built_before_them():
    seen = set()
    for p in PRODUCTS:
        assert set(p.depends_on) <= seen, p.key
        seen.add(p.key)


@pytest.mark.parametrize("value, expected", [
    (None, [p.key for p in PRODUCTS]),
    ("all", [p.key for p in PRODUCTS]),
    ("procurement, sales", ["sales", "procurement"]),
    ("SALES", ["sales"]),
])
def test_parse_selection(value, expected):
    assert [p.key for p in parse_selection(value)] == expected


def test_unknown_product_is_refused():
    with pytest.raises(ValueError, match="payroll"):
        parse_selection("sales,payroll")


def test_a_product_container_serves_only_its_own_routes_plus_platform():
    procurement = paths(create_app("procurement"))
    assert "/procurement/purchase-orders" in procurement
    assert "/sales-orders" not in procurement
    for platform_path in ("/health", "/audit-log", "/approval-queue", "/platform/products"):
        assert platform_path in procurement


def test_command_centre_serves_every_available_product():
    every = paths(create_app("all"))
    assert {"/procurement/purchase-orders", "/sales-orders", "/platform/products"} <= every


def test_platform_products_endpoint_says_what_is_served_here():
    with TestClient(create_app("procurement")) as c:
        health = c.get("/health").json()
        listing = {p["key"]: p for p in c.get("/platform/products").json()}
    assert health["products"] == ["procurement"]
    assert listing["procurement"]["served_here"] is True
    assert listing["sales"]["served_here"] is False
    assert listing["finance"]["status"] == BY_KEY["finance"].status == "planned"
