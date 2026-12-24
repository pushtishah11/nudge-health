"""Shared test fixtures. pytest loads this file automatically."""

import pytest
from sqlalchemy.orm import Session

from app.db import engine


@pytest.fixture
def session():
    """A database session whose changes are all thrown away after the test.

    Everything runs inside one transaction that is rolled back at the end,
    so tests can write freely without leaving anything in the database.
    This only works because code under test never commits on its own.
    """
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)

    yield session

    session.close()
    transaction.rollback()
    connection.close()
