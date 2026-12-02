"""Shared fixtures for tests that run against a real PostgreSQL database.

Use them from a test folder's conftest.py:

    from tests.postgres import client, engine, session  # noqa: F401


Set NEO_TEST_DATABASE_URL, or the default below is used. The database is
migrated to the latest version once, and each test runs inside a transaction
that is rolled back afterwards, so tests never see each other's data.
"""

import os

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

TEST_DATABASE_URL = os.environ.get(
    "NEO_TEST_DATABASE_URL", "postgresql+psycopg://neo:neo@localhost:5432/neo_erp_test"
)

from neo_erp.common.db import get_session
from neo_erp.db import init_db, set_engine
from neo_erp.main import app
from neo_erp.platform.products import SCHEMAS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def alembic_config(url: str = TEST_DATABASE_URL) -> Config:
    cfg = Config(os.path.join(ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(ROOT, "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def reset_database(engine) -> None:
    """Drop every product schema and the public schema."""
    with engine.begin() as conn:
        conn.execute(text(f"DROP SCHEMA IF EXISTS {', '.join(SCHEMAS)} CASCADE"))
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))


@pytest.fixture(scope="session")
def engine():
    engine = create_engine(TEST_DATABASE_URL)
    reset_database(engine)
    command.upgrade(alembic_config(), "head")
    init_db(engine)  # the sales and inventory tables, which the app creates on start-up
    set_engine(engine)
    yield engine
    set_engine(None)
    engine.dispose()


@pytest.fixture
def session(engine):
    """A session whose commits are only savepoints; everything is rolled back at the end."""
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
    yield session
    session.close()
    outer.rollback()
    connection.close()


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
