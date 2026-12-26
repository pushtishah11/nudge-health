"""The doctor-question endpoints, through the real app, with made-up users
and questions in a rolled-back transaction."""

import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_session
from app.api.doctor_questions import MAX_LENGTH
from app.main import app
from app.models import DoctorQuestion, User


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(session):
    return _new_user(session)


@pytest.fixture
def theirs(session):
    """Another user's open question."""
    question = DoctorQuestion(user_id=_new_user(session).id, text="Someone else's question.")
    session.add(question)
    session.flush()
    return question


def test_a_question_is_added_and_listed(client, auth_headers, user):
    headers = auth_headers(user)

    added = client.post("/doctor-questions", json={"text": "  Should I get a stool test? "}, headers=headers)

    assert added.status_code == 201
    question = added.json()
    assert (question["text"], question["insight_id"], question["done_at"]) == (
        "Should I get a stool test?", None, None,
    )
    assert client.get("/doctor-questions", headers=headers).json() == [question]


@pytest.mark.parametrize("body", [{"text": "   "}, {"text": "x" * (MAX_LENGTH + 1)}, {"text": "ok", "extra": 1}, {}])
def test_a_bad_question_is_refused(client, auth_headers, session, user, body):
    response = client.post("/doctor-questions", json=body, headers=auth_headers(user))

    assert response.status_code == 422
    assert _rows(session, user) == []


def test_open_questions_come_first(client, auth_headers, session, user):
    # Ids in the opposite order to the times, so only the times can sort them.
    for n, (text, written, done) in enumerate([
        ("Asked first.", 1, 3),
        ("Asked last.", 2, 4),
        ("Open, newer.", 6, None),
        ("Open, older.", 5, None),
    ]):
        session.add(DoctorQuestion(
            id=uuid.UUID(int=n + 1), user_id=user.id, text=text,
            created_at=_dec(written), done_at=_dec(done) if done else None,
        ))
    session.flush()

    listed = client.get("/doctor-questions", headers=auth_headers(user)).json()

    assert [q["text"] for q in listed] == ["Open, older.", "Open, newer.", "Asked last.", "Asked first."]


def test_a_question_is_edited(client, auth_headers, session, user):
    headers = auth_headers(user)
    question = client.post("/doctor-questions", json={"text": "Draft wording"}, headers=headers).json()

    edited = client.patch(f"/doctor-questions/{question['id']}", json={"text": "Better wording"}, headers=headers)

    assert edited.status_code == 200
    assert edited.json()["text"] == "Better wording"
    assert [row.text for row in _rows(session, user)] == ["Better wording"]
    assert client.patch(f"/doctor-questions/{question['id']}", json={"text": " "}, headers=headers).status_code == 422


def test_a_question_is_marked_as_asked_once(client, auth_headers, session, user):
    headers = auth_headers(user)
    question = client.post("/doctor-questions", json={"text": "Is this related?"}, headers=headers).json()

    done = client.post(f"/doctor-questions/{question['id']}/done", headers=headers)

    assert done.status_code == 200
    assert done.json()["done_at"] is not None
    [row] = _rows(session, user)
    first_done_at = row.done_at
    # Marking it again keeps the first time.
    assert client.post(f"/doctor-questions/{question['id']}/done", headers=headers).status_code == 200
    session.refresh(row)
    assert row.done_at == first_done_at


def test_a_question_is_deleted(client, auth_headers, session, user):
    headers = auth_headers(user)
    question = client.post("/doctor-questions", json={"text": "Not needed after all"}, headers=headers).json()

    assert client.delete(f"/doctor-questions/{question['id']}", headers=headers).status_code == 204
    assert _rows(session, user) == []
    assert client.delete(f"/doctor-questions/{question['id']}", headers=headers).status_code == 404


def test_each_user_sees_only_their_own(client, auth_headers, user, theirs):
    assert client.get("/doctor-questions", headers=auth_headers(user)).json() == []


@pytest.mark.parametrize(("method", "path", "body"), [
    ("patch", "/doctor-questions/{id}", {"text": "Changed by someone else"}),
    ("post", "/doctor-questions/{id}/done", None),
    ("delete", "/doctor-questions/{id}", None),
])
def test_another_users_question_is_not_found(client, auth_headers, session, user, theirs, method, path, body):
    response = client.request(method, path.format(id=theirs.id), json=body, headers=auth_headers(user))

    assert response.status_code == 404
    session.refresh(theirs)
    assert (theirs.text, theirs.done_at) == ("Someone else's question.", None)


@pytest.mark.parametrize(("method", "path"), [
    ("get", "/doctor-questions"),
    ("post", "/doctor-questions"),
    ("patch", f"/doctor-questions/{uuid.uuid4()}"),
    ("post", f"/doctor-questions/{uuid.uuid4()}/done"),
    ("delete", f"/doctor-questions/{uuid.uuid4()}"),
])
def test_questions_need_a_signed_in_set_up_user(client, auth_headers, session, method, path):
    body = {"text": "A question"} if method in ("post", "patch") else None
    assert client.request(method, path, json=body).status_code == 401

    not_set_up = User(channel="in_app", timezone="Asia/Kolkata")
    session.add(not_set_up)
    session.flush()
    assert client.request(method, path, json=body, headers=auth_headers(not_set_up)).status_code == 403
    assert _rows(session, not_set_up) == []


def _new_user(session) -> User:
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _dec(day: int) -> datetime:
    return datetime(2026, 12, day, 12, tzinfo=UTC)


def _rows(session, user) -> list[DoctorQuestion]:
    return list(session.scalars(select(DoctorQuestion).where(DoctorQuestion.user_id == user.id)))
