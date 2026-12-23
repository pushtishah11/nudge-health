"""Runs migrations. Alembic calls this for `alembic upgrade`, `revision`, etc."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from app.config import settings
from app.db import Base

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name)

# Alembic compares this against the real database to autogenerate migrations.
# Once models exist, they must be imported (via app.models) before this line runs.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Write the SQL out instead of running it (`alembic upgrade head --sql`)."""
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Connect to the database and run the migrations for real."""
    engine = create_engine(settings.database_url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
