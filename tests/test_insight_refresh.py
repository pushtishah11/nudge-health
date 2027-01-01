"""Recounting and saving insights, with made-up check-ins in a rolled-back
transaction."""

import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.insights.refresh import IN_MY_WORDS, INSIGHTS, QUESTIONS, SIDES, WINDOW_DAYS, refresh
from app.models import DailyLog, Insight, Meal, Period, Symptom, SymptomEntry, User
from app.packs.sync import sync
from app.tracking import start_tracking

TODAY = date(2026, 12, 10)


@pytest.fixture
def user(session):
    sync(session)
    user = _new_user(session)
    start_tracking(session, user.id, ["bloating", "acidity"], on=date(2026, 1, 1))
    return user


@pytest.fixture
def dairy_pattern(session, user):
    """Bloating on all 5 recent days with dairy, and none of 5 days without."""
    for n in range(10):
        dairy = n < 5
        _check_in(session, user, TODAY - timedelta(days=n), bloating=dairy, tags=["dairy"] if dairy else [])
    session.flush()


def test_a_new_pattern_is_saved_and_shown(session, user, dairy_pattern):
    [shown] = refresh(session, user, today=TODAY)

    assert (shown.user_id, shown.type, shown.subject) == (user.id, "symptom_with_meal_tag", "bloating+dairy")
    assert shown.text.startswith("In the last 90 days: Bloating on 5 of the 5 days you logged dairy")
    assert shown.counts == {
        "days_with": 5, "symptom_with": 5, "days_without": 5, "symptom_without": 0, "window_days": 90,
    }
    assert _rows(session, user) == [shown]


def test_recounting_updates_the_same_row(session, user, dairy_pattern):
    [first] = refresh(session, user, today=TODAY)
    # Another dairy day, this time without bloating.
    _check_in(session, user, TODAY - timedelta(days=20), bloating=False, tags=["dairy"])
    session.flush()

    [again] = refresh(session, user, today=TODAY)

    assert again.id == first.id
    assert (again.counts["days_with"], again.counts["symptom_with"]) == (6, 5)
    assert "5 of the 6 days" in again.text
    assert len(_rows(session, user)) == 1


def test_only_the_last_90_days_count(session, user, dairy_pattern):
    # The oldest day of the pattern (9 days before TODAY) is one of the 5
    # days without dairy, so the pattern needs it inside the window.
    oldest_inside = TODAY + timedelta(days=WINDOW_DAYS - 10)  # the window starts on it
    assert [i.subject for i in refresh(session, user, today=oldest_inside)] == ["bloating+dairy"]
    # A day later it falls out: 4 days without dairy is too few.
    assert refresh(session, user, today=oldest_inside + timedelta(days=1)) == []


def test_a_pattern_that_no_longer_passes_is_removed(session, user, dairy_pattern):
    refresh(session, user, today=TODAY)
    # Bloating on the days without dairy too: 5 of 5 against 5 of 5.
    for n in range(5, 10):
        _symptom(session, user, TODAY - timedelta(days=n), "bloating")
    session.flush()

    assert refresh(session, user, today=TODAY) == []
    assert _rows(session, user) == []


def test_a_dismissed_insight_stays_dismissed(session, user, dairy_pattern):
    [insight] = refresh(session, user, today=TODAY)
    insight.dismissed_at = datetime.now(UTC)
    session.flush()

    assert refresh(session, user, today=TODAY) == []
    # Even after the pattern goes away and comes back, it's the same dismissed row.
    assert refresh(session, user, today=TODAY + timedelta(days=WINDOW_DAYS)) == []
    assert refresh(session, user, today=TODAY) == []
    assert _rows(session, user) == [insight]
    assert insight.dismissed_at is not None


def test_biggest_difference_first(session, user, dairy_pattern):
    # Acidity on 3 of the 5 dairy days, and none without: 60 points against
    # bloating's 100, so it comes second.
    for n in range(3):
        _symptom(session, user, TODAY - timedelta(days=n), "acidity")
    session.flush()

    shown = refresh(session, user, today=TODAY)

    assert [i.subject for i in shown] == ["bloating+dairy", "acidity+dairy"]


def test_another_users_insights_are_left_alone(session, user, dairy_pattern):
    other = _new_user(session)
    theirs = Insight(user_id=other.id, type="symptom_with_meal_tag", subject="gas+wheat", text="made-up", counts={})
    session.add(theirs)
    session.flush()

    refresh(session, user, today=TODAY)

    # Our refresh neither removes their row nor counts it as ours.
    assert _rows(session, other) == [theirs]
    assert [i.subject for i in _rows(session, user)] == ["bloating+dairy"]


