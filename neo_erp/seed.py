"""Load sample data: fictional customers, products and 30 days of sales history.

    python -m neo_erp.seed          # add sample data if the database is empty
    python -m neo_erp.seed --reset  # wipe and reload
"""

import sys
from datetime import timedelta

from sqlmodel import Session, SQLModel, select

from neo_erp.db import get_engine, init_db
from neo_erp.models import Customer, MovementReason, Product, StockMovement, utcnow

CUSTOMERS = [
    ("ACME", "Acme Retail Ltd"),
    ("BLUEJAY", "Bluejay Stores"),
    ("NORTHLINE", "Northline Supplies"),
]

# sku, name, price (cents), on hand today, units sold per day, reorder point, reorder qty, lead time (days)
PRODUCTS = [
    ("SKU-1001", "Steel water bottle 750 ml", 1299, 120, 4, 40, 100, 7),
    ("SKU-2002", "Insulated lunch box", 1899, 25, 2, 20, 60, 10),
    ("SKU-3003", "Bamboo cutlery set", 799, 300, 3, 50, 100, 14),
    ("SKU-4004", "Reusable coffee cup", 999, 18, 3, 30, 90, 5),
    ("SKU-5005", "Glass food container set", 2499, 60, 1, 15, 30, 21),
]

HISTORY_DAYS = 30


def seed(session: Session) -> bool:
    if session.exec(select(Product)).first():
        return False
    for code, name in CUSTOMERS:
        session.add(Customer(code=code, name=name))

    now = utcnow()
    for sku, name, price, on_hand, per_day, rop, rqty, lead in PRODUCTS:
        product = Product(sku=sku, name=name, unit_price_cents=price, on_hand=on_hand,
                          reorder_point=rop, reorder_qty=rqty, lead_time_days=lead)
        session.add(product)
        session.flush()
        # Opening receipt, then one sale movement per day so the sales pace is realistic.
        session.add(StockMovement(product_id=product.id, quantity=on_hand + per_day * HISTORY_DAYS,
                                  reason=MovementReason.receipt, reference="OPENING",
                                  created_at=now - timedelta(days=HISTORY_DAYS + 1)))
        for day in range(HISTORY_DAYS, 0, -1):
            session.add(StockMovement(product_id=product.id, quantity=-per_day, reason=MovementReason.sale,
                                      reference="HISTORY", created_at=now - timedelta(days=day) + timedelta(hours=1)))
    session.commit()
    return True


def main() -> None:
    engine = get_engine()
    if "--reset" in sys.argv:
        SQLModel.metadata.drop_all(engine)
    init_db(engine)
    with Session(engine) as session:
        print("Seeded sample data." if seed(session) else "Database already has data; nothing to do.")


if __name__ == "__main__":
    main()
