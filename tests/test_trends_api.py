"""The trends endpoint, through the real app, with made-up users and
check-ins in a rolled-back transaction. Dates are relative to the user's
today, because the route uses the real clock. How each day is worked out is
in tests/test_trends.py; this is about the range and who sees what."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_session
from app.api.ranges import MAX_DAYS
from app.dates import local_today
from app.main import app
from app.models import DailyLog, Period, Symptom, SymptomEntry, User
from app.packs.sync import sync
from app.tracking import start_tracking


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(session):
    sync(session)
    # Far from UTC, so its today is often not UTC's.
    return _user_with_data(session, "Pacific/Kiritimati")


@pytest.fixture
def today(user):
    return local_today(user.timezone)


def test_the_default_is_the_last_30_days(client, auth_headers, user, today):
    trends = _get(client, auth_headers(user))

    assert (trends["start"], trends["end"]) == (str(today - timedelta(days=29)), str(today))
    assert len(trends["days"]) == 30
    assert sum(day["checked_in"] for day in trends["days"]) == 3
    [bloating] = trends["symptoms"]
    assert [d["present"] for d in bloating["days"][-3:]] == [True, False, True]
    assert bloating["days"][-1] == {"log_date": str(today), "present": True, "worst": 2}
    assert trends["days"][-1]["energy"] == 4


def test_a_chosen_range(client, auth_headers, user, today):
    start, end = today - timedelta(days=2), today - timedelta(days=1)

    trends = _get(client, auth_headers(user), {"from": str(start), "to": str(end)})

    assert [day["log_date"] for day in trends["days"]] == [str(start), str(end)]
    assert [d["present"] for d in trends["symptoms"][0]["days"]] == [True, False]


@pytest.mark.parametrize("timezone", ["Pacific/Kiritimati", "Pacific/Pago_Pago"])
def test_today_is_the_users_own(client, auth_headers, session, timezone):
    # 25 hours apart, so they never share a date.
    someone = _new_user(session, timezone)
    today = local_today(timezone)
    session.add(Period(user_id=someone.id, start_date=today - timedelta(days=1), source="dashboard"))
    session.flush()

    days = _get(client, auth_headers(someone))["days"]

    assert days[-1]["log_date"] == str(today)
    # Still going, so it runs up to the person's own today.
    assert [day["period"] for day in days[-3:]] == [False, True, True]


def test_the_longest_range_is_a_year(client, auth_headers, user, today):
    headers = auth_headers(user)
    start = today - timedelta(days=MAX_DAYS - 1)
    assert len(_get(client, headers, {"from": str(start)})["days"]) == MAX_DAYS

    response = client.get("/trends", params={"from": str(start - timedelta(days=1))}, headers=headers)
    assert response.status_code == 422


@pytest.mark.parametrize(("start", "end"), [(None, 1), (-3, -4), ("not a date", None)])
def test_a_bad_range_is_refused(client, auth_headers, user, today, start, end):
    def day(offset):
        return offset if offset is None or isinstance(offset, str) else str(today + timedelta(days=offset))
    params = {key: day(value) for key, value in (("from", start), ("to", end)) if value is not None}

    assert client.get("/trends", params=params, headers=auth_headers(user)).status_code == 422


def test_another_users_data_is_never_in_it(client, auth_headers, session, user):
    someone_else = _new_user(session, "Pacific/Kiritimati")

    trends = _get(client, auth_headers(someone_else))

    assert not any(day["checked_in"] for day in trends["days"])
    assert trends["symptoms"] == []


def test_trends_need_a_signed_in_set_up_user(client, auth_headers, session):
    assert client.get("/trends").status_code == 401

    not_set_up = User(channel="in_app", timezone="Asia/Kolkata")
    session.add(not_set_up)
    session.flush()
    assert client.get("/trends", headers=auth_headers(not_set_up)).status_code == 403


def _get(client, headers, params=None) -> dict:
    response = client.get("/trends", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _new_user(session, timezone) -> User:
    user = User(channel="in_app", timezone=timezone, consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _user_with_data(session, timezone) -> User:
    """Check-ins today and the 2 days before. Bloating today (moderate) and
    2 days ago; today's energy is 4."""
    user = _new_user(session, timezone)
    today = local_today(timezone)
    start_tracking(session, user.id, ["bloating"], on=today - timedelta(days=100))
    bloating = session.scalar(select(Symptom.id).where(Symptom.key == "bloating"))
    for n in range(3):
        session.add(DailyLog(
            user_id=user.id, log_date=today - timedelta(days=n), checked_in_at=datetime.now(UTC),
            source="dashboard", energy=4 if n == 0 else None,
        ))
    for n, severity in ((0, 2), (2, None)):
        session.add(SymptomEntry(
            user_id=user.id, log_date=today - timedelta(days=n), symptom_id=bloating,
            severity=severity, source="dashboard",
        ))
    session.flush()
    return user
