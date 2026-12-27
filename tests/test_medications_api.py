"""The medications endpoints, through the real app, with made-up users and
made-up medicines in a rolled-back transaction. Dates are counted back from
the user's own today, since a medicine can't start or stop after it."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_session
from app.api.medications import AFTER_TODAY
from app.dates import local_today
from app.main import app
from app.models import Medication, MedDose, User

TODAY = local_today("Asia/Kolkata")


def ago(days: int) -> str:
    return (TODAY - timedelta(days=days)).isoformat()


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(session):
    return _new_user(session)


@pytest.fixture
def headers(auth_headers, user):
    return auth_headers(user)


def test_a_medicine_is_kept_as_typed(client, session, headers, user):
    body = {"name": "  Thyronorm ", "dose": " 50 mcg ", "started_on": ago(200)}

    response = client.post("/medications", json=body, headers=headers)

    assert response.status_code == 201
    added = response.json()
    assert (added["name"], added["dose"], added["started_on"], added["stopped_on"]) == (
        "Thyronorm", "50 mcg", ago(200), None,
    )
    # Saved, not only answered.
    session.rollback()
    [saved] = _medications(session, user)
    assert (saved.name, saved.dose, saved.started_on, saved.stopped_on) == ("Thyronorm", "50 mcg", TODAY - timedelta(days=200), None)


def test_only_a_name_is_needed(client, headers):
    added = client.post("/medications", json={"name": "Vitamin D", "dose": "  "}, headers=headers).json()

    assert (added["dose"], added["started_on"], added["stopped_on"]) == (None, None, None)


def test_those_still_taken_come_first_by_name_then_the_stopped_most_recent_first(client, headers):
    for body in (
        {"name": "zinc", "started_on": ago(90), "stopped_on": ago(60)},
        {"name": "Vitamin D"},
        {"name": "metformin", "stopped_on": ago(10)},
        # Typed in lower case: still sorted as "Iron".
        {"name": "iron", "started_on": ago(5)},
        {"name": "Inositol", "started_on": ago(400), "stopped_on": ago(300)},
    ):
        assert client.post("/medications", json=body, headers=headers).status_code == 201

    listed = client.get("/medications", headers=headers).json()

    assert [m["name"] for m in listed] == ["iron", "Vitamin D", "metformin", "zinc", "Inositol"]


def test_stopping_a_medicine_keeps_it(client, session, headers, user):
    added = client.post("/medications", json={"name": "Metformin", "dose": "500 mg"}, headers=headers).json()

    stopped = client.put(f"/medications/{added['id']}", json={"name": "Metformin", "dose": "500 mg",
                                                             "stopped_on": ago(0)}, headers=headers)

    assert stopped.status_code == 200
    assert (stopped.json()["id"], stopped.json()["stopped_on"]) == (added["id"], ago(0))
    session.rollback()
    [saved] = _medications(session, user)
    assert saved.stopped_on == TODAY


def test_an_edit_replaces_the_whole_medicine(client, headers):
    added = client.post("/medications", json={"name": "Thyronorm", "dose": "25 mcg", "started_on": ago(9)},
                        headers=headers).json()

    edited = client.put(f"/medications/{added['id']}", json={"name": "Thyronorm"}, headers=headers).json()

    assert (edited["dose"], edited["started_on"]) == (None, None)


def test_a_medicine_can_start_and_stop_on_the_same_day(client, headers):
    response = client.post("/medications", json={"name": "Antacid", "started_on": ago(3), "stopped_on": ago(3)},
                           headers=headers)

    assert response.status_code == 201


@pytest.mark.parametrize(
    "body",
    [
        {"name": "Iron", "started_on": ago(-1)},
        {"name": "Iron", "stopped_on": ago(-1)},
    ],
    ids=["starts_after_today", "stops_after_today"],
)
def test_a_day_after_today_is_refused(client, session, headers, user, body):
    response = client.post("/medications", json=body, headers=headers)

    assert (response.status_code, response.json()["detail"]) == (422, AFTER_TODAY)
    assert _medications(session, user) == []


@pytest.mark.parametrize(
    "body",
    [
        {"name": "Iron", "started_on": ago(3), "stopped_on": ago(4)},
        {"name": ""},
        {"name": "   "},
        {"dose": "50 mcg"},
        {"name": "x" * 201},
        {"name": "Iron", "dose": "x" * 101},
        {"name": "Iron", "started_on": "3 Dec 2026"},
        {"name": "Iron", "taken": True},
    ],
    ids=["stops_before_it_starts", "empty_name", "blank_name", "no_name", "long_name", "long_dose",
         "not_a_date", "extra_field"],
)
def test_a_medicine_that_doesnt_make_sense_is_refused(client, session, headers, user, body):
    assert client.post("/medications", json=body, headers=headers).status_code == 422
    assert _medications(session, user) == []


def test_the_longest_name_and_dose_fit(client, headers):
    body = {"name": "x" * 200, "dose": "y" * 100}

    assert client.post("/medications", json=body, headers=headers).status_code == 201


def test_an_edit_is_checked_like_an_add(client, session, headers, user):
    added = client.post("/medications", json={"name": "Iron"}, headers=headers).json()

    for body in ({"name": "Iron", "stopped_on": ago(-1)}, {"name": ""}):
        assert client.put(f"/medications/{added['id']}", json=body, headers=headers).status_code == 422
    session.rollback()
    [kept] = _medications(session, user)
    assert (kept.name, kept.stopped_on) == ("Iron", None)


def test_deleting_a_medicine_takes_its_doses_with_it(client, session, headers, user):
    added = client.post("/medications", json={"name": "Iron"}, headers=headers).json()
    [medication] = _medications(session, user)
    session.add(MedDose(user_id=user.id, medication_id=medication.id, log_date=TODAY, taken=True,
                        source="dashboard"))
    session.flush()

    assert client.delete(f"/medications/{added['id']}", headers=headers).status_code == 204
    session.rollback()
    assert _medications(session, user) == []
    assert list(session.scalars(select(MedDose).where(MedDose.user_id == user.id))) == []


def test_each_user_sees_only_their_own(client, session, auth_headers, headers):
    other = _new_user(session)
    client.post("/medications", json={"name": "Iron"}, headers=auth_headers(other))

    assert client.get("/medications", headers=headers).json() == []


@pytest.mark.parametrize(("method", "body"), [("put", {"name": "Changed"}), ("delete", None)])
def test_another_users_medicine_is_not_found(client, session, auth_headers, headers, method, body):
    other = _new_user(session)
    theirs = client.post("/medications", json={"name": "Iron"}, headers=auth_headers(other)).json()
    unknown = "00000000-0000-0000-0000-000000000000"

    for medication_id in (theirs["id"], unknown):
        response = client.request(method, f"/medications/{medication_id}", json=body, headers=headers)
        assert response.status_code == 404
    session.rollback()
    [kept] = _medications(session, other)
    assert kept.name == "Iron"


def test_signing_in_and_setting_up_come_first(client, session, auth_headers):
    assert client.get("/medications").status_code == 401
    assert client.post("/medications", json={"name": "Iron"}).status_code == 401
    not_set_up = User(channel="in_app", timezone="Asia/Kolkata")
    session.add(not_set_up)
    session.flush()
    assert client.get("/medications", headers=auth_headers(not_set_up)).status_code == 403


def test_today_is_the_users_own(client, session, auth_headers):
    """Kiritimati (UTC+14) and Pago Pago (UTC-11) are always on different
    dates, so the server's own date can never be right for both."""
    for timezone in ("Pacific/Kiritimati", "Pacific/Pago_Pago"):
        headers = auth_headers(_new_user(session, timezone))
        today = local_today(timezone)
        tomorrow = (today + timedelta(days=1)).isoformat()

        assert client.post("/medications", json={"name": "Iron", "started_on": today.isoformat()},
                           headers=headers).status_code == 201
        assert client.post("/medications", json={"name": "Iron", "stopped_on": tomorrow},
                           headers=headers).status_code == 422


def _new_user(session, timezone: str = "Asia/Kolkata") -> User:
    user = User(channel="in_app", timezone=timezone, consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _medications(session, user) -> list[Medication]:
    session.expire_all()
    return list(session.scalars(select(Medication).where(Medication.user_id == user.id)))
