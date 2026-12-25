"""Signing up: creating a bare account and sending a sign-in link."""

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.deps import get_session
from app.main import app
from app.models import User

NEW_EMAIL = "made-up-new@example.com"


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_a_new_email_gets_an_account_without_consent_and_a_link(client, session, capsys):
    response = client.post("/auth/sign-up", json={"email": NEW_EMAIL, "timezone": "Asia/Kolkata"})

    assert response.status_code == 202
    user = session.scalar(select(User).where(User.email == NEW_EMAIL))
    assert user.timezone == "Asia/Kolkata"
    assert user.consent_at is None  # consent only comes after verifying
    token = re.search(r"#token=(\S+)", capsys.readouterr().out).group(1)
    assert client.post("/auth/verify", json={"token": token}).status_code == 200


def test_an_existing_email_only_gets_a_link_and_the_same_answer(client, session, capsys):
    body = {"email": NEW_EMAIL, "timezone": "Asia/Kolkata"}
    first = client.post("/auth/sign-up", json=body)
    capsys.readouterr()

    again = client.post("/auth/sign-up", json={**body, "timezone": "America/New_York"})

    assert (again.status_code, again.json()) == (first.status_code, first.json())
    assert _users_with(session, NEW_EMAIL) == 1
    assert "#token=" in capsys.readouterr().out
    # Signing up again doesn't change the existing account.
    user = session.scalar(select(User).where(User.email == NEW_EMAIL))
    assert user.timezone == "Asia/Kolkata"


def test_the_email_is_tidied(client, session):
    client.post("/auth/sign-up", json={"email": "  Made-Up-NEW@Example.com ", "timezone": "Asia/Kolkata"})

    assert _users_with(session, NEW_EMAIL) == 1


def test_an_unknown_timezone_is_refused_and_no_account_is_made(client, session, capsys):
    response = client.post("/auth/sign-up", json={"email": NEW_EMAIL, "timezone": "Mars/Base"})

    assert response.status_code == 422
    assert _users_with(session, NEW_EMAIL) == 0
    assert capsys.readouterr().out == ""


def _users_with(session, email) -> int:
    return session.scalar(select(func.count()).select_from(User).where(User.email == email))
