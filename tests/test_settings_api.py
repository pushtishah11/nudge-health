"""The settings endpoints, through the real app, with made-up users in a
rolled-back transaction. The day rules are in tests/test_settings.py and
tests/test_tracking.py; this is about the request, the answer and who sees
what."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_session
from app.dates import local_today
from app.main import app
from app.models import Pack, User, UserPack
from app.packs.sync import sync
from app.tracking import start_tracking, tracked_on

SETTINGS = {
    "name": "Asha",
    "timezone": "Asia/Kolkata",
    # As set up: off, with the time it would be at.
    "nudge_on": False,
    "nudge_at": "21:00",
    "packs": [{"key": "pcos", "status": "suspected"}],
    "symptoms": ["bloating", "gas"],
}


@pytest.fixture
def client(session):
    sync(session)
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(client, session):
    return _set_up_user(session, "pcos", ["bloating", "gas"])


@pytest.fixture
def headers(auth_headers, user):
    return auth_headers(user)


def test_the_settings_are_as_set_up(client, headers):
    response = client.get("/settings", headers=headers)

    assert response.status_code == 200
    assert response.json() == SETTINGS


def test_a_change_is_saved_and_answered_with_the_settings_as_they_now_are(client, session, headers, user):
    body = {
        "name": "  Asha S  ",
        "timezone": "America/New_York",
        "nudge_on": True,
        "nudge_at": "20:30",
        "packs": [{"key": "thyroid", "status": "diagnosed"}],
        "symptoms": ["bloating", "fatigue", "bloating"],
    }

    response = client.put("/settings", json=body, headers=headers)

    assert response.status_code == 200
    expected = {**body, "name": "Asha S", "symptoms": ["bloating", "fatigue"]}
    assert response.json() == expected
    # Saved, not only answered.
    session.rollback()
    assert client.get("/settings", headers=headers).json() == expected
    today = local_today("America/New_York")
    assert tracked_on(session, user.id, today) == {"bloating", "fatigue", "gas"}  # gas stops tomorrow


@pytest.mark.parametrize("name", [None, "", "   "])
def test_a_blank_name_is_no_name(client, headers, name):
    response = client.put("/settings", json={**SETTINGS, "name": name}, headers=headers)

    assert response.json()["name"] is None


@pytest.mark.parametrize(
    "change",
    [
        {"timezone": "Mars/Base"},
        {"packs": [{"key": "made_up_pack", "status": "diagnosed"}]},
        {"packs": [{"key": "pcos", "status": "maybe"}]},
        {"packs": [{"key": "pcos", "status": "diagnosed"}, {"key": "pcos", "status": "suspected"}]},
        {"symptoms": ["acne", "made_up_symptom"]},
        {"name": "x" * 101},
        {"consent": True},
        {"nudge_at": "9pm"},
        {"nudge_at": "24:00"},
        {"nudge_at": "21:00:00"},
        {"nudge_at": "7:30"},
    ],
    ids=[
        "bad timezone", "unknown pack", "bad status", "pack twice", "unknown symptom", "long name", "extra field",
        "time in words", "no such hour", "time with seconds", "hour not two digits",
    ],
)
def test_a_bad_request_is_refused_and_nothing_changes(client, headers, change):
    body = {**SETTINGS, "name": "Someone else", "symptoms": ["acne"], **change}

    response = client.put("/settings", json=body, headers=headers)

    assert response.status_code == 422
    # Refused before anything is written, so the session holds no change.
    assert client.get("/settings", headers=headers).json() == SETTINGS


@pytest.mark.parametrize("field", ["name", "timezone", "nudge_on", "nudge_at", "packs", "symptoms"])
def test_every_field_must_be_sent_since_the_whole_set_is_replaced(client, headers, field):
    body = {key: value for key, value in SETTINGS.items() if key != field}

    assert client.put("/settings", json=body, headers=headers).status_code == 422


def test_one_persons_settings_are_never_anothers(client, session, auth_headers, headers):
    other = _set_up_user(session, "thyroid", ["fatigue"])

    change = {"packs": [], "symptoms": ["acne"], "nudge_on": True, "nudge_at": "19:45"}
    client.put("/settings", json={**SETTINGS, **change}, headers=headers)

    assert client.get("/settings", headers=auth_headers(other)).json() == {
        "name": "Asha",
        "timezone": "Asia/Kolkata",
        "nudge_on": False,
        "nudge_at": "21:00",
        "packs": [{"key": "thyroid", "status": "diagnosed"}],
        "symptoms": ["fatigue"],
    }


def test_signed_out_and_not_set_up_are_refused(client, session, auth_headers):
    not_set_up = User(channel="in_app", timezone="Asia/Kolkata", email="made-up@example.com")
    session.add(not_set_up)
    session.flush()

    assert client.get("/settings").status_code == 401
    assert client.put("/settings", json=SETTINGS).status_code == 401
    assert client.get("/settings", headers=auth_headers(not_set_up)).status_code == 403
    assert client.put("/settings", json=SETTINGS, headers=auth_headers(not_set_up)).status_code == 403


def _set_up_user(session, pack: str, symptoms: list[str]) -> User:
    user = User(channel="in_app", name="Asha", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    pack_id = session.scalar(select(Pack.id).where(Pack.key == pack))
    status = "suspected" if pack == "pcos" else "diagnosed"
    session.add(UserPack(user_id=user.id, pack_id=pack_id, status=status))
    # Set up a week ago, so tracking has begun on today's date in every time
    # zone a test moves them to: New York's today can be India's yesterday.
    start_tracking(session, user.id, symptoms, on=local_today("Asia/Kolkata") - timedelta(days=7))
    session.flush()
    return user
