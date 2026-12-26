"""Confirming and discarding drafts. Runs in a rolled-back transaction, with
the catalog synced inside it, made-up users and made-up drafts (no LLM)."""

import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.chat.confirm import (
    BadDraft,
    MessageNotFound,
    NotPending,
    confirm_draft,
    discard_draft,
    not_mentioned,
)
from app.chat.draft import Draft
from app.models import BowelEntry, DailyLog, Meal, Message, Symptom, SymptomEntry, User
from app.packs.sync import sync
from app.tracking import start_tracking

DEC_1 = date(2026, 12, 1)
DEC_2 = date(2026, 12, 2)
# Noon on Dec 10 in UTC, which is evening in India.
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

FULL = {
    "day": {"energy": 3, "mood": 4, "sleep_hours": 7.5, "notes": "made-up"},
    "symptoms": [
        {"symptom_key": "bloating", "severity": 2, "part_of_day": "afternoon"},
        {"other_text": "itchy eyes"},
    ],
    "meals": [{"description": "rajma chawal", "tags": ["legumes"], "clock_time": "20:00"}],
    "bowel": [{"stool_type": 4, "part_of_day": "morning"}],
}


@pytest.fixture
def user(session):
    sync(session)
    return _new_user(session)


@pytest.fixture
def other_user(session):
    return _new_user(session)


# ---------------------------------------------------------------- saving


def test_a_confirmed_draft_saves_the_day_and_every_entry(session, user):
    message = _reply(session, user, FULL)

    assert confirm_draft(session, user, message.id, Draft.model_validate(FULL), now=NOW) is None

    log = _day(session, user, DEC_1)
    assert (log.energy, log.mood, log.sleep_hours, log.notes) == (3, 4, Decimal("7.5"), "made-up")
    assert (log.source, log.checked_in_at, log.message_id) == ("chat", NOW, message.id)

    symptoms = _all(session, SymptomEntry, user)
    bloating = session.scalar(select(Symptom.id).where(Symptom.key == "bloating"))
    assert {(s.symptom_id, s.other_text, s.severity) for s in symptoms} == {
        (bloating, None, 2),
        (None, "itchy eyes", None),
    }
    [meal] = _all(session, Meal, user)
    assert (meal.description, meal.tags) == ("rajma chawal", ["legumes"])
    [bowel] = _all(session, BowelEntry, user)
    assert bowel.stool_type == 4

    for entry in [*symptoms, meal, bowel]:
        assert (entry.log_date, entry.source, entry.message_id) == (DEC_1, "chat", message.id)

    assert (message.status, message.edited) == ("confirmed", False)


def test_leaving_out_the_draft_saves_the_stored_one(session, user):
    message = _reply(session, user, FULL)

    assert confirm_draft(session, user, message.id, now=NOW) is None

    assert _day(session, user, DEC_1).energy == 3
    assert len(_all(session, SymptomEntry, user)) == 2
    assert (message.status, message.edited) == ("confirmed", False)


def test_times_are_stored_only_as_precisely_as_they_were_given(session, user):
    message = _reply(session, user, FULL)

    confirm_draft(session, user, message.id, Draft.model_validate(FULL), now=NOW)

    # 8pm in India (UTC+5:30) is 14:30 UTC.
    [meal] = _all(session, Meal, user)
    assert (meal.part_of_day, meal.occurred_at) == (None, datetime(2026, 12, 1, 14, 30, tzinfo=UTC))
    [bowel] = _all(session, BowelEntry, user)
    assert (bowel.part_of_day, bowel.occurred_at) == ("morning", None)
    itchy = next(s for s in _all(session, SymptomEntry, user) if s.other_text)
    assert (itchy.part_of_day, itchy.occurred_at) == (None, None)


def test_an_empty_draft_is_still_a_check_in(session, user):
    message = _reply(session, user, {})

    confirm_draft(session, user, message.id, Draft(), now=NOW)

    log = _day(session, user, DEC_1)
    assert (log.checked_in_at, log.source) == (NOW, "chat")
    assert (log.energy, log.mood, log.stress, log.sleep_hours, log.notes) == (None,) * 5


