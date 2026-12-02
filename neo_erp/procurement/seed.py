"""Load fictional sample data: a few suppliers and purchase orders.

Run with:  python -m neo_erp.procurement.seed
Safe to run more than once: suppliers that already exist (by code) are skipped,
and purchase orders are only created when the database has none.
All companies and people here are made up.
"""

from decimal import Decimal

from sqlalchemy import select

from neo_erp.common.actor import Actor, ActorType
from neo_erp.common.db import get_sessionmaker
from neo_erp.procurement import service
from neo_erp.procurement.models import PurchaseOrder
from neo_erp.procurement.schemas import PurchaseOrderCreate, PurchaseOrderLineIn, SupplierCreate

SEED_ACTOR = Actor(id="seed-script", type=ActorType.SYSTEM)
BUYER = Actor(id="priya.buyer@example.com", type=ActorType.HUMAN)
APPROVER = Actor(id="sam.manager@example.com", type=ActorType.HUMAN)
AGENT = Actor(id="po-drafting-agent", type=ActorType.AGENT)

SUPPLIERS = [
    SupplierCreate(code="ACME-OFFICE", name="Acme Office Supplies", email="orders@acme-office.example",
                   country="US", currency="USD", payment_terms_days=30),
    SupplierCreate(code="NORTHWIND-IT", name="Northwind IT Hardware", email="sales@northwind-it.example",
                   country="GB", currency="GBP", payment_terms_days=45),
    SupplierCreate(code="BLUEPEAK-PKG", name="Bluepeak Packaging", email="hello@bluepeak.example",
                   country="DE", currency="EUR", payment_terms_days=30),
    SupplierCreate(code="SUNRISE-CLEAN", name="Sunrise Cleaning Services", email="team@sunrise-clean.example",
                   country="IN", currency="INR", payment_terms_days=15),
]


def run() -> None:
    session = get_sessionmaker()()
    try:
        suppliers = {}
        for data in SUPPLIERS:
            existing = service.get_supplier_by_code(session, data.code)
            # The seed script stands in for a person setting up master data.
            suppliers[data.code] = existing or service.create_supplier(session, data, SEED_ACTOR)

        if session.scalar(select(PurchaseOrder.id).limit(1)) is None:
            # 1. A person's draft, still being worked on.
            service.create_purchase_order_draft(session, PurchaseOrderCreate(
                supplier_id=suppliers["ACME-OFFICE"].id,
                notes="Monthly stationery restock",
                lines=[
                    PurchaseOrderLineIn(item_code="PAPER-A4", description="A4 copy paper, box of 5 reams",
                                        quantity=Decimal("20"), unit_price=Decimal("24.50")),
                    PurchaseOrderLineIn(item_code="PEN-BLUE", description="Blue ballpoint pens, pack of 50",
                                        quantity=Decimal("4"), unit_price=Decimal("12.00")),
                ],
            ), BUYER)

            # 2. An agent's draft, waiting for a person to approve.
            service.create_purchase_order_draft(session, PurchaseOrderCreate(
                supplier_id=suppliers["BLUEPEAK-PKG"].id,
                notes="Drafted by agent: packaging stock forecast to run out next week",
                lines=[
                    PurchaseOrderLineIn(item_code="BOX-M", description="Medium shipping boxes",
                                        quantity=Decimal("500"), unit_price=Decimal("0.85")),
                ],
            ), AGENT)

            # 3. A submitted and approved order.
            po = service.create_purchase_order_draft(session, PurchaseOrderCreate(
                supplier_id=suppliers["NORTHWIND-IT"].id,
                notes="Laptops for new starters",
                lines=[
                    PurchaseOrderLineIn(item_code="LAPTOP-14", description="14-inch business laptop",
                                        quantity=Decimal("3"), unit_price=Decimal("899.00")),
                ],
            ), BUYER)
            service.submit_purchase_order(session, po.id, BUYER)
            service.approve_purchase_order(session, po.id, APPROVER, "Within quarterly IT budget")

        session.commit()
        print(f"Seeded {len(suppliers)} suppliers and sample purchase orders.")
    finally:
        session.close()


if __name__ == "__main__":
    run()
