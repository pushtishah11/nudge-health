"""The insights endpoints, through the real app, with made-up users and
check-ins in a rolled-back transaction."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_session
from app.dates import local_today
from app.main import app
from app.models import DailyLog, DoctorQuestion, Insight, Meal, Symptom, SymptomEntry, User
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
    return _user_with_dairy_pattern(session)


@pytest.fixture
def other_user(session):
    return _user_with_dairy_pattern(session)


def test_insights_are_listed_with_their_counts(client, auth_headers, user):
    listed = client.get("/insights", headers=auth_headers(user))

    assert listed.status_code == 200
    [insight] = listed.json()
    assert insight["type"] == "symptom_with_meal_tag"
    assert insight["text"].startswith("In the last 90 days: Bloating on 5 of the 5 days you logged dairy")
    assert insight["counts"]["days_without"] == 5
    # The two kinds of day, to label the counts on Patterns.
    assert (insight["side_with"], insight["side_without"]) == (
        "Days you logged dairy", "Days you logged meals without it"
    )


def test_no_check_ins_no_insights(client, auth_headers, session):
    assert client.get("/insights", headers=auth_headers(_new_user(session))).json() == []


def test_a_dismissed_insight_is_no_longer_listed(client, auth_headers, session, user):
    headers = auth_headers(user)
    [insight] = client.get("/insights", headers=headers).json()

    assert client.post(f"/insights/{insight['id']}/dismiss", headers=headers).status_code == 204
    assert client.get("/insights", headers=headers).json() == []
    row = session.get(Insight, uuid.UUID(insight["id"]))
    dismissed_at = row.dismissed_at

    # Dismissing again changes nothing, not even when it was dismissed.
    assert client.post(f"/insights/{insight['id']}/dismiss", headers=headers).status_code == 204
    session.refresh(row)
    assert row.dismissed_at == dismissed_at


def test_another_users_insight_cant_be_dismissed(client, auth_headers, user, other_user):
    [theirs] = client.get("/insights", headers=auth_headers(other_user)).json()

    response = client.post(f"/insights/{theirs['id']}/dismiss", headers=auth_headers(user))

    assert response.status_code == 404
    assert client.get("/insights", headers=auth_headers(other_user)).json() == [theirs]


def test_each_user_sees_only_their_own(client, auth_headers, session, user, other_user):
    mine = client.get("/insights", headers=auth_headers(user)).json()
    theirs = client.get("/insights", headers=auth_headers(other_user)).json()

    assert len(mine) == len(theirs) == 1
    assert mine[0]["id"] != theirs[0]["id"]
    owner = session.scalar(select(Insight.user_id).where(Insight.id == uuid.UUID(mine[0]["id"])))
    assert owner == user.id


@pytest.mark.parametrize("action", ["dismiss", "question"])
def test_an_unknown_insight_is_not_found(client, auth_headers, user, action):
    assert client.post(f"/insights/{uuid.uuid4()}/{action}", headers=auth_headers(user)).status_code == 404


def test_an_insight_becomes_a_question(client, auth_headers, session, user):
    headers = auth_headers(user)
    [insight] = client.get("/insights", headers=headers).json()
    # A question the person wrote isn't the insight's, so the insight is still added.
    written = client.post("/doctor-questions", json={"text": "Should I get a stool test?"}, headers=headers).json()

    made = client.post(f"/insights/{insight['id']}/question", headers=headers)

    assert made.status_code == 201
    question = made.json()
    assert question["text"] == (
        "Bloating on 5 of the 5 days I logged dairy, and on 0 of the 5 days without it. "
        "Could they be related?"
    )
    assert question["insight_id"] == insight["id"]
    assert {q["id"] for q in client.get("/doctor-questions", headers=headers).json()} == {
        written["id"], question["id"],
    }


def test_an_insight_already_on_the_list_isnt_added_twice(client, auth_headers, session, user):
    headers = auth_headers(user)
    [insight] = client.get("/insights", headers=headers).json()
    first = client.post(f"/insights/{insight['id']}/question", headers=headers).json()

    again = client.post(f"/insights/{insight['id']}/question", headers=headers)

    assert again.status_code == 200
    assert again.json() == first
    # Once it has been asked, it can be added again for the next visit.
    client.post(f"/doctor-questions/{first['id']}/done", headers=headers)
    assert client.post(f"/insights/{insight['id']}/question", headers=headers).status_code == 201
    assert len(_questions(session, user)) == 2


def test_another_users_insight_cant_become_a_question(client, auth_headers, session, user, other_user):
    [theirs] = client.get("/insights", headers=auth_headers(other_user)).json()

    response = client.post(f"/insights/{theirs['id']}/question", headers=auth_headers(user))

    assert response.status_code == 404
    assert _questions(session, user) == _questions(session, other_user) == []


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/insights"),
        ("post", f"/insights/{uuid.uuid4()}/dismiss"),
        ("post", f"/insights/{uuid.uuid4()}/question"),
    ],
)
def test_insights_need_a_signed_in_set_up_user(client, auth_headers, session, method, path):
    assert client.request(method, path).status_code == 401

    not_set_up = User(channel="in_app", timezone="Asia/Kolkata")
    session.add(not_set_up)
    session.flush()
    assert client.request(method, path, headers=auth_headers(not_set_up)).status_code == 403


def _new_user(session) -> User:
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _user_with_dairy_pattern(session) -> User:
    """Bloating on the 5 most recent days, all with dairy; none on 5 earlier
    days without it. Relative to today, because the route uses the real clock."""
    user = _new_user(session)
    start_tracking(session, user.id, ["bloating"], on=date(2026, 1, 1))
    bloating = session.scalar(select(Symptom.id).where(Symptom.key == "bloating"))
    today = local_today(user.timezone)
    for n in range(10):
        day, dairy = today - timedelta(days=n), n < 5
        session.add(DailyLog(user_id=user.id, log_date=day, checked_in_at=datetime.now(UTC), source="dashboard"))
        session.add(Meal(user_id=user.id, log_date=day, description="made-up meal",
                         tags=["dairy"] if dairy else [], source="dashboard"))
        if dairy:
            session.add(SymptomEntry(user_id=user.id, log_date=day, symptom_id=bloating, source="dashboard"))
    session.flush()
    return user


def _questions(session, user) -> list[DoctorQuestion]:
    return list(session.scalars(select(DoctorQuestion).where(DoctorQuestion.user_id == user.id)))
