"""Receiving a reply: saving it, then the safety rules, the drafter and the
draft check. The drafter is a fake, so no test calls the API. Runs in a
rolled-back transaction with made-up users and messages."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from app.chat import reply
from app.chat.draft import Draft
from app.chat.inbox import draft_message, save_inbound
from app.chat.parse import DraftingFailed
from app.claude import DrafterNotConfigured
from app.chat.prompt import LlmReply
from app.models import Medication, Message, User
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


def _medicine(session, user, name, **days) -> Medication:
    medicine = Medication(user_id=user.id, name=name, **days)
    session.add(medicine)
    session.flush()
    return medicine


def test_a_dose_is_matched_to_the_medicine_named_in_it(session, user):
    thyronorm = _medicine(session, user, "Thyronorm")
    _medicine(session, user, "Iron")
    drafter = FakeDrafter({"red_flag": None, "draft": {"doses": [
        {"said": "my Thyronorm", "taken": True, "part_of_day": "morning"},
        {"said": "my thyroid tablet", "taken": True},
    ]}})

    message, _ = _receive(session, user, "took my Thyronorm this morning", drafter)

    named, unnamed = message.parsed["doses"]
    assert (named["medication_id"], named["said"], named["part_of_day"]) == (str(thyronorm.id), "my Thyronorm", "morning")
    # Not guessed: the person chooses on the confirm screen.
    assert unnamed["medication_id"] is None


def test_only_medicines_taken_that_day_are_matched(session, user):
    _medicine(session, user, "Iron", stopped_on=date(2026, 12, 9))
    _medicine(session, user, "Zinc", started_on=date(2026, 12, 11))
    current = _medicine(session, user, "Metformin", started_on=DEC_10, stopped_on=DEC_10)
    drafter = FakeDrafter({"red_flag": None, "draft": {"doses": [
        {"said": "iron", "taken": True}, {"said": "zinc", "taken": True}, {"said": "metformin", "taken": False},
    ]}})

    message, _ = _receive(session, user, "iron, zinc, no metformin", drafter)

    assert [d["medication_id"] for d in message.parsed["doses"]] == [None, None, str(current.id)]


def test_another_users_medicine_is_never_matched(session, user):
    someone_else = User(channel="in_app", timezone="Asia/Kolkata", consent_at=EVENING)
    session.add(someone_else)
    session.flush()
    _medicine(session, someone_else, "Iron")
    drafter = FakeDrafter({"red_flag": None, "draft": {"doses": [{"said": "iron", "taken": True}]}})

    message, _ = _receive(session, user, "took iron", drafter)

    assert message.parsed["doses"][0]["medication_id"] is None


def test_our_reply_is_saved_on_the_same_channel_and_day(session, user):
    # WhatsApp is the user's channel here, so a reply hard-wired to in_app shows up.
    message = save_inbound(session, user, "theek tha", "whatsapp", now=EVENING)
    answer = draft_message(session, user, message, FakeDrafter({"red_flag": None, "draft": {}}))

    assert (answer.user_id, answer.direction, answer.channel, answer.log_date) == (
        user.id, "outbound", "whatsapp", DEC_10,
    )
    assert _outbound(session, user) == [answer]


def _drafted(draft: dict) -> dict:
    return Draft.model_validate(draft).model_dump(mode="json")


def test_a_red_flag_gets_the_doctor_reply_first_and_is_still_drafted(session, user):
    drafter = FakeDrafter({"red_flag": None, "draft": DRAFT})

    message, answer = _receive(session, user, "potty mein khoon tha, energy 2", drafter)

    # The rules found it, so it doesn't depend on the model, which only drafts.
    assert (message.red_flag, message.red_flag_by) == ("blood_in_stool", "rules")
    assert len(drafter.calls) == 1
    assert (message.parsed, message.status) == (_drafted(DRAFT), "pending")
    assert answer.body == reply.FLAGGED_DRAFTED
    assert answer.body.startswith(DOCTOR_REPLY)
    assert _outbound(session, user) == [answer]


def test_the_drafter_can_raise_a_flag_the_rules_missed(session, user):
    message, answer = _receive(
        session, user, "kapde dheele ho gaye", FakeDrafter({"red_flag": "weight_loss", "draft": DRAFT})
    )

    assert (message.red_flag, message.red_flag_by) == ("weight_loss", "llm")
    assert (message.parsed, message.status) == (_drafted(DRAFT), "pending")
    assert answer.body == reply.FLAGGED_DRAFTED


def test_the_drafter_can_neither_remove_nor_replace_the_rules_flag(session, user):
    for said in (None, "weight_loss"):
        message, _ = _receive(session, user, "potty mein khoon tha", FakeDrafter({"red_flag": said, "draft": DRAFT}))

        assert (message.red_flag, message.red_flag_by) == ("blood_in_stool", "rules")


def test_a_draft_that_confirming_would_flag_is_flagged_now(session, user):
    severe = {"symptoms": [{"symptom_key": "stomach_pain", "severity": 3}]}

    message, answer = _receive(session, user, "pet mein dard", FakeDrafter({"red_flag": None, "draft": severe}))

    assert (message.red_flag, message.red_flag_by) == ("severe_pain", "rules")
    assert (message.parsed, message.status) == (_drafted(severe), "pending")
    assert answer.body == reply.FLAGGED_DRAFTED


@pytest.mark.parametrize("error", [DraftingFailed("invalid draft"), DrafterNotConfigured("no key")])
def test_a_red_flag_gets_the_doctor_reply_even_when_drafting_fails(session, user, error):
    message, answer = _receive(session, user, "potty mein khoon tha", FakeDrafter(error=error))

    # The doctor reply never waits on the AI, set up or not.
    assert (message.red_flag, message.red_flag_by) == ("blood_in_stool", "rules")
    assert (message.parsed, message.status) == (None, None)
    assert answer.body == reply.FLAGGED_NOT_LOGGED
    assert answer.body.startswith(DOCTOR_REPLY)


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
