"""Shared FastAPI dependencies."""

from typing import Annotated

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from neo_erp.common.actor import Actor, ActorType
from neo_erp.common.db import get_session

SessionDep = Annotated[Session, Depends(get_session)]


def get_actor(
    x_actor_id: Annotated[str | None, Header(description="Who is acting, e.g. alice@example.com")] = None,
    x_actor_type: Annotated[ActorType, Header(description="human, agent or system")] = ActorType.HUMAN,
) -> Actor:
    """Read the acting identity from request headers.

    There is no login yet; callers declare who they are. Real authentication
    and role checks arrive with the governance lessons.
    """
    if not x_actor_id:
        raise HTTPException(status_code=400, detail="Missing X-Actor-Id header.")
    return Actor(id=x_actor_id, type=x_actor_type)


ActorDep = Annotated[Actor, Depends(get_actor)]
