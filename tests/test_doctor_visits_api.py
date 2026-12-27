"""The doctor visits endpoints, through the real app, with made-up users and
made-up visits in a rolled-back transaction. Dates are counted from the
user's own today, since that's what splits visits had from visits to come."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_session
from app.api.doctor_visits import TOO_FAR_AHEAD
from app.dates import local_today
from app.main import app
from app.models import DoctorVisit, User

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


def test_a_visit_is_kept_as_typed(client, session, headers, user):
    body = {"visit_date": ago(10), "notes": "  Asked about TSH.\nRetest in 3 months. "}

    response = client.post("/doctor-visits", json=body, headers=headers)

    assert response.status_code == 201
    added = response.json()
    assert (added["visit_date"], added["notes"]) == (ago(10), "Asked about TSH.\nRetest in 3 months.")
    # Saved, not only answered.
    session.rollback()
    [saved] = _visits(session, user)
    assert (saved.visit_date, saved.notes) == (TODAY - timedelta(days=10), "Asked about TSH.\nRetest in 3 months.")


@pytest.mark.parametrize("notes", [None, "", "   "])
def test_only_a_day_is_needed(client, headers, notes):
    body = {"visit_date": ago(10)} if notes is None else {"visit_date": ago(10), "notes": notes}

    added = client.post("/doctor-visits", json=body, headers=headers).json()

    assert added["notes"] is None


def test_visits_to_come_are_soonest_first_and_those_had_most_recent_first(client, headers):
    for days in (30, -20, 0, 5, -3):
        client.post("/doctor-visits", json={"visit_date": ago(days)}, headers=headers)

    visits = client.get("/doctor-visits", headers=headers).json()

    # A visit today is still to come.
    assert [v["visit_date"] for v in visits["upcoming"]] == [ago(0), ago(-3), ago(-20)]
    assert [v["visit_date"] for v in visits["past"]] == [ago(5), ago(30)]


def test_with_no_visits_both_lists_are_empty(client, headers):
    assert client.get("/doctor-visits", headers=headers).json() == {"upcoming": [], "past": []}


def test_two_visits_can_be_on_the_same_day(client, headers):
    for _ in range(2):
        assert client.post("/doctor-visits", json={"visit_date": ago(2)}, headers=headers).status_code == 201

    assert len(client.get("/doctor-visits", headers=headers).json()["past"]) == 2


def test_a_visit_can_be_booked_up_to_a_year_ahead(client, session, headers, user):
    assert client.post("/doctor-visits", json={"visit_date": ago(-366)}, headers=headers).status_code == 201

    response = client.post("/doctor-visits", json={"visit_date": ago(-367)}, headers=headers)

    assert (response.status_code, response.json()["detail"]) == (422, TOO_FAR_AHEAD)
    assert [v.visit_date for v in _visits(session, user)] == [TODAY + timedelta(days=366)]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"notes": "Asked about TSH."},
        {"visit_date": "3 Dec 2026"},
        {"visit_date": ago(1), "notes": "x" * 2001},
        {"visit_date": ago(1), "doctor": "Dr Rao"},
    ],
    ids=["nothing", "no_day", "not_a_date", "long_notes", "extra_field"],
)
def test_a_visit_that_doesnt_make_sense_is_refused(client, session, headers, user, body):
    assert client.post("/doctor-visits", json=body, headers=headers).status_code == 422
    assert _visits(session, user) == []


def test_the_longest_notes_fit(client, headers):
    body = {"visit_date": ago(1), "notes": "x" * 2000}

    assert client.post("/doctor-visits", json=body, headers=headers).status_code == 201


def test_an_edit_replaces_the_whole_visit(client, session, headers, user):
    added = client.post("/doctor-visits", json={"visit_date": ago(-7), "notes": "Bring the lab report"},
                        headers=headers).json()

    response = client.put(f"/doctor-visits/{added['id']}", json={"visit_date": ago(-9)}, headers=headers)

    assert response.json() == {"id": added["id"], "visit_date": ago(-9), "notes": None}
    session.rollback()
    [saved] = _visits(session, user)
    assert (saved.visit_date, saved.notes) == (TODAY + timedelta(days=9), None)


def test_an_edit_is_checked_like_an_add(client, session, headers, user):
    added = client.post("/doctor-visits", json={"visit_date": ago(1)}, headers=headers).json()

    for body in ({"visit_date": ago(-367)}, {"notes": "no day"}):
        assert client.put(f"/doctor-visits/{added['id']}", json=body, headers=headers).status_code == 422
    session.rollback()
    [kept] = _visits(session, user)
    assert kept.visit_date == TODAY - timedelta(days=1)


def test_a_visit_can_be_deleted(client, session, headers, user):
    added = client.post("/doctor-visits", json={"visit_date": ago(1)}, headers=headers).json()

    assert client.delete(f"/doctor-visits/{added['id']}", headers=headers).status_code == 204
    session.rollback()
    assert _visits(session, user) == []


def test_each_user_sees_only_their_own(client, session, auth_headers, headers):
    other = _new_user(session)
    for days in (3, -3):
        client.post("/doctor-visits", json={"visit_date": ago(days)}, headers=auth_headers(other))

    assert client.get("/doctor-visits", headers=headers).json() == {"upcoming": [], "past": []}


@pytest.mark.parametrize(("method", "body"), [("put", {"visit_date": ago(2)}), ("delete", None)])
def test_another_users_visit_is_not_found(client, session, auth_headers, headers, method, body):
    other = _new_user(session)
    theirs = client.post("/doctor-visits", json={"visit_date": ago(1)}, headers=auth_headers(other)).json()
    unknown = "00000000-0000-0000-0000-000000000000"

    for visit_id in (theirs["id"], unknown):
        response = client.request(method, f"/doctor-visits/{visit_id}", json=body, headers=headers)
        assert response.status_code == 404
    session.rollback()
    [kept] = _visits(session, other)
    assert kept.visit_date == TODAY - timedelta(days=1)


def test_signing_in_and_setting_up_come_first(client, session, auth_headers):
    assert client.get("/doctor-visits").status_code == 401
    assert client.post("/doctor-visits", json={"visit_date": ago(1)}).status_code == 401
    not_set_up = User(channel="in_app", timezone="Asia/Kolkata")
    session.add(not_set_up)
    session.flush()
    assert client.get("/doctor-visits", headers=auth_headers(not_set_up)).status_code == 403


def test_today_is_the_users_own(client, session, auth_headers):
    """Kiritimati (UTC+14) and Pago Pago (UTC-11) are always on different
    dates, so the server's own date can never be right for both: a visit on
    the same day is still to come for one and already had for the other."""
    # Pago Pago's today has already gone by in Kiritimati.
    pago_pago_today = local_today("Pacific/Pago_Pago")
    for timezone, still_to_come in (("Pacific/Pago_Pago", True), ("Pacific/Kiritimati", False)):
        headers = auth_headers(_new_user(session, timezone))
        client.post("/doctor-visits", json={"visit_date": pago_pago_today.isoformat()}, headers=headers)
        visits = client.get("/doctor-visits", headers=headers).json()

        assert (len(visits["upcoming"]), len(visits["past"])) == ((1, 0) if still_to_come else (0, 1))

        a_year_ahead = local_today(timezone) + timedelta(days=366)
        assert client.post("/doctor-visits", json={"visit_date": a_year_ahead.isoformat()},
                           headers=headers).status_code == 201
        assert client.post("/doctor-visits", json={"visit_date": (a_year_ahead + timedelta(days=1)).isoformat()},
                           headers=headers).status_code == 422


def _new_user(session, timezone: str = "Asia/Kolkata") -> User:
    user = User(channel="in_app", timezone=timezone, consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _visits(session, user) -> list[DoctorVisit]:
    session.expire_all()
    return list(session.scalars(select(DoctorVisit).where(DoctorVisit.user_id == user.id)))