def test_confirming_merges_into_a_day_that_already_has_values(session, user):
    session.add(DailyLog(
        user_id=user.id, log_date=DEC_1, mood=2, stress=4, notes="from the dashboard",
        source="dashboard", checked_in_at=NOW,
    ))
    session.flush()
    draft = {"day": {"mood": 3, "energy": 2, "notes": "and I slept badly"}}
    message = _reply(session, user, draft)

    confirm_draft(session, user, message.id, Draft.model_validate(draft), now=NOW)

    log = _day(session, user, DEC_1)
    assert (log.mood, log.energy, log.stress) == (3, 2, 4)  # given, given, kept
    assert log.notes == "from the dashboard\nand I slept badly"
    # The day's first check-in keeps how it was given.
    assert (log.source, log.message_id) == ("dashboard", None)


def test_a_catalog_symptom_the_user_does_not_track_is_still_saved(session, user):
    draft = {"symptoms": [{"symptom_key": "acne"}]}
    message = _reply(session, user, draft)

    confirm_draft(session, user, message.id, Draft.model_validate(draft), now=NOW)

    assert len(_all(session, SymptomEntry, user)) == 1


def test_an_edited_draft_is_saved_as_edited(session, user):
    message = _reply(session, user, FULL)
    edit = {**FULL, "day": {"mood": 2}}

    confirm_draft(session, user, message.id, Draft.model_validate(edit), now=NOW)

    assert message.edited is True
    assert message.parsed == Draft.model_validate(edit).model_dump(mode="json")
    assert _day(session, user, DEC_1).mood == 2


def test_the_whole_draft_can_be_moved_to_another_day(session, user):
    message = _reply(session, user, FULL)

    confirm_draft(session, user, message.id, Draft.model_validate(FULL), log_date=DEC_2, now=NOW)

    assert _day(session, user, DEC_1) is None
    assert _day(session, user, DEC_2) is not None
    assert {e.log_date for e in _all(session, SymptomEntry, user)} == {DEC_2}
    assert (message.log_date, message.edited) == (DEC_2, True)


# ---------------------------------------------------------------- refusing


def test_a_future_day_is_refused_and_nothing_is_saved(session, user):
    message = _reply(session, user, FULL)

    with pytest.raises(BadDraft):
        confirm_draft(session, user, message.id, Draft.model_validate(FULL), log_date=date(2026, 12, 11), now=NOW)

    _assert_nothing_saved(session, user, message)


def test_an_unknown_symptom_is_refused_and_nothing_is_saved(session, user):
    draft = {**FULL, "symptoms": [*FULL["symptoms"], {"symptom_key": "made_up_symptom"}]}
    message = _reply(session, user, draft)

    with pytest.raises(BadDraft, match="made_up_symptom"):
        confirm_draft(session, user, message.id, Draft.model_validate(draft), now=NOW)

    _assert_nothing_saved(session, user, message)


def test_a_draft_can_only_be_confirmed_once(session, user):
    message = _reply(session, user, FULL)
    confirm_draft(session, user, message.id, Draft.model_validate(FULL), now=NOW)

    with pytest.raises(NotPending):
        confirm_draft(session, user, message.id, Draft.model_validate(FULL), now=NOW)

    assert len(_all(session, Meal, user)) == 1


def test_a_discarded_draft_cannot_be_confirmed(session, user):
    message = _reply(session, user, FULL)
    discard_draft(session, user, message.id)

    with pytest.raises(NotPending):
        confirm_draft(session, user, message.id, Draft.model_validate(FULL), now=NOW)


def test_a_red_flagged_message_cannot_be_confirmed(session, user):
    message = _reply(session, user, None, red_flag="blood_in_stool")

    with pytest.raises(NotPending):
        confirm_draft(session, user, message.id, Draft(), now=NOW)


def test_another_users_message_is_not_found(session, user, other_user):
    message = _reply(session, user, FULL)

    with pytest.raises(MessageNotFound):
        confirm_draft(session, other_user, message.id, Draft.model_validate(FULL), now=NOW)
    with pytest.raises(MessageNotFound):
        discard_draft(session, other_user, message.id)
    with pytest.raises(MessageNotFound):
        confirm_draft(session, user, uuid.uuid4(), Draft(), now=NOW)

    _assert_nothing_saved(session, user, message)


