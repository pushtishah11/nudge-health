"""Check-in days as facts for insights, from made-up data in a rolled-back
transaction. Each day below tests one of the missing-data rules."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.insights.days import check_in_days, worst_severity
from app.models import DailyLog, Meal, Period, Symptom, SymptomEntry, User
from app.packs.sync import sync
from app.tracking import start_tracking, stop_tracking

DEC = {n: date(2026, 12, n) for n in range(1, 8)}


@pytest.fixture
def user(session):
    sync(session)
    return _new_user(session)


@pytest.fixture
def week(session, user):
    """Bloating tracked throughout; gas tracked Dec 1-3 (stopped on Dec 4)."""
    start_tracking(session, user.id, ["bloating", "gas"], on=DEC[1])
    stop_tracking(session, user.id, ["gas"], on=DEC[4])

    # Dec 1: bloating, a meal with dairy and wheat, stress rated 4 and 6.5
    # hours of sleep.
    _check_in(session, user, DEC[1], stress=4, sleep_hours=Decimal("6.5"))
    _symptom(session, user, DEC[1], "bloating")
    _meal(session, user, DEC[1], ["dairy", "wheat"])
    # Dec 2: nothing logged, and a meal with no tags.
    _check_in(session, user, DEC[2])
    _meal(session, user, DEC[2], [])
    # Dec 3: a day row without a check-in (e.g. from a watch), with bloating
    # a stress rating and sleep.
    session.add(DailyLog(user_id=user.id, log_date=DEC[3], sleep_hours=7, stress=5))
    _symptom(session, user, DEC[3], "bloating")
    # Dec 4: bloating logged, but no day row at all.
    _symptom(session, user, DEC[4], "bloating")
    # Dec 5: gas logged after its tracking stopped, free text, and no meals.
    _check_in(session, user, DEC[5])
    _symptom(session, user, DEC[5], "gas")
    session.add(SymptomEntry(user_id=user.id, log_date=DEC[5], other_text="itchy eyes", source="dashboard"))
    # Dec 6: a check-in after the range asked for.
    _check_in(session, user, DEC[6])
    session.flush()


def test_only_checked_in_days_in_the_range(session, user, week):
    days = check_in_days(session, user.id, DEC[1], DEC[5])

    assert [d.log_date for d in days] == [DEC[1], DEC[2], DEC[5]]


def test_a_tracked_symptom_is_present_or_absent(session, user, week):
    dec_1, dec_2, _ = check_in_days(session, user.id, DEC[1], DEC[5])

    assert dec_1.had_symptom("bloating") is True
    # Tracked and checked in but not logged: not present.
    assert dec_2.had_symptom("bloating") is False
    assert dec_2.had_symptom("gas") is False


def test_an_untracked_symptom_is_unknown_even_if_logged(session, user, week):
    *_, dec_5 = check_in_days(session, user.id, DEC[1], DEC[5])

    assert dec_5.had_symptom("gas") is None  # logged, but tracking had stopped
    assert dec_5.had_symptom("headache") is None  # never tracked


def test_free_text_symptoms_are_left_out(session, user, week):
    *_, dec_5 = check_in_days(session, user.id, DEC[1], DEC[5])

    assert dec_5.logged == {"gas"}


def test_a_meal_tag_is_only_known_on_days_with_meals(session, user, week):
    dec_1, dec_2, dec_5 = check_in_days(session, user.id, DEC[1], DEC[5])

    assert (dec_1.had_tag("dairy"), dec_1.had_tag("spicy")) == (True, False)
    # Meals were logged, none with dairy: no dairy.
    assert dec_2.had_tag("dairy") is False
    # No meals logged: we don't know.
    assert dec_5.had_tag("dairy") is None


def test_stress_is_only_known_on_days_it_was_rated(session, user, week):
    dec_1, dec_2, dec_5 = check_in_days(session, user.id, DEC[1], DEC[5])

    assert (dec_1.stress, dec_2.stress, dec_5.stress) == (4, None, None)


def test_sleep_is_only_known_on_days_it_was_given(session, user, week):
    dec_1, dec_2, dec_5 = check_in_days(session, user.id, DEC[1], DEC[5])

    # Dec 3's 7 hours had no check-in, so they aren't a day at all.
    assert (dec_1.sleep_hours, dec_2.sleep_hours, dec_5.sleep_hours) == (Decimal("6.5"), None, None)


def test_a_day_is_inside_a_recorded_period_or_not(session, user):
    # One period Dec 2-3, and one still going since Dec 6.
    _period(session, user, DEC[2], DEC[3])
    _period(session, user, DEC[6], None)
    for day in (DEC[1], DEC[2], DEC[3], DEC[4], DEC[6], DEC[7]):
        _check_in(session, user, day)
    session.flush()

    days = check_in_days(session, user.id, DEC[1], DEC[7])

    assert {d.log_date: d.in_period for d in days} == {
        DEC[1]: False,
        DEC[2]: True,  # its first day
        DEC[3]: True,  # and its last
        DEC[4]: False,  # the day after it ended
        DEC[6]: True,
        DEC[7]: True,  # still going, so up to the end of the range
    }


def test_no_periods_recorded_means_no_day_is_inside_one(session, user, week):
    assert [d.in_period for d in check_in_days(session, user.id, DEC[1], DEC[5])] == [False, False, False]


def test_another_users_data_is_not_included(session, user, week):
    other = _new_user(session)
    start_tracking(session, other.id, ["headache"], on=DEC[1])
    _symptom(session, other, DEC[2], "headache")
    _meal(session, other, DEC[2], ["spicy"])
    _check_in(session, other, DEC[3])
    _check_in(session, other, DEC[2], stress=1, sleep_hours=Decimal("4"))
    _period(session, other, DEC[1], DEC[5])
    session.flush()

    days = check_in_days(session, user.id, DEC[1], DEC[5])

    assert [d.log_date for d in days] == [DEC[1], DEC[2], DEC[5]]
    dec_2 = days[1]
    assert (dec_2.tracked, dec_2.logged, dec_2.meal_tags, dec_2.stress, dec_2.sleep_hours, dec_2.in_period) == (
        {"bloating", "gas"}, set(), set(), None, None, False
    )


def test_days_come_oldest_first_whatever_order_they_were_logged_in(session, user):
    for day, stress in ((DEC[3], 3), (DEC[1], 1), (DEC[2], 2)):
        _check_in(session, user, day, stress=stress)
    session.flush()

    days = check_in_days(session, user.id, DEC[1], DEC[3])

    assert [(d.log_date, d.stress) for d in days] == [(DEC[1], 1), (DEC[2], 2), (DEC[3], 3)]


def test_no_check_ins_means_no_days(session, user):
    assert check_in_days(session, user.id, DEC[1], DEC[7]) == []


def test_worst_severity_is_the_worst_given_each_day(session, user):
    start_tracking(session, user.id, ["bloating"], on=DEC[1])
    # Dec 1: severe then mild. Dec 2: moderate, then one without a severity.
    # Dec 3: logged with no severity at all. Dec 4: severe, but no check-in.
    for day in (DEC[1], DEC[2], DEC[3]):
        _check_in(session, user, day)
    _symptom(session, user, DEC[1], "bloating", severity=3)
    _symptom(session, user, DEC[1], "bloating", severity=1)
    _symptom(session, user, DEC[2], "bloating", severity=2)
    _symptom(session, user, DEC[2], "bloating")
    _symptom(session, user, DEC[3], "bloating")
    _symptom(session, user, DEC[4], "bloating", severity=3)
    # Free text is grouped by its words, whatever the case and spaces.
    for words, severity in ((" Itchy eyes ", 2), ("itchy EYES", 1)):
        session.add(SymptomEntry(
            user_id=user.id, log_date=DEC[1], other_text=words, severity=severity, source="dashboard"
        ))
    # Someone else's worse day changes nothing.
    other = _new_user(session)
    _check_in(session, other, DEC[3])
    _symptom(session, other, DEC[3], "bloating", severity=3)
    session.flush()

    days = check_in_days(session, user.id, DEC[1], DEC[4])

    assert worst_severity(session, user.id, days) == {
        ("bloating", DEC[1]): 3,
        ("bloating", DEC[2]): 2,
        ("bloating", DEC[3]): None,
        ("text:itchy eyes", DEC[1]): 2,
    }


def _new_user(session) -> User:
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _check_in(session, user, day, **values):
    session.add(DailyLog(
        user_id=user.id, log_date=day, checked_in_at=datetime.now(UTC), source="dashboard", **values
    ))


def _symptom(session, user, day, key, severity=None):
    symptom_id = session.scalar(select(Symptom.id).where(Symptom.key == key))
    session.add(SymptomEntry(
        user_id=user.id, log_date=day, symptom_id=symptom_id, severity=severity, source="dashboard"
    ))


def _meal(session, user, day, tags):
    session.add(Meal(user_id=user.id, log_date=day, description="made-up meal", tags=tags, source="dashboard"))


def _period(session, user, start, end):
    session.add(Period(user_id=user.id, start_date=start, end_date=end, source="dashboard"))
