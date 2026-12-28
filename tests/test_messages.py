"""The chat endpoints, through the real app, with made-up users and messages.

The drafter is replaced by a fake, so no test calls the API. Each test runs
in a rolled-back transaction (see conftest.py), so the routes' commits are
undone afterwards.
"""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.deps import get_session
from app.api.messages import DAILY_LIMIT, get_drafter
from app.chat import reply
from app.chat.confirm import NO_MEDICINE, NOTHING_TO_END
from app.chat.parse import DraftingFailed
from app.claude import DrafterNotConfigured
from app.chat.prompt import LlmReply
from app.dates import check_in_day
from app.main import app
from app.models import DailyLog, Message, SymptomEntry, User
from app.packs.sync import sync
from app.safety.red_flags import DOCTOR_REPLY
from app.tracking import start_tracking

DRAFT = {"day": {"energy": 2}, "symptoms": [{"symptom_key": "bloating", "severity": 1}]}


class FakeDrafter:
    def __init__(self):
        self.result = {"red_flag": None, "draft": DRAFT}
        self.error = None
        self.calls = []

    def __call__(self, text, log_date, tracked):
        self.calls.append((text, log_date, tracked))
        if self.error:
            raise self.error
        return LlmReply.model_validate(self.result)


@pytest.fixture
def drafter():
    return FakeDrafter()


@pytest.fixture
def client(session, drafter):
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_drafter] = lambda: drafter
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(session):
    sync(session)
    user = _new_user(session)
    start_tracking(session, user.id, ["bloating", "gas"], on=date(2026, 1, 1))
    return user


@pytest.fixture
def other_user(session):
    return _new_user(session)


@pytest.fixture
def today():
    return check_in_day("Asia/Kolkata")


# ---------------------------------------------------------------- sending


def test_a_reply_comes_back_as_a_draft_to_confirm(client, auth_headers, user, drafter, today):
    sent = client.post("/messages", json={"text": "thaka hua, thoda pet phula"}, headers=auth_headers(user))

    assert sent.status_code == 201
    message, answer = sent.json()["message"], sent.json()["reply"]
    assert drafter.calls == [("thaka hua, thoda pet phula", today, {"bloating", "gas"})]
    assert (message["direction"], message["body"], message["log_date"]) == (
        "inbound", "thaka hua, thoda pet phula", today.isoformat(),
    )
    assert message["status"] == "pending"
    assert message["draft"]["day"]["energy"] == 2
    # Tracked but not mentioned: confirming will count it as not present.
    assert message["not_mentioned"] == ["gas"]
    assert (answer["direction"], answer["body"], answer["draft"]) == ("outbound", reply.GOT_IT, None)


def test_a_red_flag_gets_the_doctor_reply_and_a_draft_to_confirm(client, auth_headers, user, drafter):
    sent = client.post("/messages", json={"text": "potty mein khoon tha"}, headers=auth_headers(user))

    assert sent.status_code == 201
    message = sent.json()["message"]
    assert (message["red_flag"], message["status"]) == ("blood_in_stool", "pending")
    assert message["draft"]["day"]["energy"] == 2
    assert message["not_mentioned"] == ["gas"]
    assert sent.json()["reply"]["body"].startswith(DOCTOR_REPLY)
    assert sent.json()["reply"]["body"] == reply.FLAGGED_DRAFTED


def test_a_red_flag_gets_the_doctor_reply_even_without_a_drafter(client, auth_headers, user, drafter):
    drafter.error = DrafterNotConfigured("no key")

    sent = client.post("/messages", json={"text": "potty mein khoon tha"}, headers=auth_headers(user))

    assert sent.status_code == 201
    assert sent.json()["message"]["draft"] is None
    assert sent.json()["reply"]["body"] == reply.FLAGGED_NOT_LOGGED


def test_a_failed_draft_asks_to_say_it_another_way(client, auth_headers, user, drafter):
    drafter.error = DraftingFailed("invalid draft")

    sent = client.post("/messages", json={"text": "asdf qwerty"}, headers=auth_headers(user))

    assert sent.status_code == 201
    assert sent.json()["message"]["draft"] is None
    assert sent.json()["reply"]["body"] == reply.REPHRASE


