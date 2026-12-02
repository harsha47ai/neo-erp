"""Session factory and the declarative base for the PostgreSQL-backed modules (procurement, audit log).

Their tables are managed by Alembic migrations in migrations/."""

from collections.abc import Iterator

from sqlalchemy import MetaData
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# Predictable constraint names make Alembic migrations stable.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def get_engine() -> Engine:
    """The app's single engine (shared with the sales and inventory tables)."""
    from neo_erp.db import get_engine as app_engine

    return app_engine()


def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request.

    Service functions add changes and audit entries to the session; the API
    layer commits once, so a change and its audit entry land together or not at all.
    """
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()
