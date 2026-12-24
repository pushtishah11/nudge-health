"""Requesting a sign-in link and using it to start a session.

The console email backend prints links, so tests read the token from what was
printed, just as a developer would copy it from the terminal.
"""

import re
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.deps import get_session
from app.auth import SESSION_COOKIE, create_sign_in_token, hash_token
from app.config import settings
from app.main import app
from app.models import AuthSession, SignInToken, User

EMAIL = "made-up@example.com"


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(session):
    user = User(channel="in_app", timezone="Asia/Kolkata", email=EMAIL)
    session.add(user)
    session.flush()
    return user


def test_a_link_signs_you_in_and_sets_a_session_cookie(client, session, user, capsys):
    client.post("/auth/sign-in", json={"email": EMAIL})
    token = _token_from(capsys.readouterr().out)

    response = client.post("/auth/verify", json={"token": token})

    assert response.status_code == 200
    assert response.json()["id"] == str(user.id)
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert "Secure" not in cookie  # plain http is fine on your own machine
    assert _count(session, AuthSession, user) == 1


def test_the_email_is_matched_whatever_its_case_or_spaces(client, user, capsys):
    client.post("/auth/sign-in", json={"email": "  Made-Up@Example.COM "})

    assert _token_from(capsys.readouterr().out)


def test_an_unknown_email_gets_the_same_answer_and_nothing_is_sent(client, session, user, capsys):
    known = client.post("/auth/sign-in", json={"email": EMAIL})
    capsys.readouterr()

    unknown = client.post("/auth/sign-in", json={"email": "nobody@example.com"})

    assert (unknown.status_code, unknown.json()) == (known.status_code, known.json())
    assert capsys.readouterr().out == ""
    assert session.scalar(select(func.count()).select_from(SignInToken)) == 1  # only the known one


def test_after_five_links_in_an_hour_no_more_are_sent(client, user, capsys):
    for _ in range(5):
        client.post("/auth/sign-in", json={"email": EMAIL})
    assert len(re.findall(r"#token=", capsys.readouterr().out)) == 5

    sixth = client.post("/auth/sign-in", json={"email": EMAIL})

    assert sixth.status_code == 202  # same answer, so the limit isn't revealed either
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("email", ["", "not-an-email", "two@@example.com"])
def test_something_that_isnt_an_email_is_refused(client, email):
    assert client.post("/auth/sign-in", json={"email": email}).status_code == 422


def test_a_link_works_only_once(client, user, capsys):
    client.post("/auth/sign-in", json={"email": EMAIL})
    token = _token_from(capsys.readouterr().out)

    assert client.post("/auth/verify", json={"token": token}).status_code == 200
    assert client.post("/auth/verify", json={"token": token}).status_code == 400


def test_an_expired_link_is_refused(client, session, user):
    sixteen_minutes_ago = datetime.now(UTC) - timedelta(minutes=16)
    token = create_sign_in_token(session, user, sixteen_minutes_ago)
    session.flush()

    response = client.post("/auth/verify", json={"token": token})

    assert response.status_code == 400
    assert response.json() == {"detail": "This sign-in link is invalid or has expired"}


def test_a_made_up_link_is_refused(client, user):
    assert client.post("/auth/verify", json={"token": "made-up-token"}).status_code == 400


def test_only_hashes_of_tokens_are_stored(client, session, user, capsys):
    client.post("/auth/sign-in", json={"email": EMAIL})
    link_token = _token_from(capsys.readouterr().out)
    session_token = client.post("/auth/verify", json={"token": link_token}).cookies[SESSION_COOKIE]

    stored = set(session.scalars(select(SignInToken.token_hash))) | set(
        session.scalars(select(AuthSession.token_hash))
    )

    assert link_token not in stored and session_token not in stored
    assert hash_token(link_token) in stored and hash_token(session_token) in stored


def test_outside_development_the_cookie_is_https_only(client, session, user, monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    token = create_sign_in_token(session, user, datetime.now(UTC))
    session.flush()

    response = client.post("/auth/verify", json={"token": token})

    assert "Secure" in response.headers["set-cookie"]


def test_signing_out_ends_the_session_even_if_the_cookie_is_kept(client, user, capsys):
    client.post("/auth/sign-in", json={"email": EMAIL})
    verified = client.post("/auth/verify", json={"token": _token_from(capsys.readouterr().out)})
    session_token = verified.cookies[SESSION_COOKIE]
    assert client.get("/auth/me").json()["id"] == str(user.id)

    signed_out = client.post("/auth/sign-out")

    assert signed_out.status_code == 204
    assert client.get("/auth/me").status_code == 401  # the browser dropped the cookie
    # And a copy of the old cookie no longer works either: the session is revoked.
    kept = {"Cookie": f"{SESSION_COOKIE}={session_token}"}
    assert client.get("/auth/me", headers=kept).status_code == 401


def test_signing_out_when_not_signed_in_still_succeeds(client):
    assert client.post("/auth/sign-out").status_code == 204


def _token_from(printed: str) -> str:
    match = re.search(r"#token=(\S+)", printed)
    assert match, f"no sign-in link was printed: {printed!r}"
    return match.group(1)


def _count(session, model, user) -> int:
    return session.scalar(
        select(func.count()).select_from(model).where(model.user_id == user.id)
    )
