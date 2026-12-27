"""Receiving a reply: saving it, then the safety rules, the drafter and the
draft check. The drafter is a fake, so no test calls the API. Runs in a
rolled-back transaction with made-up users and messages."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from app.chat import reply
from app.chat.inbox import draft_message, save_inbound
from app.chat.parse import DraftingFailed
from app.claude import DrafterNotConfigured
from app.chat.prompt import LlmReply
from app.models import Message, User
from app.packs.sync import sync
from app.safety.red_flags import DOCTOR_REPLY
from app.tracking import start_tracking

DEC_10 = date(2026, 12, 10)
# 20:30 on Dec 10 in India.
EVENING = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)
DRAFT = {"day": {"energy": 2}, "symptoms": [{"symptom_key": "bloating", "severity": 1}]}


class FakeDrafter:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, []

    def __call__(self, text, log_date, tracked):
        self.calls.append((text, log_date, tracked))
        if self.error:
            raise self.error
        return LlmReply.model_validate(self.result)


@pytest.fixture
def user(session):
    sync(session)
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=EVENING)
    session.add(user)
    session.flush()
    start_tracking(session, user.id, ["bloating", "gas"], on=date(2026, 12, 1))
    return user


def _receive(session, user, text, drafter):
    message = save_inbound(session, user, text, "in_app", now=EVENING)
    return message, draft_message(session, user, message, drafter)


def _outbound(session, user) -> list[Message]:
    return list(
        session.scalars(select(Message).where(Message.user_id == user.id, Message.direction == "outbound"))
    )


# ---------------------------------------------------------------- saving


def test_a_reply_is_saved_as_it_arrived(session, user):
    message = save_inbound(session, user, "pet phool raha tha", "in_app", now=EVENING)

    assert (message.user_id, message.direction, message.channel) == (user.id, "inbound", "in_app")
    assert (message.body, message.log_date) == ("pet phool raha tha", DEC_10)
    assert (message.parsed, message.status, message.red_flag) == (None, None, None)


def test_a_reply_after_midnight_is_saved_for_the_day_before(session, user):
    # 00:30 on Dec 11 in India.
    message = save_inbound(session, user, "late reply", "in_app", now=datetime(2026, 12, 10, 19, 0, tzinfo=UTC))
    assert message.log_date == DEC_10


# ---------------------------------------------------------------- drafting


def test_a_reply_becomes_a_pending_draft(session, user):
    drafter = FakeDrafter({"red_flag": None, "draft": DRAFT})

    message, answer = _receive(session, user, "thaka hua, thoda pet phula", drafter)

    # The drafter gets the text, the day and what this user tracks that day.
    assert drafter.calls == [("thaka hua, thoda pet phula", DEC_10, {"bloating", "gas"})]
    assert message.status == "pending"
    assert message.parsed["day"]["energy"] == 2
    assert message.parsed["symptoms"][0]["symptom_key"] == "bloating"
    assert answer.body == reply.GOT_IT


def test_our_reply_is_saved_on_the_same_channel_and_day(session, user):
    # WhatsApp is the user's channel here, so a reply hard-wired to in_app shows up.
    message = save_inbound(session, user, "theek tha", "whatsapp", now=EVENING)
    answer = draft_message(session, user, message, FakeDrafter({"red_flag": None, "draft": {}}))

    assert (answer.user_id, answer.direction, answer.channel, answer.log_date) == (
        user.id, "outbound", "whatsapp", DEC_10,
    )
    assert _outbound(session, user) == [answer]


def test_the_rules_flag_a_reply_before_the_drafter_sees_it(session, user):
    drafter = FakeDrafter({"red_flag": None, "draft": DRAFT})

    message, answer = _receive(session, user, "potty mein khoon tha", drafter)

    assert drafter.calls == []
    assert (message.red_flag, message.red_flag_by) == ("blood_in_stool", "rules")
    assert (message.parsed, message.status) == (None, None)
    assert answer.body == DOCTOR_REPLY


def test_the_drafter_can_raise_a_flag_the_rules_missed(session, user):
    message, answer = _receive(
        session, user, "kapde dheele ho gaye", FakeDrafter({"red_flag": "weight_loss", "draft": DRAFT})
    )

    assert (message.red_flag, message.red_flag_by) == ("weight_loss", "llm")
    assert (message.parsed, message.status) == (None, None)
    assert answer.body == DOCTOR_REPLY


def test_a_draft_that_confirming_would_flag_is_flagged_now(session, user):
    severe = {"symptoms": [{"symptom_key": "stomach_pain", "severity": 3}]}

    message, answer = _receive(session, user, "pet mein dard", FakeDrafter({"red_flag": None, "draft": severe}))

    assert (message.red_flag, message.red_flag_by) == ("severe_pain", "rules")
    assert (message.parsed, message.status) == (None, None)
    assert answer.body == DOCTOR_REPLY


def test_when_drafting_fails_the_reply_is_kept_without_a_draft(session, user):
    message, answer = _receive(session, user, "asdf qwerty", FakeDrafter(error=DraftingFailed("invalid draft")))

    assert message.body == "asdf qwerty"
    assert (message.parsed, message.status, message.red_flag) == (None, None, None)
    assert answer.body == reply.REPHRASE


def test_a_missing_setup_is_left_to_the_caller_with_no_reply(session, user):
    message = save_inbound(session, user, "theek tha", "in_app", now=EVENING)

    with pytest.raises(DrafterNotConfigured):
        draft_message(session, user, message, FakeDrafter(error=DrafterNotConfigured("no key")))

    assert _outbound(session, user) == []


@pytest.mark.parametrize("handled", ["drafted", "flagged", "outbound"])
def test_only_a_new_reply_can_be_drafted(session, user, handled):
    if handled == "outbound":
        _, message = _receive(session, user, "theek tha", FakeDrafter({"red_flag": None, "draft": {}}))
    else:
        text = "potty mein khoon tha" if handled == "flagged" else "theek tha"
        message, _ = _receive(session, user, text, FakeDrafter({"red_flag": None, "draft": {}}))
    drafter = FakeDrafter({"red_flag": None, "draft": DRAFT})

    with pytest.raises(ValueError, match="Only a new reply"):
        draft_message(session, user, message, drafter)
    assert drafter.calls == []
