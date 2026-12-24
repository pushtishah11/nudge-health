"""Who is making a request. Uses a tiny app with one route, so these tests
check get_current_user on its own, before any real route depends on it."""

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import CurrentUser, get_session
from app.config import settings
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
    user = User(channel="in_app", timezone="Asia/Kolkata")
    session.add(user)
    session.flush()
    return user


@pytest.fixture
def dev_auth(monkeypatch):
    monkeypatch.setattr(settings, "allow_dev_auth", True)


def test_a_known_user_is_recognised(client, user, dev_auth):
    response = client.get("/whoami", headers={"X-Dev-User-Id": str(user.id)})

    assert response.status_code == 200
    assert response.json() == {"id": str(user.id)}


def test_the_header_is_ignored_when_dev_auth_is_off(client, user):
    response = client.get("/whoami", headers={"X-Dev-User-Id": str(user.id)})

    assert response.status_code == 401


@pytest.mark.parametrize(
    "headers",
    [
        {},  # no header at all
        {"X-Dev-User-Id": "not-a-uuid"},
        {"X-Dev-User-Id": str(uuid.uuid4())},  # nobody has this id
    ],
)
def test_anything_else_is_not_signed_in(client, dev_auth, headers):
    response = client.get("/whoami", headers=headers)

    assert response.status_code == 401
    assert response.json() == {"detail": "Not signed in"}
