"""The periods endpoints, through the real app, with made-up users and
made-up dates in a rolled-back transaction. Dates are counted back from the
user's own today, since a period can't be after it."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_session
from app.dates import local_today
from app.main import app
from app.models import Period, User
from app.periods import AFTER_TODAY, OVERLAPS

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


def test_periods_are_listed_newest_first_with_their_days(client, headers):
    client.post("/periods", json={"start_date": ago(60), "end_date": ago(56)}, headers=headers)
    # Added while it was going, then said to have ended.
    going = client.post("/periods", json={"start_date": ago(29)}, headers=headers).json()
    client.put(f"/periods/{going['id']}", json={"start_date": ago(29), "end_date": ago(25)}, headers=headers)
    client.post("/periods", json={"start_date": ago(2)}, headers=headers)

    listed = client.get("/periods", headers=headers).json()

    assert [(p["start_date"], p["end_date"], p["days"], p["days_after_previous"]) for p in listed] == [
        # Still going: counted up to today, both ends included.
        (ago(2), None, 3, 27),
        (ago(29), ago(25), 5, 31),
        (ago(60), ago(56), 5, None),
    ]


def test_an_added_period_comes_back_counted_like_the_list(client, session, headers, user):
    client.post("/periods", json={"start_date": ago(40), "end_date": ago(36)}, headers=headers)

    added = client.post("/periods", json={"start_date": ago(10), "end_date": ago(6)}, headers=headers)

    assert added.status_code == 201
    body = added.json()
    assert (body["start_date"], body["end_date"], body["days"], body["days_after_previous"]) == (
        ago(10), ago(6), 5, 30)
    assert body in client.get("/periods", headers=headers).json()
    session.rollback()  # undoes anything the route didn't commit
    [_, saved] = _periods(session, user)
    assert (saved.source, saved.message_id) == ("dashboard", None)


def test_a_one_day_period_and_one_that_started_today(client, headers):
    one_day = client.post("/periods", json={"start_date": ago(9), "end_date": ago(9)}, headers=headers).json()
    today = client.post("/periods", json={"start_date": ago(0)}, headers=headers).json()

    assert (one_day["days"], today["days"]) == (1, 1)


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ({"start_date": ago(-1)}, AFTER_TODAY),
        ({"start_date": ago(3), "end_date": ago(-1)}, AFTER_TODAY),
    ],
    ids=["starts_after_today", "ends_after_today"],
)
def test_a_period_after_today_is_refused(client, session, headers, user, body, detail):
    response = client.post("/periods", json=body, headers=headers)

    assert (response.status_code, response.json()["detail"]) == (422, detail)
    assert _periods(session, user) == []


@pytest.mark.parametrize(
    "body",
    [
        {"start_date": ago(3), "end_date": ago(4)},
        {"start_date": "3 Dec 2026"},
        {"end_date": ago(3)},
        {"start_date": ago(3), "source": "chat"},
    ],
    ids=["ends_before_it_starts", "not_a_date", "no_start", "extra_field"],
)
def test_a_period_that_doesnt_make_sense_is_refused(client, session, headers, user, body):
    assert client.post("/periods", json=body, headers=headers).status_code == 422
    assert _periods(session, user) == []


# One already recorded from 20 to 15 days ago.
@pytest.mark.parametrize(
    ("body", "fits"),
    [
        ({"start_date": ago(20), "end_date": ago(15)}, False),  # the same one twice
        ({"start_date": ago(18), "end_date": ago(17)}, False),  # inside it
        ({"start_date": ago(25), "end_date": ago(20)}, False),  # ends on its first day
        ({"start_date": ago(15), "end_date": ago(12)}, False),  # starts on its last day
        ({"start_date": ago(25), "end_date": ago(10)}, False),  # around it
        ({"start_date": ago(25)}, False),  # still going from before it
        ({"start_date": ago(15)}, False),  # still going from its last day
        ({"start_date": ago(26), "end_date": ago(21)}, True),  # the days just before
        ({"start_date": ago(14), "end_date": ago(10)}, True),  # the days just after
        ({"start_date": ago(14)}, True),  # still going, after it
    ],
)
def test_periods_cant_overlap(client, session, headers, user, body, fits):
    client.post("/periods", json={"start_date": ago(20), "end_date": ago(15)}, headers=headers)

    response = client.post("/periods", json=body, headers=headers)

    if fits:
        assert response.status_code == 201
    else:
        assert (response.status_code, response.json()["detail"]) == (422, OVERLAPS)
        assert len(_periods(session, user)) == 1


@pytest.mark.parametrize(
    ("body", "fits"),
    [
        ({"start_date": ago(5), "end_date": ago(3)}, False),  # during it
        ({"start_date": ago(8)}, False),  # a second one still going
        ({"start_date": ago(30)}, False),  # still going from before it
        ({"start_date": ago(30), "end_date": ago(10)}, False),  # ends on its first day
        ({"start_date": ago(30), "end_date": ago(11)}, True),  # ends the day before
    ],
)
def test_only_the_latest_period_can_still_be_going(client, session, headers, user, body, fits):
    client.post("/periods", json={"start_date": ago(10)}, headers=headers)

    response = client.post("/periods", json=body, headers=headers)

    assert response.status_code == (201 if fits else 422)


def test_saying_a_period_ended(client, session, headers, user):
    going = client.post("/periods", json={"start_date": ago(4)}, headers=headers).json()

    ended = client.put(f"/periods/{going['id']}", json={"start_date": ago(4), "end_date": ago(0)}, headers=headers)

    assert ended.status_code == 200
    assert (ended.json()["end_date"], ended.json()["days"]) == (ago(0), 5)
    session.rollback()
    [saved] = _periods(session, user)
    assert saved.end_date == TODAY


def test_an_edit_can_overlap_its_own_old_dates_but_not_another(client, session, headers, user):
    earlier = client.post("/periods", json={"start_date": ago(40), "end_date": ago(36)}, headers=headers).json()
    later = client.post("/periods", json={"start_date": ago(10), "end_date": ago(6)}, headers=headers).json()

    moved = client.put(f"/periods/{later['id']}", json={"start_date": ago(12), "end_date": ago(8)}, headers=headers)
    clash = client.put(f"/periods/{later['id']}", json={"start_date": ago(38), "end_date": ago(30)}, headers=headers)

    assert moved.status_code == 200
    assert (clash.status_code, clash.json()["detail"]) == (422, OVERLAPS)
    session.rollback()
    assert [(p.id, p.start_date) for p in _periods(session, user)] == [
        (_id(earlier), TODAY - timedelta(days=40)), (_id(later), TODAY - timedelta(days=12))]


def test_an_edit_keeps_where_it_came_from(client, session, headers, user):
    from_chat = Period(user_id=user.id, start_date=TODAY - timedelta(days=3), source="chat")
    session.add(from_chat)
    session.flush()

    client.put(f"/periods/{from_chat.id}", json={"start_date": ago(3), "end_date": ago(1)}, headers=headers)

    session.rollback()
    [saved] = _periods(session, user)
    assert (saved.source, saved.end_date) == ("chat", TODAY - timedelta(days=1))


def test_an_edit_is_checked_like_an_add(client, session, headers, user):
    going = client.post("/periods", json={"start_date": ago(4)}, headers=headers).json()

    for body in ({"start_date": ago(4), "end_date": ago(-1)}, {"start_date": ago(4), "end_date": ago(5)}):
        assert client.put(f"/periods/{going['id']}", json=body, headers=headers).status_code == 422
    session.rollback()
    [saved] = _periods(session, user)
    assert saved.end_date is None


def test_a_period_is_deleted(client, session, headers, user):
    added = client.post("/periods", json={"start_date": ago(4)}, headers=headers).json()

    assert client.delete(f"/periods/{added['id']}", headers=headers).status_code == 204
    session.rollback()
    assert _periods(session, user) == []


def test_each_user_sees_only_their_own(client, session, auth_headers, user, headers):
    other = _new_user(session)
    client.post("/periods", json={"start_date": ago(4)}, headers=auth_headers(other))

    assert client.get("/periods", headers=headers).json() == []
    # Someone else's period is no overlap of yours.
    assert client.post("/periods", json={"start_date": ago(4)}, headers=headers).status_code == 201


@pytest.mark.parametrize(("method", "body"), [("put", {"start_date": "2026-12-01"}), ("delete", None)])
def test_another_users_period_is_not_found(client, session, auth_headers, headers, method, body):
    other = _new_user(session)
    theirs = client.post("/periods", json={"start_date": ago(4)}, headers=auth_headers(other)).json()
    unknown = "00000000-0000-0000-0000-000000000000"

    for period_id in (theirs["id"], unknown):
        response = client.request(method, f"/periods/{period_id}", json=body, headers=headers)
        assert response.status_code == 404
    session.rollback()
    [kept] = _periods(session, other)
    assert kept.end_date is None


def test_signing_in_comes_first(client):
    assert client.get("/periods").status_code == 401
    assert client.post("/periods", json={"start_date": ago(4)}).status_code == 401


def test_today_is_the_users_own(client, session, auth_headers):
    """Kiritimati (UTC+14) and Pago Pago (UTC-11) are always on different
    dates, so the server's own date can never be right for both."""
    for timezone in ("Pacific/Kiritimati", "Pacific/Pago_Pago"):
        person = _new_user(session, timezone)
        headers = auth_headers(person)
        today = local_today(timezone)
        tomorrow = (today + timedelta(days=1)).isoformat()

        started = client.post("/periods", json={"start_date": today.isoformat()}, headers=headers)

        assert started.status_code == 201
        # Started today and still going: one day so far.
        assert [p["days"] for p in client.get("/periods", headers=headers).json()] == [1]
        assert client.post("/periods", json={"start_date": tomorrow}, headers=headers).status_code == 422
        going = started.json()["id"]
        edit = client.put(f"/periods/{going}", json={"start_date": today.isoformat(), "end_date": tomorrow},
                          headers=headers)
        assert edit.status_code == 422


def _new_user(session, timezone: str = "Asia/Kolkata") -> User:
    user = User(channel="in_app", timezone=timezone, consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _periods(session, user) -> list[Period]:
    session.expire_all()
    return list(session.scalars(
        select(Period).where(Period.user_id == user.id).order_by(Period.start_date)
    ))


def _id(out: dict) -> uuid.UUID:
    return uuid.UUID(out["id"])