def test_the_message_is_committed_before_the_drafter_runs(client, auth_headers, session, user, drafter, monkeypatch):
    # Tests roll everything back, so a missing commit can't be seen in the
    # database. Instead, record how many drafter calls had happened at each commit.
    commits = []
    commit = session.commit
    monkeypatch.setattr(session, "commit", lambda: (commits.append(len(drafter.calls)), commit()))

    client.post("/messages", json={"text": "theek tha"}, headers=auth_headers(user))

    assert commits == [0, 1]


def test_without_a_drafter_the_message_is_still_kept(client, auth_headers, session, user, drafter):
    drafter.error = DrafterNotConfigured("no key")

    sent = client.post("/messages", json={"text": "theek tha"}, headers=auth_headers(user))

    assert sent.status_code == 503
    assert "Your message is saved" in sent.json()["detail"]
    assert [(m.direction, m.body) for m in _messages(session, user)] == [("inbound", "theek tha")]


@pytest.mark.parametrize(
    "body",
    [{}, {"text": ""}, {"text": "   \n"}, {"text": "x" * 2001}, {"text": "hi", "user_id": "someone"}],
    ids=["missing", "empty", "blank", "too_long", "extra_field"],
)
def test_bad_messages_are_refused_and_not_saved(client, auth_headers, session, user, drafter, body):
    assert client.post("/messages", json=body, headers=auth_headers(user)).status_code == 422
    assert _messages(session, user) == []
    assert drafter.calls == []


def test_after_the_daily_limit_nothing_is_saved_or_drafted(client, auth_headers, session, user, other_user, drafter):
    long_ago = datetime.now(UTC) - timedelta(days=2)
    for _ in range(DAILY_LIMIT - 1):
        _add(session, user)
    _add(session, user, created_at=long_ago)  # older than a day: doesn't count
    _add(session, other_user)  # someone else's: doesn't count
    _add(session, user, direction="outbound")  # our replies don't count

    headers = auth_headers(user)
    assert client.post("/messages", json={"text": "one more"}, headers=headers).status_code == 201
    refused = client.post("/messages", json={"text": "and another"}, headers=headers)

    assert refused.status_code == 429
    assert len(drafter.calls) == 1
    assert session.scalar(select(func.count()).select_from(Message).where(Message.body == "and another")) == 0


# ---------------------------------------------------------------- reading


def test_the_conversation_is_newest_first(client, auth_headers, session, user, other_user):
    start = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
    later = start + timedelta(minutes=5)
    # Each message and our reply share a timestamp. They are added in opposite
    # orders, so the right order can't come from insertion order by luck.
    _add(session, user, body="first", created_at=start)
    _add(session, user, body="reply to first", direction="outbound", created_at=start)
    _add(session, user, body="reply to second", direction="outbound", created_at=later)
    _add(session, user, body="second", created_at=later)
    _add(session, other_user, body="someone else's", created_at=start)

    listed = client.get("/messages", headers=auth_headers(user)).json()

    assert [m["body"] for m in listed] == ["reply to second", "second", "reply to first", "first"]


def test_the_conversation_pages_backwards(client, auth_headers, session, user):
    start = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
    for minutes in range(5):
        _add(session, user, body=f"m{minutes}", created_at=start + timedelta(minutes=minutes))
    headers = auth_headers(user)

    page = client.get("/messages", params={"limit": 2}, headers=headers).json()
    assert [m["body"] for m in page] == ["m4", "m3"]
    older = client.get("/messages", params={"limit": 2, "before": page[-1]["created_at"]}, headers=headers)
    assert [m["body"] for m in older.json()] == ["m2", "m1"]


def test_a_pending_draft_shows_in_the_conversation(client, auth_headers, user):
    headers = auth_headers(user)
    client.post("/messages", json={"text": "thoda pet phula"}, headers=headers)

    [answer, message] = client.get("/messages", headers=headers).json()

    assert (message["status"], message["not_mentioned"]) == ("pending", ["gas"])
    assert answer["body"] == reply.GOT_IT


# ---------------------------------------------------------------- confirming


