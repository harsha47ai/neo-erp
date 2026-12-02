"""Database engine and session helpers (SQLite by default)."""

from collections.abc import Iterator

from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from neo_erp.config import get_settings

_engine = None


def make_engine(database_url: str):
    if database_url.startswith("sqlite"):
        kwargs: dict = {"connect_args": {"check_same_thread": False}}
        if database_url in ("sqlite://", "sqlite:///:memory:"):
            # One shared connection so an in-memory database survives across sessions.
            kwargs["poolclass"] = StaticPool
        return create_engine(database_url, **kwargs)
    return create_engine(database_url)


def get_engine():
    global _engine
    if _engine is None:
        _engine = make_engine(get_settings().database_url)
    return _engine


def set_engine(engine) -> None:
    """Used by tests to point the app at a throwaway database."""
    global _engine
    _engine = engine


def init_db(engine=None) -> None:
    # Importing models registers the tables on SQLModel.metadata.
    from neo_erp import models  # noqa: F401

    SQLModel.metadata.create_all(engine or get_engine())


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with Session(get_engine()) as session:
        yield session
