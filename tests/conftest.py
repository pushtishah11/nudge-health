"""Shared test setup. pytest loads this file before any test module.

Tests run against their own database, named after the dev database plus
"_test" (nudge_test). It is dropped and rebuilt from the migrations at the
start of every run, so tests always see a fresh schema and never touch the
data in your dev database.
"""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import settings

DEV_URL = make_url(settings.database_url)
TEST_URL = DEV_URL.set(database=f"{DEV_URL.database}_test")

# The app's engine is created the first time app.db is imported, from
# settings.database_url. Swapping the URL here, before that import, points
# the whole app (and Alembic's env.py, which reads the same settings) at the
# test database.
settings.database_url = TEST_URL.render_as_string(hide_password=False)

# Tests must not depend on what's in your .env. They run as development
# (plain http, console emails); tests about production switch it themselves.
settings.environment = "development"
settings.email_backend = "console"

# These imports must come after the swap above (importing app.auth imports app.db).
from app.auth import SESSION_COOKIE, start_session  # noqa: E402
from app.db import engine  # noqa: E402

MIGRATIONS = Path(__file__).parent.parent / "migrations"


@pytest.fixture(scope="session", autouse=True)
def test_database():
    """Drop and recreate the test database, then build it from the migrations."""
    # Guard: this fixture drops a database, so make sure it's the test one.
    assert TEST_URL.database.endswith("_test")

    # CREATE/DROP DATABASE can't run inside a transaction, hence AUTOCOMMIT.
    # We connect to the dev database only to issue these two commands.
    admin = create_engine(DEV_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        name = TEST_URL.database
        connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()

    # Built without alembic.ini, so Alembic leaves pytest's logging alone.
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    command.upgrade(config, "head")

    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def lab_files(tmp_path, monkeypatch):
    """Every test keeps uploaded PDFs in its own empty folder, never the repo's."""
    folder = tmp_path / "lab_files"
    monkeypatch.setattr(settings, "lab_files_dir", folder)
    return folder


@pytest.fixture
def session():
    """A database session whose changes are all thrown away after the test.

    Everything runs inside one transaction that is rolled back at the end.
    In "create_savepoint" mode, a session.commit() inside the test (or inside
    a route under test) only closes a savepoint, so the rollback still undoes it.
    """
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def auth_headers(session):
    """Makes a request come from a user, through a real sign-in session.

    auth_headers(user) starts a session for that user (without going through
    the emailed link, which tests/test_sign_in.py covers) and returns the
    Cookie header a signed-in browser would send.
    """

    def headers_for(user) -> dict[str, str]:
        token = start_session(session, user, datetime.now(UTC))
        session.flush()
        return {"Cookie": f"{SESSION_COOKIE}={token}"}

    return headers_for
