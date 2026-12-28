"""Confirming and discarding drafts. Runs in a rolled-back transaction, with
the catalog synced inside it, made-up users and made-up drafts (no LLM)."""

import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.summary.build import build_summary
from app.chat.confirm import (
    NO_MEDICINE,
    NOTHING_TO_END,
    UNKNOWN_MEDICINE,
    BadDraft,
    MessageNotFound,
    NotPending,
    confirm_draft,
    discard_draft,
    not_mentioned,
)
from app.chat.draft import Draft
from app.models import (
    BowelEntry,
    DailyLog,
    Meal,
    Medication,
    MedDose,
    Message,
    Period,
    Symptom,
    SymptomEntry,
    User,
    Workout,
)
from app.periods import OVERLAPS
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
def test_a_red_flag_in_an_edit_is_recorded_and_the_draft_is_still_saved(session, user, edit, key):
    message = _reply(session, user, FULL)

    # Returned, so the caller sends the doctor reply.
    assert confirm_draft(session, user, message.id, Draft.model_validate({**FULL, **edit}), now=NOW) == key

    assert (message.red_flag, message.red_flag_by) == (key, "rules")
    assert message.status == "confirmed"
    assert _day(session, user, DEC_1) is not None
    assert _all(session, SymptomEntry, user) != [] and _all(session, Meal, user) != []


def test_a_red_flagged_draft_is_saved_with_the_flag_kept(session, user):
    flagged = {"symptoms": [{"other_text": "blood in stool"}, {"symptom_key": "stomach_pain", "severity": 3}]}
    message = _reply(session, user, flagged, red_flag="blood_in_stool")

    # Its doctor reply came when it was drafted, so there's nothing new to say.
    assert confirm_draft(session, user, message.id, now=NOW) is None

    assert (message.red_flag, message.red_flag_by, message.status) == ("blood_in_stool", "rules", "confirmed")
    saved = {(e.other_text, e.severity) for e in _all(session, SymptomEntry, user)}
    assert saved == {("blood in stool", None), (None, 3)}
    assert _day(session, user, DEC_1).message_id == message.id


def test_a_saved_red_flag_counts_like_any_day_and_is_still_listed_for_the_doctor(session, user):
    severe = {"symptoms": [{"symptom_key": "stomach_pain", "severity": 3}]}
    message = _reply(session, user, severe, red_flag="severe_pain")
    confirm_draft(session, user, message.id, now=NOW)

    summary = build_summary(session, user, DEC_1, DEC_1, today=DEC_2)

    assert summary.check_in_days == 1
    pain = next(line for line in summary.symptoms if line.label == "Stomach pain or cramps")
    assert (pain.days, pain.severity["severe"]) == (1, 1)
    assert [(flag.log_date, flag.kind) for flag in summary.red_flags] == [(DEC_1, "severe_pain")]


def test_a_refused_draft_with_a_red_flag_records_nothing(session, user):
    message = _reply(session, user, FULL)
    severe = Draft.model_validate({**FULL, "symptoms": [{"symptom_key": "stomach_pain", "severity": 3}]})

    with pytest.raises(BadDraft):
        confirm_draft(session, user, message.id, severe, log_date=date(2026, 12, 25), now=NOW)

    assert (message.red_flag, message.status) == (None, "pending")
    assert _day(session, user, DEC_1) is None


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


# ---------------------------------------------------------------- doses


def test_doses_are_saved_taken_or_not_with_the_check_in(session, user):
    thyronorm, iron = _medicine(session, user, "Thyronorm"), _medicine(session, user, "Iron")
    draft = {**FULL, "doses": [
        {"said": "my thyroid tablet", "medication_id": str(thyronorm.id), "taken": True, "part_of_day": "morning"},
        {"said": "iron", "medication_id": str(iron.id), "taken": False},
    ]}
    message = _reply(session, user, draft)

    assert confirm_draft(session, user, message.id, now=NOW) is None

    doses = _all(session, MedDose, user)
    assert {(d.medication_id, d.taken, d.part_of_day) for d in doses} == {
        (thyronorm.id, True, "morning"), (iron.id, False, None),
    }
    for dose in doses:
        assert (dose.log_date, dose.source, dose.message_id) == (DEC_1, "chat", message.id)
    assert _day(session, user, DEC_1).checked_in_at == NOW


def test_a_dose_at_a_clock_time_is_saved_in_utc(session, user):
    iron = _medicine(session, user, "Iron")
    message = _reply(session, user, {"doses": [
        {"said": "iron", "medication_id": str(iron.id), "taken": True, "clock_time": "21:00"},
    ]})

    confirm_draft(session, user, message.id, now=NOW)

    [dose] = _all(session, MedDose, user)
    # 9pm in Kolkata is 3:30pm in UTC.
    assert dose.occurred_at == datetime(2026, 12, 1, 15, 30, tzinfo=UTC)