def test_a_stress_pattern_is_saved_beside_the_meal_ones_biggest_difference_first(session, user):
    # Days 0-4 are rated 5 and days 5-9 rated 2; the even days had dairy.
    # Acidity on every day rated 5 and none rated 2 (100 points). Bloating
    # on 4 of the 5 dairy days and 1 of the 5 others (60), which is 3 of the
    # days rated 5 and 2 of those rated 2, too close to show.
    for n in range(10):
        day = TODAY - timedelta(days=n)
        session.add(DailyLog(user_id=user.id, log_date=day, checked_in_at=datetime.now(UTC), source="dashboard",
                             stress=5 if n < 5 else 2))
        dairy = n % 2 == 0
        session.add(Meal(user_id=user.id, log_date=day, description="made-up meal",
                         tags=["dairy"] if dairy else [], source="dashboard"))
        if n < 5:
            _symptom(session, user, day, "acidity")
        if n in (0, 2, 4, 6, 9):
            _symptom(session, user, day, "bloating")
    session.flush()

    shown = refresh(session, user, today=TODAY)

    assert [(row.type, row.subject) for row in shown] == [
        ("symptom_with_stress", "acidity+stress"),
        ("symptom_with_meal_tag", "bloating+dairy"),
    ]
    assert shown[0].counts == {
        "days_with": 5, "symptom_with": 5, "days_without": 5, "symptom_without": 0, "window_days": 90,
    }
    assert shown[0].text.startswith("In the last 90 days: Acidity")


def test_a_sleep_pattern_is_saved_from_the_nights_given(session, user):
    # Days 0-4 after 5.5 hours, with acidity; days 5-10 after 7 hours,
    # without. Day 11 gave no sleep and had acidity: left out.
    for n in range(12):
        day = TODAY - timedelta(days=n)
        hours = None if n == 11 else Decimal("5.5") if n < 5 else Decimal("7")
        session.add(DailyLog(user_id=user.id, log_date=day, checked_in_at=datetime.now(UTC), source="dashboard",
                             sleep_hours=hours))
        if n < 5 or n == 11:
            _symptom(session, user, day, "acidity")
    session.flush()

    [shown] = refresh(session, user, today=TODAY)

    assert (shown.type, shown.subject) == ("symptom_with_sleep", "acidity+sleep")
    assert shown.counts == {
        "days_with": 5, "symptom_with": 5, "days_without": 6, "symptom_without": 0,
        "middle_tenths": 70, "window_days": 90,
    }
    assert shown.text == (
        "In the last 90 days: Acidity or heartburn on 5 of the 5 days after you slept under 7 hours, and on "
        "0 of the 6 days after you slept 7 hours or more. A possible pattern, not proof."
    )


def test_a_period_pattern_is_saved_from_the_periods_recorded(session, user):
    # A period over days 0-4, with acidity each day; days 5-10 without.
    # Someone else's period over days 5-10 changes nothing.
    session.add(Period(user_id=user.id, start_date=TODAY - timedelta(days=4), end_date=TODAY, source="dashboard"))
    other = _new_user(session)
    session.add(Period(user_id=other.id, start_date=TODAY - timedelta(days=10), end_date=TODAY - timedelta(days=5),
                       source="dashboard"))
    for n in range(11):
        day = TODAY - timedelta(days=n)
        session.add(DailyLog(user_id=user.id, log_date=day, checked_in_at=datetime.now(UTC), source="dashboard"))
        if n < 5:
            _symptom(session, user, day, "acidity")
    session.flush()

    [shown] = refresh(session, user, today=TODAY)

    assert (shown.type, shown.subject) == ("symptom_during_period", "acidity+period")
    assert shown.counts == {
        "days_with": 5, "symptom_with": 5, "days_without": 6, "symptom_without": 0, "window_days": 90,
    }
    assert shown.text == (
        "In the last 90 days: Acidity or heartburn on 5 of the 5 days in a period you recorded, and on "
        "0 of the 6 other days. A possible pattern, not proof."
    )


def test_someone_elses_check_ins_dont_count(session, user, dairy_pattern):
    other = _new_user(session)
    start_tracking(session, other.id, ["bloating"], on=date(2026, 1, 1))
    session.flush()

    assert refresh(session, other, today=TODAY) == []


def _new_user(session) -> User:
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _check_in(session, user, day, *, bloating, tags):
    session.add(DailyLog(user_id=user.id, log_date=day, checked_in_at=datetime.now(UTC), source="dashboard"))
    session.add(Meal(user_id=user.id, log_date=day, description="made-up meal", tags=tags, source="dashboard"))
    if bloating:
        _symptom(session, user, day, "bloating")


def _symptom(session, user, day, key):
    symptom_id = session.scalar(select(Symptom.id).where(Symptom.key == key))
    session.add(SymptomEntry(user_id=user.id, log_date=day, symptom_id=symptom_id, source="dashboard"))


def _rows(session, user) -> list[Insight]:
    return list(session.scalars(select(Insight).where(Insight.user_id == user.id)))


def test_every_insight_type_has_its_question_its_sentence_in_my_words_and_its_sides():
    # A new type can't reach Patterns without a question for the doctor, a
    # sentence for the summary, which speaks as the person, and the labels
    # for its bars.
    types = {sys.modules[find.__module__].TYPE for find in INSIGHTS}

    assert set(QUESTIONS) == types
    assert set(IN_MY_WORDS) == types
    assert set(SIDES) == types
