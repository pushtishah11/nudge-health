"""Finishing setup: consent, packs and tracked symptoms, all or nothing."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_session
from app.dates import local_today
from app.main import app
from app.models import Pack, User, UserPack, UserSymptom
from app.packs.sync import sync
from app.tracking import tracked_on

SETUP = {
    "consent": True,
    "name": "Made Up",
    "timezone": "America/New_York",
    "packs": [{"key": "pcos", "status": "suspected"}],
    "symptoms": ["bloating", "acne", "hair_fall"],
}


@pytest.fixture
def client(session):
    sync(session)
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(session):
    # Fresh from sign-up: signed in, but no consent yet.
    user = User(channel="in_app", timezone="Asia/Kolkata", email="made-up@example.com")
    session.add(user)
    session.flush()
    return user


def test_setup_records_consent_packs_and_tracking(client, session, user, auth_headers):
    response = client.post("/onboarding", json=SETUP, headers=auth_headers(user))

    assert response.status_code == 200
    session.refresh(user)
    assert user.consent_at is not None
    assert (user.name, user.timezone) == ("Made Up", "America/New_York")
    assert _packs_of(session, user) == {"pcos": "suspected"}
    # Tracking starts on today in the timezone just chosen.
    today = local_today("America/New_York")
    assert tracked_on(session, user.id, today) == {"bloating", "acne", "hair_fall"}
    assert {row.started_on for row in _tracking_rows(session, user)} == {today}


def test_a_symptom_from_a_pack_not_chosen_can_be_tracked(client, session, user, auth_headers):
    body = {**SETUP, "packs": [], "symptoms": ["acne"]}  # acne without the PCOS pack

    assert client.post("/onboarding", json=body, headers=auth_headers(user)).status_code == 200


@pytest.mark.parametrize(
    "change",
    [
        {"consent": False},
        {"timezone": "Mars/Base"},
        {"packs": [{"key": "made_up_pack", "status": "diagnosed"}]},
        {"packs": [{"key": "pcos", "status": "maybe"}]},
        {"packs": [{"key": "pcos", "status": "diagnosed"}, {"key": "pcos", "status": "suspected"}]},
        {"symptoms": ["bloating", "made_up_symptom"]},  # after a valid pack: nothing saved
    ],
    ids=["no consent", "bad timezone", "unknown pack", "bad status", "pack twice", "unknown symptom"],
)
def test_a_bad_request_is_refused_and_nothing_is_saved(client, session, user, auth_headers, change):
    response = client.post("/onboarding", json={**SETUP, **change}, headers=auth_headers(user))

    assert response.status_code == 422
    session.refresh(user)
    assert user.consent_at is None
    assert user.timezone == "Asia/Kolkata"
    assert _packs_of(session, user) == {}
    assert _tracking_rows(session, user) == []


def test_setup_works_only_once(client, user, auth_headers):
    assert client.post("/onboarding", json=SETUP, headers=auth_headers(user)).status_code == 200

    again = client.post("/onboarding", json=SETUP, headers=auth_headers(user))

    assert again.status_code == 409


def test_before_setup_you_can_see_who_you_are_but_not_store_health_data(
    client, user, auth_headers
):
    headers = auth_headers(user)

    me = client.get("/auth/me", headers=headers)
    assert (me.status_code, me.json()["set_up"]) == (200, False)
    day = client.put("/daily-logs/2026-12-01", json={"mood": 3}, headers=headers)
    assert day.status_code == 403

    client.post("/onboarding", json=SETUP, headers=headers)

    assert client.get("/auth/me", headers=headers).json()["set_up"] is True
    assert client.put("/daily-logs/2026-12-01", json={"mood": 3}, headers=headers).status_code == 200


def test_setup_needs_a_signed_in_user(client):
    assert client.post("/onboarding", json=SETUP).status_code == 401


def _packs_of(session, user) -> dict[str, str]:
    rows = session.execute(
        select(Pack.key, UserPack.status)
        .join(Pack, Pack.id == UserPack.pack_id)
        .where(UserPack.user_id == user.id)
    )
    return dict(rows.all())


def _tracking_rows(session, user) -> list[UserSymptom]:
    return list(session.scalars(select(UserSymptom).where(UserSymptom.user_id == user.id)))
