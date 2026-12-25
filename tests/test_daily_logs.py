"""The daily log endpoints, through the real app, with made-up users.

Each test runs in a rolled-back transaction (see conftest.py), so the routes'
commits are undone afterwards.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_session
from app.dates import local_today
from app.main import app
from app.models import BowelEntry, DailyLog, Message, User

TIMEZONE = "Asia/Kolkata"
DEC_1 = "2026-12-01"
DEC_2 = "2026-12-02"
DEC_3 = "2026-12-03"


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(session):
    return _new_user(session)


@pytest.fixture
def other_user(session):
    return _new_user(session)


# ---------------------------------------------------------------- saving a day


def test_saving_a_day_creates_a_dashboard_check_in(auth_headers, client, user):
    body = {"energy": 3, "mood": 4, "stress": 2, "sleep_hours": 7.5, "notes": "made-up"}

    saved = client.put(f"/daily-logs/{DEC_1}", json=body, headers=auth_headers(user))

    assert saved.status_code == 200
    assert saved.json() | {"checked_in_at": None} == {
        "log_date": DEC_1,
        **body,
        "no_bowel_movement": False,  # left out, so we don't know
        "source": "dashboard",
        "checked_in_at": None,
    }
    assert saved.json()["checked_in_at"] is not None
    assert client.get(f"/daily-logs/{DEC_1}", headers=auth_headers(user)).json() == saved.json()


def test_an_empty_check_in_means_nothing_to_report(auth_headers, client, user):
    saved = client.put(f"/daily-logs/{DEC_1}", json={}, headers=auth_headers(user))

    assert saved.status_code == 200
    day = saved.json()
    assert [day[f] for f in ("energy", "mood", "stress", "sleep_hours", "notes")] == [None] * 5
    # Still a check-in: insights count it as a day with nothing to report.
    assert day["checked_in_at"] is not None


def test_saving_again_replaces_the_values_but_keeps_the_check_in_time(auth_headers, client, user):
    first = client.put(f"/daily-logs/{DEC_1}", json={"mood": 2, "notes": "x"}, headers=auth_headers(user))
    second = client.put(f"/daily-logs/{DEC_1}", json={"mood": 4}, headers=auth_headers(user))

    assert second.json()["mood"] == 4
    assert second.json()["notes"] is None  # left out this time, so not reported
    assert second.json()["checked_in_at"] == first.json()["checked_in_at"]


def test_editing_a_chat_check_in_keeps_its_source_and_message(auth_headers, client, session, user):
    message = Message(
        user_id=user.id, direction="inbound", channel="in_app",
        body="made-up reply", log_date=date(2026, 12, 1),
    )
    session.add(message)
    session.flush()
    session.add(DailyLog(
        user_id=user.id, log_date=date(2026, 12, 1), mood=2, source="chat",
        checked_in_at=message.created_at, message_id=message.id,
    ))
    session.flush()

    edited = client.put(f"/daily-logs/{DEC_1}", json={"mood": 3}, headers=auth_headers(user))

    assert edited.json()["source"] == "chat"
    log = session.scalar(select(DailyLog).where(DailyLog.user_id == user.id))
    assert log.message_id == message.id


def test_saying_there_was_no_bowel_movement_is_stored(auth_headers, client, user):
    saved = client.put(f"/daily-logs/{DEC_1}", json={"no_bowel_movement": True}, headers=auth_headers(user))

    assert saved.status_code == 200
    assert saved.json()["no_bowel_movement"] is True


def test_no_bowel_movement_is_refused_on_a_day_with_one_logged(auth_headers, client, session, user):
    session.add(BowelEntry(user_id=user.id, log_date=date(2026, 12, 1), source="dashboard"))
    session.flush()

    response = client.put(f"/daily-logs/{DEC_1}", json={"no_bowel_movement": True}, headers=auth_headers(user))

    assert response.status_code == 409
    assert client.get(f"/daily-logs/{DEC_1}", headers=auth_headers(user)).status_code == 404
    # Saving the day without the flag still works.
    assert client.put(f"/daily-logs/{DEC_1}", json={"mood": 3}, headers=auth_headers(user)).status_code == 200


def test_another_users_bowel_entry_does_not_block_yours(auth_headers, client, session, user, other_user):
    session.add(BowelEntry(user_id=other_user.id, log_date=date(2026, 12, 1), source="dashboard"))
    session.flush()

    response = client.put(f"/daily-logs/{DEC_1}", json={"no_bowel_movement": True}, headers=auth_headers(user))

    assert response.status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {"mood": 6},
        {"energy": 0},
        {"sleep_hours": 25},
        {"sleep_hours": 7.25},  # one decimal place at most
        {"moood": 3},  # misspelt fields are refused, not dropped
    ],
)
def test_out_of_range_values_are_refused_and_nothing_is_saved(auth_headers, client, user, body):
    response = client.put(f"/daily-logs/{DEC_1}", json=body, headers=auth_headers(user))

    assert response.status_code == 422
    assert client.get(f"/daily-logs/{DEC_1}", headers=auth_headers(user)).status_code == 404


def test_today_is_allowed_but_a_future_day_is_refused(auth_headers, client, user):
    today = local_today(TIMEZONE)

    assert client.put(f"/daily-logs/{today}", json={}, headers=auth_headers(user)).status_code == 200
    tomorrow = today + timedelta(days=1)
    response = client.put(f"/daily-logs/{tomorrow}", json={}, headers=auth_headers(user))
    assert response.status_code == 422


# ---------------------------------------------------------------- listing and undoing


def test_listing_returns_the_days_in_the_range_oldest_first(auth_headers, client, user):
    for day in (DEC_3, DEC_1, DEC_2):
        client.put(f"/daily-logs/{day}", json={}, headers=auth_headers(user))

    listed = client.get("/daily-logs", params={"from": DEC_1, "to": DEC_2}, headers=auth_headers(user))

    assert [d["log_date"] for d in listed.json()] == [DEC_1, DEC_2]


@pytest.mark.parametrize(
    "params",
    [
        {"from": DEC_2, "to": DEC_1},  # backwards
        {"from": "2025-01-01", "to": "2026-01-02"},  # 367 days, both ends included
    ],
)
def test_a_backwards_or_too_long_range_is_refused(auth_headers, client, user, params):
    assert client.get("/daily-logs", params=params, headers=auth_headers(user)).status_code == 422


def test_exactly_366_days_is_allowed(auth_headers, client, user):
    params = {"from": "2025-01-01", "to": "2026-01-01"}  # both ends included

    assert client.get("/daily-logs", params=params, headers=auth_headers(user)).status_code == 200


def test_deleting_a_day_undoes_the_check_in(auth_headers, client, user):
    client.put(f"/daily-logs/{DEC_1}", json={"mood": 3}, headers=auth_headers(user))

    assert client.delete(f"/daily-logs/{DEC_1}", headers=auth_headers(user)).status_code == 204
    assert client.get(f"/daily-logs/{DEC_1}", headers=auth_headers(user)).status_code == 404
    assert client.delete(f"/daily-logs/{DEC_1}", headers=auth_headers(user)).status_code == 404


# ---------------------------------------------------------------- user A can't see user B


def test_another_users_day_is_not_found(auth_headers, client, user, other_user):
    client.put(f"/daily-logs/{DEC_1}", json={"mood": 2}, headers=auth_headers(user))

    assert client.get(f"/daily-logs/{DEC_1}", headers=auth_headers(other_user)).status_code == 404
    assert client.delete(f"/daily-logs/{DEC_1}", headers=auth_headers(other_user)).status_code == 404
    # The other user's delete attempt changed nothing.
    assert client.get(f"/daily-logs/{DEC_1}", headers=auth_headers(user)).json()["mood"] == 2


def test_saving_the_same_day_as_another_user_keeps_both_separate(auth_headers, client, user, other_user):
    client.put(f"/daily-logs/{DEC_1}", json={"mood": 2}, headers=auth_headers(user))
    client.put(f"/daily-logs/{DEC_1}", json={"mood": 5}, headers=auth_headers(other_user))

    assert client.get(f"/daily-logs/{DEC_1}", headers=auth_headers(user)).json()["mood"] == 2
    assert client.get(f"/daily-logs/{DEC_1}", headers=auth_headers(other_user)).json()["mood"] == 5


def test_listing_only_shows_your_own_days(auth_headers, client, user, other_user):
    client.put(f"/daily-logs/{DEC_1}", json={}, headers=auth_headers(user))
    client.put(f"/daily-logs/{DEC_2}", json={}, headers=auth_headers(other_user))

    listed = client.get("/daily-logs", params={"from": DEC_1, "to": DEC_3}, headers=auth_headers(user))

    assert [d["log_date"] for d in listed.json()] == [DEC_1]


def test_every_endpoint_needs_a_signed_in_user(client):
    for method, path in [
        ("put", f"/daily-logs/{DEC_1}"),
        ("get", f"/daily-logs/{DEC_1}"),
        ("get", f"/daily-logs?from={DEC_1}&to={DEC_2}"),
        ("delete", f"/daily-logs/{DEC_1}"),
    ]:
        kwargs = {"json": {}} if method == "put" else {}
        assert getattr(client, method)(path, **kwargs).status_code == 401, (method, path)


def _new_user(session) -> User:
    user = User(channel="in_app", timezone=TIMEZONE, consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user