def test_doses_move_with_the_draft(session, user):
    iron = _medicine(session, user, "Iron")
    message = _reply(session, user, {"doses": [{"said": "iron", "medication_id": str(iron.id), "taken": True}]})

    confirm_draft(session, user, message.id, log_date=DEC_2, now=NOW)

    assert [d.log_date for d in _all(session, MedDose, user)] == [DEC_2]


def test_a_medicine_not_mentioned_gets_no_dose(session, user):
    _medicine(session, user, "Iron")
    message = _reply(session, user, FULL)

    confirm_draft(session, user, message.id, now=NOW)

    # Not "not taken": not mentioned means not known.
    assert _all(session, MedDose, user) == []


def test_a_dose_with_no_medicine_chosen_is_refused_and_nothing_is_saved(session, user):
    iron = _medicine(session, user, "Iron")
    draft = {**FULL, "doses": [
        {"said": "iron", "medication_id": str(iron.id), "taken": True},
        {"said": "my tablet", "taken": True},
    ]}
    message = _reply(session, user, draft)

    with pytest.raises(BadDraft, match=NO_MEDICINE):
        confirm_draft(session, user, message.id, now=NOW)

    assert _all(session, MedDose, user) == []
    _assert_nothing_saved(session, user, message)


@pytest.mark.parametrize("whose", ["someone_else", "nobody"])
def test_a_dose_of_a_medicine_that_isnt_theirs_is_refused_and_nothing_is_saved(session, user, other_user, whose):
    mine = _medicine(session, user, "Iron")
    other = _medicine(session, other_user, "Iron").id if whose == "someone_else" else uuid.uuid4()
    draft = {**FULL, "doses": [
        {"said": "iron", "medication_id": str(mine.id), "taken": True},
        {"said": "iron", "medication_id": str(other), "taken": True},
    ]}
    message = _reply(session, user, draft)

    with pytest.raises(BadDraft, match=UNKNOWN_MEDICINE):
        confirm_draft(session, user, message.id, now=NOW)

    assert _all(session, MedDose, user) == [] and _all(session, MedDose, other_user) == []
    _assert_nothing_saved(session, user, message)


# ---------------------------------------------------------------- activity


def test_activities_are_saved_as_said_with_the_check_in(session, user):
    draft = {**FULL, "activities": [
        {"what": "evening walk", "minutes": 30, "part_of_day": "evening"},
        {"what": "yoga"},
    ]}
    message = _reply(session, user, draft)

    assert confirm_draft(session, user, message.id, now=NOW) is None

    activities = _all(session, Workout, user)
    assert {(a.type, a.duration_min, a.part_of_day) for a in activities} == {
        ("evening walk", 30, "evening"), ("yoga", None, None),
    }
    for activity in activities:
        # Never worked out from the words.
        assert activity.intensity is None
        assert (activity.log_date, activity.source, activity.message_id) == (DEC_1, "chat", message.id)
    assert _day(session, user, DEC_1).checked_in_at == NOW


def test_an_activity_at_a_clock_time_is_saved_in_utc(session, user):
    message = _reply(session, user, {"activities": [{"what": "badminton", "clock_time": "07:00"}]})

    confirm_draft(session, user, message.id, now=NOW)

    [activity] = _all(session, Workout, user)
    # 7am in Kolkata is 1:30am in UTC.
    assert activity.occurred_at == datetime(2026, 12, 1, 1, 30, tzinfo=UTC)


def test_activities_move_with_the_draft(session, user):
    message = _reply(session, user, {"activities": [{"what": "walk"}]})

    confirm_draft(session, user, message.id, log_date=DEC_2, now=NOW)

    assert [a.log_date for a in _all(session, Workout, user)] == [DEC_2]


def test_a_draft_refused_for_something_else_saves_no_activity(session, user):
    message = _reply(session, user, {"activities": [{"what": "walk"}], "doses": [{"said": "my tablet", "taken": True}]})

    with pytest.raises(BadDraft, match=NO_MEDICINE):
        confirm_draft(session, user, message.id, now=NOW)

    _assert_nothing_saved(session, user, message)


# ---------------------------------------------------------------- periods


def test_a_period_that_started_is_saved_still_going_with_the_check_in(session, user):
    message = _reply(session, user, {**FULL, "period": "started"})

    assert confirm_draft(session, user, message.id, now=NOW) is None

    [period] = _all(session, Period, user)
    assert (period.start_date, period.end_date, period.source, period.message_id) == (DEC_1, None, "chat", message.id)
    assert _day(session, user, DEC_1).checked_in_at == NOW
    assert message.status == "confirmed"


def test_a_period_moves_with_the_draft(session, user):
    message = _reply(session, user, {"period": "started"})

    confirm_draft(session, user, message.id, log_date=DEC_2, now=NOW)

    assert [p.start_date for p in _all(session, Period, user)] == [DEC_2]


