from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

import neo_erp.approvals.models  # noqa: F401  (register models)
import neo_erp.common.audit  # noqa: F401
import neo_erp.platform.models  # noqa: F401
import neo_erp.procurement.models  # noqa: F401
from neo_erp.common.db import Base
from neo_erp.config import get_settings

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

if not config.get_main_option("sqlalchemy.url"):
    config.set_main_option("sqlalchemy.url", get_settings().database_url)

target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):
    # Only tables on Base.metadata are migrated here. The sales and inventory
    # tables (SQLModel) are created by the app on start-up, so leave them alone.
    if type_ == "table" and reflected and compare_to is None:
        return False
    return True


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        include_object=include_object,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=include_object,
            include_schemas=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
