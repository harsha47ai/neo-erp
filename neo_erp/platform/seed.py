"""Sample platform data: the demo company, default roles, demo users and partners.

Safe to run more than once: it only adds what is missing.

    python -m neo_erp.platform.seed

Demo users all get the password in NEO_ERP_DEMO_PASSWORD (default "neo-demo-123").
That is for local use only: change it, or the users, before anyone else can reach the app.
"""

import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from neo_erp.common.actor import SYSTEM_ACTOR
from neo_erp.common.db import get_sessionmaker
from neo_erp.platform import identity
from neo_erp.platform.models import Company, Partner, User
from neo_erp.platform.security import hash_password

DEMO_USERS = [
    ("admin@neo.example", "Ada Admin", ["admin"]),
    ("buyer@neo.example", "Ben Buyer", ["buyer"]),
    ("approver@neo.example", "Ana Approver", ["approver"]),
    ("sales@neo.example", "Sam Sales", ["sales"]),
    ("accounts@neo.example", "Alex Accounts", ["accountant"]),
    ("viewer@neo.example", "Vic Viewer", ["viewer"]),
]

DEMO_PARTNERS = [
    dict(code="ACME", name="Acme Retail", is_customer=True, country="US", credit_limit=50000),
    dict(code="BLUEJAY", name="Bluejay Stores", is_customer=True, country="GB", currency="GBP"),
    dict(code="GLOBEX", name="Globex Components", is_supplier=True, country="DE", currency="EUR"),
    dict(code="INITECH", name="Initech Trading", is_customer=True, is_supplier=True, country="US"),
]


def seed(session: Session) -> None:
    company = session.scalar(select(Company).limit(1))
    if company is None:
        company = Company(code="NEO", name="Neo Demo Company", currency="USD", country="US")
        session.add(company)
        session.flush()

    identity.ensure_default_roles(session)

    password = os.environ.get("NEO_ERP_DEMO_PASSWORD", "neo-demo-123")
    for email, name, roles in DEMO_USERS:
        if identity.get_user_by_email(session, email) is None:
            session.add(User(email=email, name=name, roles=roles, company_id=company.id,
                             password_hash=hash_password(password)))

    existing = set(session.scalars(select(Partner.code)))
    for data in DEMO_PARTNERS:
        if data["code"] not in existing:
            session.add(Partner(company_id=company.id, **data))
    session.flush()


def main() -> None:
    session = get_sessionmaker()()
    try:
        seed(session)
        session.commit()
        print(f"Platform sample data ready (seeded by {SYSTEM_ACTOR.id}).")
    finally:
        session.close()


if __name__ == "__main__":
    main()