def test_confirming_saves_the_draft_as_shown(client, auth_headers, session, user, today):
    headers = auth_headers(user)
    message_id = _send(client, headers)

    confirmed = client.post(f"/messages/{message_id}/confirm", json={}, headers=headers)

    assert confirmed.status_code == 200
    message = confirmed.json()["message"]
    assert (message["status"], message["edited"], message["not_mentioned"]) == ("confirmed", False, None)
    assert confirmed.json()["reply"]["body"] == reply.SAVED
    day = session.scalar(select(DailyLog).where(DailyLog.user_id == user.id))
    assert (day.log_date, day.energy, day.source) == (today, 2, "chat")


def test_confirming_an_edited_draft_for_another_day(client, auth_headers, session, user, today):
    headers = auth_headers(user)
    message_id = _send(client, headers)
    yesterday = today - timedelta(days=1)
    edited = {"day": {"energy": 4}}

    confirmed = client.post(
        f"/messages/{message_id}/confirm",
        json={"draft": edited, "log_date": yesterday.isoformat()},
        headers=headers,
    )

    assert confirmed.status_code == 200
    message = confirmed.json()["message"]
    assert (message["edited"], message["log_date"], message["draft"]["day"]["energy"]) == (
        True, yesterday.isoformat(), 4,
    )
    assert confirmed.json()["reply"]["log_date"] == yesterday.isoformat()
    day = session.scalar(select(DailyLog).where(DailyLog.user_id == user.id))
    assert (day.log_date, day.energy) == (yesterday, 4)


def test_a_draft_edited_into_a_red_flag_is_saved_with_the_doctor_reply(client, auth_headers, session, user):
    headers = auth_headers(user)
    message_id = _send(client, headers)
    severe = {"symptoms": [{"symptom_key": "stomach_pain", "severity": 3}]}

    confirmed = client.post(f"/messages/{message_id}/confirm", json={"draft": severe}, headers=headers)

    assert confirmed.status_code == 200
    message = confirmed.json()["message"]
    assert (message["red_flag"], message["status"]) == ("severe_pain", "confirmed")
    assert confirmed.json()["reply"]["body"] == reply.FLAGGED_SAVED
    assert confirmed.json()["reply"]["body"].startswith(DOCTOR_REPLY)
    assert session.scalar(select(SymptomEntry.severity).where(SymptomEntry.user_id == user.id)) == 3


def test_a_red_flagged_draft_can_be_saved(client, auth_headers, session, user):
    headers = auth_headers(user)
    sent = client.post("/messages", json={"text": "potty mein khoon tha"}, headers=headers).json()

    confirmed = client.post(f"/messages/{sent['message']['id']}/confirm", json={}, headers=headers)

    assert confirmed.status_code == 200
    assert (confirmed.json()["message"]["red_flag"], confirmed.json()["message"]["status"]) == (
        "blood_in_stool", "confirmed",
    )
    # The doctor reply came with the draft; saving it just says so.
    assert confirmed.json()["reply"]["body"] == reply.SAVED
    assert session.scalar(select(DailyLog).where(DailyLog.user_id == user.id)) is not None


def test_a_draft_that_cant_be_saved_is_refused(client, auth_headers, user, today):
    headers = auth_headers(user)
    message_id = _send(client, headers)
    tomorrow = (today + timedelta(days=2)).isoformat()

    future = client.post(f"/messages/{message_id}/confirm", json={"log_date": tomorrow}, headers=headers)
    unknown = client.post(
        f"/messages/{message_id}/confirm",
        json={"draft": {"symptoms": [{"symptom_key": "sneezing"}]}},
        headers=headers,
    )
    bad_shape = client.post(f"/messages/{message_id}/confirm", json={"draft": {"day": {"energy": 9}}}, headers=headers)
    # No period is going, so there's none to end.
    no_period = client.post(f"/messages/{message_id}/confirm", json={"draft": {"period": "ended"}}, headers=headers)
    no_medicine = client.post(
        f"/messages/{message_id}/confirm",
        json={"draft": {"doses": [{"said": "my tablet", "taken": True}]}},
        headers=headers,
    )

    assert [r.status_code for r in (future, unknown, bad_shape, no_period, no_medicine)] == [422] * 5
    assert no_period.json()["detail"] == NOTHING_TO_END
    assert no_medicine.json()["detail"] == NO_MEDICINE
    assert client.get("/messages", headers=headers).json()[1]["status"] == "pending"


