"""Partners: customers and suppliers in one table. Every change is audited; callers commit."""

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from neo_erp.common import audit
from neo_erp.common.actor import Actor
from neo_erp.common.errors import Conflict, NotFound
from neo_erp.platform.models import Partner
from neo_erp.platform.schemas import PartnerCreate, PartnerRead, PartnerUpdate


def list_partners(
    session: Session,
    *,
    role: str | None = None,
    search: str | None = None,
    active_only: bool = True,
    limit: int = 50,
    offset: int = 0,
) -> list[Partner]:
    stmt = select(Partner)
    if role == "customer":
        stmt = stmt.where(Partner.is_customer)
    elif role == "supplier":
        stmt = stmt.where(Partner.is_supplier)
    if active_only:
        stmt = stmt.where(Partner.is_active)
    if search:
        like = f"%{search}%"
        stmt = stmt.where(or_(Partner.name.ilike(like), Partner.code.ilike(like)))
    return list(session.scalars(stmt.order_by(Partner.name).limit(limit).offset(offset)))


def get_partner(session: Session, partner_id: int) -> Partner:
    partner = session.get(Partner, partner_id)
    if partner is None:
        raise NotFound(f"Partner {partner_id} not found.")
    return partner


def create_partner(session: Session, data: PartnerCreate, actor: Actor) -> Partner:
    if session.scalar(select(Partner.id).where(Partner.code == data.code)):
        raise Conflict(f"A partner with code {data.code} already exists.")
    partner = Partner(**data.model_dump())
    session.add(partner)
    session.flush()
    audit.record(
        session, actor=actor, action="partner.create", entity_type="partner", entity_id=partner.id,
        inputs=data, outputs=PartnerRead.model_validate(partner),
    )
    return partner


def update_partner(session: Session, partner_id: int, data: PartnerUpdate, actor: Actor) -> Partner:
    partner = get_partner(session, partner_id)
    changes = data.model_dump(exclude_unset=True)
    is_customer = changes.get("is_customer", partner.is_customer)
    is_supplier = changes.get("is_supplier", partner.is_supplier)
    if not (is_customer or is_supplier):
        raise Conflict("A partner must be a customer, a supplier, or both.")
    for key, value in changes.items():
        setattr(partner, key, value)
    session.flush()
    audit.record(
        session, actor=actor, action="partner.update", entity_type="partner", entity_id=partner.id,
        inputs=changes,
    )
    return partner
