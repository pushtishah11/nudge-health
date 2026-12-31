"""Checks the real, migrated database: it has exactly the tables the models
describe, and every table of user data is tied to a user.

Needs Postgres running. conftest.py builds the test database from the
migrations, so this checks the migrations themselves, not the dev database.
"""

import pytest
from sqlalchemy import create_engine, inspect

import app.models  # noqa: F401  (registers every table on Base.metadata)
from app.config import settings
from app.db import Base

# Shared by everyone, so they have no user_id. Anything else must have one.
GLOBAL_TABLES = {"users", "packs", "symptoms"}
# Belongs to no one on purpose: requests for sign-in links, counted by
# scrambled network whether or not the email has an account, so linking them
# to a user would say which emails do (app/sign_in_limit.py). Deleted after
# an hour.
NOBODYS_TABLES = {"link_requests"}


@pytest.fixture(scope="module")
def database():
    engine = create_engine(settings.database_url)
    yield inspect(engine)
    engine.dispose()


def test_database_has_exactly_the_model_tables(database):
    # alembic_version is Alembic's own bookkeeping table, not one of ours.
    tables = set(database.get_table_names()) - {"alembic_version"}

    # Equal, not just "contains": a model without a migration fails here,
    # and so does a leftover table that no model describes.
    assert tables == set(Base.metadata.tables)


def test_every_table_except_global_ones_belongs_to_a_user(database):
    user_tables = set(Base.metadata.tables) - GLOBAL_TABLES - NOBODYS_TABLES

    # A table fails if it has no user_id, or if its user_id doesn't point at
    # users with ON DELETE CASCADE (deleting a user must delete their data).
    failing = sorted(
        table for table in user_tables if not _user_id_cascades(database, table)
    )

    assert failing == []


def _user_id_cascades(database, table: str) -> bool:
    return any(
        fk["constrained_columns"] == ["user_id"]
        and fk["referred_table"] == "users"
        and fk["options"].get("ondelete") == "CASCADE"
        for fk in database.get_foreign_keys(table)
    )
