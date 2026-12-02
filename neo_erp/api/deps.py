"""Shared FastAPI dependencies: database session, who is acting, and permission checks."""

from dataclasses import dataclass, field
from typing import Annotated

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from neo_erp.common.actor import Actor, ActorType
from neo_erp.common.db import get_session
from neo_erp.config import get_settings

SessionDep = Annotated[Session, Depends(get_session)]


@dataclass
class Principal:
    """The actor plus what they may do. `permissions is None` means checks are off (headers mode)."""

    actor: Actor
    user_id: int | None = None
    permissions: list[str] | None = field(default=None)

    def can(self, permission: str) -> bool:
        from neo_erp.platform.security import allows

        return self.permissions is None or allows(self.permissions, permission)


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def get_principal(
    session: SessionDep,
    authorization: Annotated[str | None, Header(description="Bearer <token> from POST /platform/auth/login")] = None,
    x_actor_id: Annotated[str | None, Header(description="Who is acting, e.g. alice@example.com (headers mode)")] = None,
    x_actor_type: Annotated[ActorType, Header(description="human, agent or system (headers mode)")] = ActorType.HUMAN,
) -> Principal:
    """Work out who is calling.

    A bearer token always wins. Without one, headers mode (the default for local
    development) trusts X-Actor-Id; token mode refuses the request.
    """
    from neo_erp.platform import identity

    token = _bearer(authorization)
    if token:
        user = identity.user_for_token(session, token)
        if user is None:
            raise HTTPException(status_code=401, detail="Sign-in expired or not valid. Sign in again.")
        return Principal(
            actor=Actor(id=user.email), user_id=user.id,
            permissions=identity.permissions_for(session, user),
        )
    if get_settings().auth_mode == "token":
        raise HTTPException(status_code=401, detail="Sign in first: POST /platform/auth/login.")
    if not x_actor_id:
        raise HTTPException(status_code=400, detail="Missing X-Actor-Id header.")
    return Principal(actor=Actor(id=x_actor_id, type=x_actor_type))


PrincipalDep = Annotated[Principal, Depends(get_principal)]


def get_actor(principal: PrincipalDep) -> Actor:
    return principal.actor


ActorDep = Annotated[Actor, Depends(get_actor)]


def get_principal_or_anonymous(
    session: SessionDep,
    authorization: Annotated[str | None, Header()] = None,
    x_actor_id: Annotated[str | None, Header()] = None,
    x_actor_type: Annotated[ActorType, Header()] = ActorType.HUMAN,
) -> Principal:
    """Like get_principal, but headers mode lets anonymous callers through (for reads in development)."""
    if not _bearer(authorization) and not x_actor_id and get_settings().auth_mode == "headers":
        return Principal(actor=Actor(id="anonymous"))
    return get_principal(session, authorization, x_actor_id, x_actor_type)


def require(permission: str):
    """Dependency factory: refuse with 403 unless the caller holds `permission`.

    In headers mode nothing is checked. Routes that change data should also take ActorDep
    (or use the returned Principal's actor), which still requires X-Actor-Id.
    """

    def check(principal: Annotated[Principal, Depends(get_principal_or_anonymous)]) -> Principal:
        if not principal.can(permission):
            raise HTTPException(status_code=403, detail=f"You need the permission {permission}.")
        return principal

    return Depends(check)
