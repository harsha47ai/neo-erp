"""Platform endpoints: products, sign-in, users and roles, the company, and partners."""

from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, Request, status
from sqlalchemy import select

from neo_erp.api.deps import ActorDep, PrincipalDep, SessionDep, require
from neo_erp.config import get_settings
from neo_erp.platform import identity, partners
from neo_erp.platform.models import Company
from neo_erp.platform.products import PRODUCTS
from neo_erp.platform.schemas import (
    CompanyRead,
    LoginIn,
    LoginOut,
    Me,
    PartnerCreate,
    PartnerRead,
    PartnerUpdate,
    RoleRead,
    UserCreate,
    UserRead,
    UserUpdate,
)

router = APIRouter(prefix="/platform", tags=["platform"])

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


@router.get("/products")
def list_products(request: Request):
    """Every product, whether it is built yet, and whether this container serves it."""
    served = set(getattr(request.app.state, "products", ()))
    return [
        {
            "key": p.key,
            "name": p.name,
            "summary": p.summary,
            "schema": p.schema,
            "status": p.status,
            "served_here": p.key in served,
            "depends_on": list(p.depends_on),
        }
        for p in PRODUCTS
    ]


# ---------- Sign-in ----------


@router.post("/auth/login", response_model=LoginOut)
def login(data: LoginIn, session: SessionDep):
    try:
        token, row, user = identity.login(
            session, data.email, data.password, get_settings().token_ttl_hours
        )
    except identity.InvalidCredentials:
        raise HTTPException(status_code=401, detail="Email or password is wrong.") from None
    session.commit()
    me = Me(**UserRead.model_validate(user).model_dump(), permissions=identity.permissions_for(session, user))
    return LoginOut(token=token, expires_at=row.expires_at, user=me)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(session: SessionDep, authorization: Annotated[str | None, Header()] = None):
    if authorization and authorization.lower().startswith("bearer "):
        identity.logout(session, authorization[7:].strip())
        session.commit()


@router.get("/me")
def me(principal: PrincipalDep, session: SessionDep):
    """Who the caller is. In headers mode there is no user record and no permission checks."""
    if principal.user_id is None:
        return {"email": principal.actor.id, "actor_type": principal.actor.type.value,
                "auth_mode": get_settings().auth_mode, "permissions": None}
    user = identity.get_user(session, principal.user_id)
    return Me(**UserRead.model_validate(user).model_dump(), permissions=principal.permissions or [])


# ---------- Users and roles ----------


@router.get("/roles", response_model=list[RoleRead])
def list_roles(session: SessionDep, _=require("platform.role:read")):
    return identity.list_roles(session)


@router.get("/users", response_model=list[UserRead])
def list_users(session: SessionDep, _=require("platform.user:manage")):
    return identity.list_users(session)


@router.post("/users", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(data: UserCreate, session: SessionDep, actor: ActorDep, _=require("platform.user:manage")):
    user = identity.create_user(session, data, actor)
    session.commit()
    return user


@router.patch("/users/{user_id}", response_model=UserRead)
def update_user(user_id: int, data: UserUpdate, session: SessionDep, actor: ActorDep, _=require("platform.user:manage")):
    user = identity.update_user(session, user_id, data, actor)
    session.commit()
    return user


# ---------- Company ----------


@router.get("/company", response_model=CompanyRead | None)
def company(session: SessionDep):
    return session.scalar(select(Company).order_by(Company.id).limit(1))


# ---------- Partners (customers and suppliers) ----------


@router.get("/partners", response_model=list[PartnerRead])
def list_partners(
    session: SessionDep,
    role: Annotated[str | None, Query(pattern="^(customer|supplier)$")] = None,
    search: str | None = None,
    active_only: bool = True,
    limit: Limit = 50,
    offset: Offset = 0,
    _=require("platform.partner:read"),
):
    return partners.list_partners(
        session, role=role, search=search, active_only=active_only, limit=limit, offset=offset
    )


@router.post("/partners", response_model=PartnerRead, status_code=status.HTTP_201_CREATED)
def create_partner(data: PartnerCreate, session: SessionDep, actor: ActorDep, _=require("platform.partner:write")):
    partner = partners.create_partner(session, data, actor)
    session.commit()
    return partner


@router.get("/partners/{partner_id}", response_model=PartnerRead)
def get_partner(partner_id: int, session: SessionDep, _=require("platform.partner:read")):
    return partners.get_partner(session, partner_id)


@router.patch("/partners/{partner_id}", response_model=PartnerRead)
def update_partner(
    partner_id: int, data: PartnerUpdate, session: SessionDep, actor: ActorDep, _=require("platform.partner:write")
):
    partner = partners.update_partner(session, partner_id, data, actor)
    session.commit()
    return partner
