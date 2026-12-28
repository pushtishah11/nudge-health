"""The doctor summary endpoint, through the real app, with made-up users and
check-ins in a rolled-back transaction. Dates are relative to the user's
today, because the route uses the real clock."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_session
from app.api.ranges import MAX_DAYS
from app.dates import local_today
from app.main import app
from app.models import (
    DailyLog,
    DoctorQuestion,
    Insight,
    Meal,
    Medication,
    Message,
    Period,
    Symptom,
    SymptomEntry,
    User,
    Workout,
)
from app.packs.sync import sync
from app.summary.build import NOT_A_DIAGNOSIS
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


def test_the_default_is_the_last_90_days(client, auth_headers, user, today):
    summary = _get(client, auth_headers(user))

    assert (summary["start"], summary["end"]) == (str(today - timedelta(days=89)), str(today))
    assert (summary["days_in_range"], summary["check_in_days"]) == (90, 10)
    assert summary["note"] == NOT_A_DIAGNOSIS


def test_every_section_is_there(client, auth_headers, user, today):
    summary = _get(client, auth_headers(user))

    [bloating] = summary["symptoms"]
    assert (bloating["label"], bloating["days"], bloating["out_of"]) == ("Bloating", 5, 10)
    assert bloating["severity"] == {"mild": 0, "moderate": 0, "severe": 0, "not said": 5}
    assert summary["ratings"][0]["days_by_score"] == {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0}
    assert summary["sleep"]["days_reported"] == 0
    assert summary["bowel"]["entries_by_type"]["4"] == 0
    assert summary["red_flags"] == [
        {"log_date": str(today - timedelta(days=2)), "kind": "blood_in_stool", "name": "blood in stool"},
    ]
    assert [i["text"][:40] for i in summary["insights"]] == ["In the last 90 days: Bloating on 5 of th"]
    assert [q["text"] for q in summary["questions"]] == ["Should I get a stool test?"]
    assert [(m["name"], m["dose"]) for m in summary["medications"]] == [("Thyronorm", "50 mcg")]
    assert summary["activities"] == [{"what": "evening walk", "days": 1, "days_minutes_said": 1,
                                      "shortest_minutes": 30, "longest_minutes": 30}]
    [period] = summary["periods"]["periods"]
    assert (period["start_date"], period["end_date"], period["days"]) == (str(today - timedelta(days=3)), None, 4)


@pytest.mark.parametrize("timezone", ["Pacific/Kiritimati", "Pacific/Pago_Pago"])
def test_today_is_the_users_own(client, auth_headers, session, timezone):
    # 25 hours apart, so they never share a date: one of them is always
    # not on UTC's date.
    someone = _new_user(session, timezone)
    today = local_today(timezone)
    session.add(Period(user_id=someone.id, start_date=today, source="dashboard"))
    session.flush()

    summary = _get(client, auth_headers(someone))

    assert summary["end"] == str(today)
    # Still going, so counted up to the person's own today: 1 day.
    assert summary["periods"]["periods"][0]["days"] == 1


def test_insights_are_saved_when_the_summary_is_built(client, auth_headers, session, user, monkeypatch):
    headers = auth_headers(user)
    commits = []
    real_commit = session.commit
    monkeypatch.setattr(session, "commit", lambda: (commits.append(1), real_commit()))

    [insight] = _get(client, headers)["insights"]

    assert commits == [1]
    row = session.scalar(select(Insight).where(Insight.user_id == user.id))
    assert str(row.id) == insight["id"]


def test_a_chosen_range(client, auth_headers, user, today):
    start, end = today - timedelta(days=6), today - timedelta(days=3)

    summary = _get(client, auth_headers(user), {"from": str(start), "to": str(end)})

    assert (summary["start"], summary["end"]) == (str(start), str(end))
    assert (summary["days_in_range"], summary["check_in_days"]) == (4, 4)
    # Bloating is on the 5 most recent days; 3 and 4 days ago are in range.
    assert summary["symptoms"][0]["days"] == 2
    assert summary["red_flags"] == []


def test_only_to_or_only_from(client, auth_headers, user, today):
    headers = auth_headers(user)
    end = today - timedelta(days=10)
    only_to = _get(client, headers, {"to": str(end)})
    assert (only_to["start"], only_to["end"]) == (str(end - timedelta(days=89)), str(end))

    start = today - timedelta(days=6)
    only_from = _get(client, headers, {"from": str(start)})
    assert (only_from["start"], only_from["end"]) == (str(start), str(today))


def test_the_longest_range_is_a_year(client, auth_headers, user, today):
    headers = auth_headers(user)
    start = today - timedelta(days=MAX_DAYS - 1)
    assert _get(client, headers, {"from": str(start)})["days_in_range"] == MAX_DAYS

    response = client.get("/summary", params={"from": str(start - timedelta(days=1))}, headers=headers)
    assert response.status_code == 422


@pytest.mark.parametrize(("start", "end"), [(None, 1), (-3, -4), ("not a date", None)])
def test_a_bad_range_is_refused(client, auth_headers, user, today, start, end):
    def day(offset):
        return offset if offset is None or isinstance(offset, str) else str(today + timedelta(days=offset))
    params = {key: day(value) for key, value in (("from", start), ("to", end)) if value is not None}

    assert client.get("/summary", params=params, headers=auth_headers(user)).status_code == 422


def test_another_users_data_is_never_in_it(client, auth_headers, session, user):
    someone_else = _new_user(session, "Asia/Kolkata")

    summary = _get(client, auth_headers(someone_else))

    assert summary["check_in_days"] == 0
    for section in ("symptoms", "activities", "red_flags", "insights", "questions"):
        assert summary[section] == []
    assert summary["periods"]["periods"] == []
    assert summary["medications"] == []


def test_the_printable_page(client, auth_headers, session, user, today, monkeypatch):
    commits = []
    real_commit = session.commit
    monkeypatch.setattr(session, "commit", lambda: (commits.append(1), real_commit()))
    start = today - timedelta(days=6)

    response = client.get("/summary/print", params={"from": str(start)}, headers=auth_headers(user))

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-security-policy"] == "default-src 'none'; style-src 'unsafe-inline'"
    page = response.text
    assert "Check-ins on 7 of 7 days." in page
    assert "<li>Bloating: 5 of 7 days (not said 5)</li>" in page
    assert "Should I get a stool test?" in page
    assert "still going, 4 days so far" in page
    assert "<li>Thyronorm, 50 mcg: start day not recorded</li>" in page
    assert commits == [1]


def test_the_printable_page_has_the_same_range_rules(client, auth_headers, user, today):
    future = str(today + timedelta(days=1))
    assert client.get("/summary/print", params={"to": future}, headers=auth_headers(user)).status_code == 422


def test_another_users_data_is_never_on_the_page(client, auth_headers, session, user):
    page = client.get("/summary/print", headers=auth_headers(_new_user(session, "Asia/Kolkata"))).text

    assert "Check-ins on 0 of 90 days." in page
    assert "Bloating" not in page and "stool test" not in page and "Periods" not in page
    assert "Thyronorm" not in page


@pytest.mark.parametrize("path", ["/summary", "/summary/print"])
def test_the_summary_needs_a_signed_in_set_up_user(client, auth_headers, session, path):
    assert client.get(path).status_code == 401

    not_set_up = User(channel="in_app", timezone="Asia/Kolkata")
    session.add(not_set_up)
    session.flush()
    assert client.get(path, headers=auth_headers(not_set_up)).status_code == 403


def _get(client, headers, params=None) -> dict:
    response = client.get("/summary", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _new_user(session, timezone) -> User:
    user = User(channel="in_app", timezone=timezone, consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _user_with_data(session, timezone) -> User:
    """10 check-ins up to today: bloating on the 5 most recent, all with
    dairy, and none on the 5 before without it. A red flag 2 days ago, one
    before the default range, an open question, a period that started 3
    days ago and is still going, a medicine still taken, and a walk today."""
    user = _new_user(session, timezone)
    start_tracking(session, user.id, ["bloating"], on=local_today(timezone) - timedelta(days=200))
    bloating = session.scalar(select(Symptom.id).where(Symptom.key == "bloating"))
    today = local_today(timezone)
    for n in range(10):
        day, dairy = today - timedelta(days=n), n < 5
        session.add(DailyLog(user_id=user.id, log_date=day, checked_in_at=datetime.now(UTC), source="dashboard"))
        session.add(Meal(user_id=user.id, log_date=day, description="made-up meal",
                         tags=["dairy"] if dairy else [], source="dashboard"))
        if dairy:
            session.add(SymptomEntry(user_id=user.id, log_date=day, symptom_id=bloating, source="dashboard"))
    for days_ago in (2, 90):
        session.add(Message(user_id=user.id, direction="inbound", channel="in_app", body="made-up reply",
                            log_date=today - timedelta(days=days_ago), red_flag="blood_in_stool", red_flag_by="rules"))
    session.add(DoctorQuestion(user_id=user.id, text="Should I get a stool test?", id=uuid.uuid4()))
    session.add(Period(user_id=user.id, start_date=today - timedelta(days=3), source="dashboard"))
    session.add(Medication(user_id=user.id, name="Thyronorm", dose="50 mcg"))
    session.add(Workout(user_id=user.id, log_date=today, type="evening walk", duration_min=30, source="dashboard"))
    session.flush()
    return user
