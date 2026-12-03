"""The product registry: every Neo ERP product, its schema and its API routers.

One codebase serves every product. A container serves the products listed in
NEO_ERP_PRODUCTS ("all" by default, which is the Command Centre). Products
that are planned but not built yet are listed with status "planned".
"""

import importlib
from dataclasses import dataclass, field

from fastapi import APIRouter


@dataclass(frozen=True)
class Product:
    key: str
    name: str
    schema: str
    summary: str
    # Dotted paths of modules that define a `router`, imported only when the product is served.
    router_modules: tuple[str, ...] = ()
    # Dotted paths of modules that register event handlers with @handles(...).
    event_modules: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = field(default=())

    @property
    def status(self) -> str:
        return "available" if self.router_modules else "planned"

    def routers(self) -> list[APIRouter]:
        return [importlib.import_module(m).router for m in self.router_modules]


# Build order. Each product only depends on products above it.
PRODUCTS: tuple[Product, ...] = (
    Product(
        key="inventory",
        name="Inventory",
        schema="inventory",
        summary="Items, warehouses, stock moves, reservations and reorder rules.",
    ),
    Product(
        key="sales",
        name="Sales",
        schema="sales",
        summary="Customers, quotations, sales orders and deliveries, with the order desk agent.",
        router_modules=("neo_erp.api.erp",),
        depends_on=("inventory",),
    ),
    Product(
        key="procurement",
        name="Procurement",
        schema="procurement",
        summary="Suppliers, purchase orders and their approval life cycle.",
        router_modules=("neo_erp.procurement.api",),
        depends_on=("inventory",),
    ),
    Product(
        key="finance",
        name="Finance and Accounting",
        schema="finance",
        summary="Chart of accounts, journals, invoices, payments and financial reports.",
        depends_on=("sales", "procurement"),
    ),
    Product(
        key="crm",
        name="CRM",
        schema="crm",
        summary="Leads, opportunities, pipeline stages and activities.",
        depends_on=("sales",),
    ),
    Product(
        key="hr",
        name="HR",
        schema="hr",
        summary="Employees, departments, leave, attendance and expense claims.",
        depends_on=("finance",),
    ),
    Product(
        key="manufacturing",
        name="Manufacturing",
        schema="manufacturing",
        summary="Bills of materials, work centres and work orders.",
        depends_on=("inventory", "finance"),
    ),
)

BY_KEY: dict[str, Product] = {p.key: p for p in PRODUCTS}

# Routers every container serves: health, audit log, approval queue and the agent desk.
PLATFORM_ROUTER_MODULES: tuple[str, ...] = (
    "neo_erp.api.agent",
    "neo_erp.api.audit",
    "neo_erp.approvals.api",
    "neo_erp.platform.api",
)

# Every schema the database holds, platform first.
SCHEMAS: tuple[str, ...] = ("platform", *(p.schema for p in PRODUCTS))


def parse_selection(value: str | None) -> list[Product]:
    """Turn NEO_ERP_PRODUCTS ("all", or "sales,procurement") into products, in build order."""
    if value is None or value.strip().lower() in ("", "all"):
        return list(PRODUCTS)
    keys = [k.strip().lower() for k in value.split(",") if k.strip()]
    unknown = sorted(set(keys) - BY_KEY.keys())
    if unknown:
        raise ValueError(f"unknown product(s) in NEO_ERP_PRODUCTS: {', '.join(unknown)}")
    return [p for p in PRODUCTS if p.key in keys]


def load_event_handlers(products: list[Product] | None = None) -> None:
    """Import the modules that register event handlers, so the worker can deliver events."""
    for product in products or PRODUCTS:
        for module in product.event_modules:
            importlib.import_module(module)