# ---------------------------------------------------------------- red flags


@pytest.mark.parametrize(
    ("edit", "key"),
    [
        ({"day": {"notes": "there was blood in my stool"}}, "blood_in_stool"),
        ({"symptoms": [{"symptom_key": "stomach_pain", "severity": 3}]}, "severe_pain"),
    ],
)
def test_a_red_flag_in_an_edit_saves_nothing_and_is_recorded(session, user, edit, key):
    message = _reply(session, user, FULL)

    assert confirm_draft(session, user, message.id, Draft.model_validate({**FULL, **edit}), now=NOW) == key

    assert (message.red_flag, message.red_flag_by) == (key, "rules")
    assert (message.parsed, message.status) == (None, None)
    assert _day(session, user, DEC_1) is None
    assert _all(session, SymptomEntry, user) == _all(session, Meal, user) == []


# ---------------------------------------------------------------- no bowel movement


def test_no_bowel_movement_is_refused_on_a_day_with_one_logged(session, user):
    session.add(BowelEntry(user_id=user.id, log_date=DEC_1, source="dashboard"))
    session.flush()
    draft = {"day": {"no_bowel_movement": True}}
    message = _reply(session, user, draft)

    with pytest.raises(BadDraft):
        confirm_draft(session, user, message.id, Draft.model_validate(draft), now=NOW)

    assert _day(session, user, DEC_1) is None


def test_logging_a_bowel_movement_clears_no_bowel_movement(session, user):
    session.add(DailyLog(
        user_id=user.id, log_date=DEC_1, no_bowel_movement=True,
        source="dashboard", checked_in_at=NOW,
    ))
    session.flush()
    draft = {"bowel": [{"stool_type": 5}]}
    message = _reply(session, user, draft)

    confirm_draft(session, user, message.id, Draft.model_validate(draft), now=NOW)

    assert _day(session, user, DEC_1).no_bowel_movement is False


# ---------------------------------------------------------------- discarding and not mentioned


def test_discarding_writes_nothing_and_keeps_the_draft(session, user):
    message = _reply(session, user, FULL)

    discard_draft(session, user, message.id)

    assert message.status == "discarded"
    assert message.parsed is not None
    _assert_nothing_saved(session, user, message, status="discarded")
    with pytest.raises(NotPending):
        discard_draft(session, user, message.id)


def test_not_mentioned_lists_the_tracked_symptoms_the_draft_leaves_out(session, user):
    start_tracking(session, user.id, ["bloating", "fatigue", "headache"], on=DEC_1)
    start_tracking(session, user.id, ["acne"], on=DEC_2)  # not tracked yet on Dec 1

    assert not_mentioned(session, user, DEC_1, Draft.model_validate(FULL)) == ["fatigue", "headache"]


# ---------------------------------------------------------------- helpers


def _new_user(session) -> User:
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _reply(session, user, parsed, *, red_flag=None) -> Message:
    """A made-up reply from the user, waiting with a draft (or a red flag)."""
    message = Message(
        user_id=user.id, direction="inbound", channel="in_app", body="made-up reply",
        log_date=DEC_1,
        parsed=None if parsed is None else Draft.model_validate(parsed).model_dump(mode="json"),
        status=None if parsed is None else "pending",
        red_flag=red_flag, red_flag_by="rules" if red_flag else None,
    )
    session.add(message)
    session.flush()
    return message


def _day(session, user, day) -> DailyLog | None:
    return session.scalar(select(DailyLog).where(DailyLog.user_id == user.id, DailyLog.log_date == day))


def _all(session, model, user) -> list:
    return list(session.scalars(select(model).where(model.user_id == user.id)))


def _assert_nothing_saved(session, user, message, status="pending"):
    assert session.scalar(select(func.count()).select_from(DailyLog).where(DailyLog.user_id == user.id)) == 0
    for model in (SymptomEntry, Meal, BowelEntry):
        assert _all(session, model, user) == []
    assert message.status == status