def test_a_period_already_started_that_day_isnt_added_twice(session, user):
    _period(session, user, DEC_1)
    message = _reply(session, user, {"period": "started"})

    assert confirm_draft(session, user, message.id, now=NOW) is None

    [period] = _all(session, Period, user)
    assert (period.source, period.message_id) == ("dashboard", None)
    assert message.status == "confirmed"


@pytest.mark.parametrize(
    "existing",
    [
        (date(2026, 11, 28), None),  # still going
        (date(2026, 11, 28), DEC_1),  # ended that day
        (DEC_2, None),  # started after it, still going
    ],
)
def test_a_period_that_overlaps_is_refused_and_nothing_is_saved(session, user, existing):
    _period(session, user, *existing)
    message = _reply(session, user, {**FULL, "period": "started"})

    with pytest.raises(BadDraft, match=OVERLAPS):
        confirm_draft(session, user, message.id, now=NOW)

    assert [(p.start_date, p.end_date) for p in _all(session, Period, user)] == [existing]
    _assert_nothing_saved(session, user, message)


def test_a_period_that_ended_ends_the_one_still_going(session, user):
    _period(session, user, date(2026, 11, 28))
    message = _reply(session, user, {"period": "ended"})

    assert confirm_draft(session, user, message.id, now=NOW) is None

    [period] = _all(session, Period, user)
    # It keeps where it came from.
    assert (period.start_date, period.end_date, period.source, period.message_id) == (
        date(2026, 11, 28), DEC_1, "dashboard", None,
    )


def test_a_period_can_end_the_day_it_started(session, user):
    _period(session, user, DEC_1)
    message = _reply(session, user, {"period": "ended"})

    confirm_draft(session, user, message.id, now=NOW)

    assert [(p.start_date, p.end_date) for p in _all(session, Period, user)] == [(DEC_1, DEC_1)]


def test_a_period_already_ended_that_day_is_left_as_it_is(session, user):
    _period(session, user, date(2026, 11, 28), DEC_1)
    message = _reply(session, user, {"period": "ended"})

    assert confirm_draft(session, user, message.id, now=NOW) is None

    assert [(p.start_date, p.end_date) for p in _all(session, Period, user)] == [(date(2026, 11, 28), DEC_1)]


@pytest.mark.parametrize(
    "existing",
    [
        [],
        [(date(2026, 11, 20), date(2026, 11, 24))],  # ended before
        [(DEC_2, None)],  # still going, but started after that day
    ],
)
def test_ending_a_period_with_none_going_is_refused_and_nothing_is_saved(session, user, existing):
    for start, end in existing:
        _period(session, user, start, end)
    message = _reply(session, user, {**FULL, "period": "ended"})

    with pytest.raises(BadDraft, match=NOTHING_TO_END):
        confirm_draft(session, user, message.id, now=NOW)

    assert [(p.start_date, p.end_date) for p in _all(session, Period, user)] == existing
    _assert_nothing_saved(session, user, message)


def test_another_users_periods_dont_count(session, user, other_user):
    # One that ended, and one that started that day and is still going.
    _period(session, other_user, date(2026, 11, 2), date(2026, 11, 6))
    _period(session, other_user, DEC_1)
    ending = _reply(session, user, {"period": "ended"})

    with pytest.raises(BadDraft, match=NOTHING_TO_END):
        confirm_draft(session, user, ending.id, now=NOW)

    starting = _reply(session, user, {"period": "started"})
    assert confirm_draft(session, user, starting.id, now=NOW) is None
    assert [p.start_date for p in _all(session, Period, user)] == [DEC_1]
    assert {(p.start_date, p.end_date) for p in _all(session, Period, other_user)} == {
        (date(2026, 11, 2), date(2026, 11, 6)), (DEC_1, None),
    }


def test_a_draft_without_a_period_leaves_periods_alone(session, user):
    _period(session, user, date(2026, 11, 28))
    message = _reply(session, user, FULL)

    confirm_draft(session, user, message.id, now=NOW)

    assert [(p.start_date, p.end_date) for p in _all(session, Period, user)] == [(date(2026, 11, 28), None)]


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


def _medicine(session, user, name) -> Medication:
    medicine = Medication(user_id=user.id, name=name)
    session.add(medicine)
    session.flush()
    return medicine


def _period(session, user, start, end=None) -> Period:
    period = Period(user_id=user.id, start_date=start, end_date=end, source="dashboard")
    session.add(period)
    session.flush()
    return period


def _day(session, user, day) -> DailyLog | None:
    return session.scalar(select(DailyLog).where(DailyLog.user_id == user.id, DailyLog.log_date == day))


def _all(session, model, user) -> list:
    return list(session.scalars(select(model).where(model.user_id == user.id)))


def _assert_nothing_saved(session, user, message, status="pending"):
    assert session.scalar(select(func.count()).select_from(DailyLog).where(DailyLog.user_id == user.id)) == 0
    for model in (SymptomEntry, Meal, BowelEntry, MedDose, Workout):
        assert _all(session, model, user) == []
    assert message.status == status
