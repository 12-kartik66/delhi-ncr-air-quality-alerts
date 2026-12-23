"""Alembic entry point: tells Alembic which database to change."""

from logging.config import fileConfig

from alembic import context

from aqi.config import get_settings
from aqi.db import get_engine

if context.config.config_file_name:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

if context.is_offline_mode():
    # `alembic upgrade head --sql` prints the SQL without connecting.
    context.configure(
        url=get_settings().database_url.get_secret_value(),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    with get_engine().connect() as connection:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()