@pytest.mark.parametrize("action", ["confirm", "discard"])
def test_a_draft_can_only_be_handled_once(client, auth_headers, user, action):
    headers = auth_headers(user)
    message_id = _send(client, headers)
    assert client.post(f"/messages/{message_id}/{action}", json={}, headers=headers).status_code in (200, 204)

    for again in ("confirm", "discard"):
        assert client.post(f"/messages/{message_id}/{again}", json={}, headers=headers).status_code == 409


def test_messages_without_a_draft_cant_be_confirmed(client, auth_headers, user, drafter):
    headers = auth_headers(user)
    drafter.error = DraftingFailed("invalid draft")
    sent = client.post("/messages", json={"text": "asdf qwerty"}, headers=headers).json()

    for message_id in (sent["message"]["id"], sent["reply"]["id"]):
        assert client.post(f"/messages/{message_id}/confirm", json={}, headers=headers).status_code == 409
        assert client.post(f"/messages/{message_id}/discard", headers=headers).status_code == 409


# ---------------------------------------------------------------- discarding


def test_discarding_saves_nothing(client, auth_headers, session, user):
    headers = auth_headers(user)
    message_id = _send(client, headers)

    assert client.post(f"/messages/{message_id}/discard", headers=headers).status_code == 204

    [_, message] = client.get("/messages", headers=headers).json()
    assert (message["status"], message["not_mentioned"]) == ("discarded", None)
    assert session.scalar(select(DailyLog).where(DailyLog.user_id == user.id)) is None


# ---------------------------------------------------------------- privacy


@pytest.mark.parametrize("action", ["confirm", "discard"])
def test_another_users_draft_is_not_found(client, auth_headers, session, user, other_user, action):
    message_id = _send(client, auth_headers(user))

    response = client.post(f"/messages/{message_id}/{action}", json={}, headers=auth_headers(other_user))

    assert response.status_code == 404
    assert client.get("/messages", headers=auth_headers(user)).json()[1]["status"] == "pending"


@pytest.mark.parametrize("action", ["confirm", "discard"])
def test_an_unknown_message_is_not_found(client, auth_headers, user, action):
    response = client.post(f"/messages/{uuid.uuid4()}/{action}", json={}, headers=auth_headers(user))
    assert response.status_code == 404


def test_another_users_conversation_is_not_listed(client, auth_headers, user, other_user):
    _send(client, auth_headers(user))
    assert client.get("/messages", headers=auth_headers(other_user)).json() == []


@pytest.mark.parametrize(
    ("method", "path"),
    [("post", "/messages"), ("get", "/messages"),
     ("post", f"/messages/{uuid.uuid4()}/confirm"), ("post", f"/messages/{uuid.uuid4()}/discard")],
)
def test_chat_needs_a_signed_in_set_up_user(client, auth_headers, session, drafter, method, path):
    assert client.request(method, path, json={"text": "hi"}).status_code == 401

    not_set_up = User(channel="in_app", timezone="Asia/Kolkata")
    session.add(not_set_up)
    session.flush()
    response = client.request(method, path, json={"text": "hi"}, headers=auth_headers(not_set_up))
    assert response.status_code == 403
    assert drafter.calls == []


# ---------------------------------------------------------------- helpers


def _new_user(session) -> User:
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _send(client, headers) -> str:
    """Send a made-up reply and return the id of the message holding its draft."""
    sent = client.post("/messages", json={"text": "thaka hua, thoda pet phula"}, headers=headers)
    assert sent.json()["message"]["status"] == "pending"
    return sent.json()["message"]["id"]


def _add(session, user, *, body="made-up", direction="inbound", created_at=None) -> Message:
    message = Message(
        user_id=user.id, direction=direction, channel="in_app", body=body,
        log_date=date(2026, 12, 1), created_at=created_at or datetime.now(UTC),
    )
    session.add(message)
    session.flush()
    return message


def _messages(session, user) -> list[Message]:
    return list(session.scalars(select(Message).where(Message.user_id == user.id)))
