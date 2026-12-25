"""Who is making a request, from the session cookie, and whether they have
finished setting up. Uses a tiny app with one route, so these tests check
get_current_user on its own."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import CurrentUser, get_session
from app.auth import SESSION_COOKIE, end_session, start_session
from app.models import User

app = FastAPI()


@app.get("/whoami")
def whoami(user: CurrentUser) -> dict[str, str]:
    return {"id": str(user.id)}


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(session):
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def test_a_live_session_is_recognised(client, session, user):
    token = start_session(session, user, datetime.now(UTC))

    response = client.get("/whoami", headers=_cookie(token))

    assert response.status_code == 200
    assert response.json() == {"id": str(user.id)}


def test_a_session_older_than_30_days_has_expired(client, session, user):
    token = start_session(session, user, datetime.now(UTC) - timedelta(days=31))

    assert client.get("/whoami", headers=_cookie(token)).status_code == 401


def test_a_signed_out_session_no_longer_works(client, session, user):
    token = start_session(session, user, datetime.now(UTC))
    end_session(session, token, datetime.now(UTC))

    assert client.get("/whoami", headers=_cookie(token)).status_code == 401


@pytest.mark.parametrize(
    "headers",
    [{}, {"Cookie": f"{SESSION_COOKIE}=made-up-token"}],
    ids=["no cookie", "made-up token"],
)
def test_anything_else_is_not_signed_in(client, headers):
    response = client.get("/whoami", headers=headers)

    assert response.status_code == 401
    assert response.json() == {"detail": "Not signed in"}


def test_a_signed_in_user_who_hasnt_finished_setup_is_kept_out(client, session, user):
    user.consent_at = None
    token = start_session(session, user, datetime.now(UTC))

    response = client.get("/whoami", headers=_cookie(token))

    assert response.status_code == 403
    assert response.json() == {"detail": "Finish setting up first"}


def _cookie(token: str) -> dict[str, str]:
    return {"Cookie": f"{SESSION_COOKIE}={token}"}
