"""Migrations: a fresh database upgrades to head, matches the models, and downgrades cleanly.

Uses its own database (neo_erp_migrations) so it never disturbs the shared test database.
"""

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

import neo_erp.approvals.models  # noqa: F401
import neo_erp.common.audit  # noqa: F401
import neo_erp.platform.models  # noqa: F401
import neo_erp.procurement.models  # noqa: F401
from neo_erp.common.db import Base
from neo_erp.platform.products import SCHEMAS
from tests.postgres import TEST_DATABASE_URL, alembic_config, reset_database

DB_NAME = "neo_erp_migrations"


@pytest.fixture(scope="module")
def url():
    admin = create_engine(TEST_DATABASE_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": DB_NAME})
        if not exists:
            conn.execute(text(f"CREATE DATABASE {DB_NAME}"))
    admin.dispose()
    url = make_url(TEST_DATABASE_URL).set(database=DB_NAME).render_as_string(hide_password=False)
    engine = create_engine(url)
    reset_database(engine)
    engine.dispose()
    return url


def test_upgrade_creates_every_product_schema(url):
    command.upgrade(alembic_config(url), "head")
    engine = create_engine(url)
    try:
        assert set(SCHEMAS) <= set(inspect(engine).get_schema_names())
        assert set(inspect(engine).get_table_names(schema="platform")) >= {
            "audit_log", "approval_request", "outbox_event", "document_sequence",
        }
    finally:
        engine.dispose()


def test_models_match_the_migrated_database(url):
    command.upgrade(alembic_config(url), "head")
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            ctx = MigrationContext.configure(
                conn, opts={"include_schemas": True, "include_object": _only_ours}
            )
            assert compare_metadata(ctx, Base.metadata) == []
    finally:
        engine.dispose()


def test_downgrade_to_base_and_back(url):
    cfg = alembic_config(url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    engine = create_engine(url)
    try:
        assert "platform" not in inspect(engine).get_schema_names()
    finally:
        engine.dispose()
    command.upgrade(cfg, "head")


def _only_ours(obj, name, type_, reflected, compare_to):
    if type_ == "table" and reflected and compare_to is None:
        return False
    return True
