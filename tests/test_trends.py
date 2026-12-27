"""Day-by-day trends, from made-up data in a rolled-back transaction. Each
day below tests one of the missing-data rules."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from app.models import BowelEntry, DailyLog, MedDose, Medication, Period, Symptom, SymptomEntry, User, Workout
from app.packs.sync import sync
from app.tracking import start_tracking, stop_tracking
from app.trends import build_trends

DEC = {n: date(2026, 12, n) for n in range(1, 8)}


@pytest.fixture
def user(session):
    sync(session)
    return _new_user(session)


@pytest.fixture
def week(session, user):
    """Bloating tracked throughout; gas tracked Dec 1-3 (stopped on Dec 4);
    burping tracked throughout but never logged; nausea tracked only from
    Dec 6, after the range."""
    start_tracking(session, user.id, ["bloating", "burping", "gas"], on=DEC[1])
    stop_tracking(session, user.id, ["gas"], on=DEC[4])
    start_tracking(session, user.id, ["nausea"], on=DEC[6])

    # Dec 1: ratings, sleep, bloating twice (mild, severe), three bowel movements.
    _check_in(session, user, DEC[1], energy=3, mood=4, stress=2, sleep_hours=7.5)
    _symptom(session, user, DEC[1], "bloating", severity=1)
    _symptom(session, user, DEC[1], "bloating", severity=3)
    for stool_type in (6, None, 4):
        _bowel(session, user, DEC[1], stool_type)
    # Dec 2: nothing logged, and no bowel movement, said so.
    _check_in(session, user, DEC[2], no_bowel_movement=True)
    # Dec 3: a day row without a check-in (e.g. from a watch), and entries.
    session.add(DailyLog(user_id=user.id, log_date=DEC[3], energy=5, sleep_hours=8))
    _symptom(session, user, DEC[3], "bloating", severity=2)
    _bowel(session, user, DEC[3], 3)
    # Dec 4: nothing at all.
    # Dec 5: bloating with no severity, gas after its tracking stopped, free text.
    _check_in(session, user, DEC[5])
    _symptom(session, user, DEC[5], "bloating")
    _symptom(session, user, DEC[5], "gas", severity=2)
    session.add(SymptomEntry(user_id=user.id, log_date=DEC[5], other_text="itchy eyes", source="dashboard"))
    session.flush()


def test_every_date_is_listed_and_only_check_ins_say_so(session, user, week):
    trends = build_trends(session, user, DEC[1], DEC[5])

    assert (trends.start, trends.end) == (DEC[1], DEC[5])
    assert [(d.log_date, d.checked_in) for d in trends.days] == [
        (DEC[1], True), (DEC[2], True), (DEC[3], False), (DEC[4], False), (DEC[5], True),
    ]


def test_a_check_in_day_carries_its_values(session, user, week):
    dec_1, dec_2, *_ = build_trends(session, user, DEC[1], DEC[5]).days

    assert (dec_1.energy, dec_1.mood, dec_1.stress, dec_1.sleep_hours) == (3, 4, 2, 7.5)
    assert (dec_1.no_bowel_movement, dec_1.bowel_types) == (False, [4, 6, None])
    assert (dec_2.energy, dec_2.sleep_hours, dec_2.no_bowel_movement, dec_2.bowel_types) == (None, None, True, [])


def test_a_day_without_a_check_in_carries_nothing(session, user, week):
    dec_3 = build_trends(session, user, DEC[1], DEC[5]).days[2]

    assert (dec_3.energy, dec_3.mood, dec_3.stress, dec_3.sleep_hours) == (None, None, None, None)
    assert (dec_3.no_bowel_movement, dec_3.bowel_types) == (False, [])


def test_days_inside_a_recorded_period_say_so(session, user):
    # One that started before the range and runs into it, and a one-day one.
    _period(session, user, date(2026, 11, 28), DEC[2])
    _period(session, user, DEC[4], DEC[4])

    days = build_trends(session, user, DEC[1], DEC[5], today=DEC[7]).days

    # Whether or not there was a check-in that day.
    assert [d.period for d in days] == [True, True, False, True, False]


def test_a_period_still_going_runs_up_to_today(session, user):
    _period(session, user, DEC[3])

    days = build_trends(session, user, DEC[1], DEC[6], today=DEC[5]).days

    assert [d.period for d in days] == [False, False, True, True, True, False]


def test_symptoms_are_present_absent_or_unknown(session, user, week):
    bloating, burping, gas = build_trends(session, user, DEC[1], DEC[5]).symptoms

    assert (bloating.key, bloating.label, gas.key, gas.label) == ("bloating", "Bloating", "gas", "Gas")
    assert [(d.log_date, d.present, d.worst) for d in bloating.days] == [
        (DEC[1], True, 3),  # the worst of mild and severe
        (DEC[2], False, None),  # tracked and checked in, not logged
        (DEC[3], None, None),  # logged, but no check-in
        (DEC[4], None, None),
        (DEC[5], True, None),  # no severity given
    ]
    # Tracked until Dec 4, so logged on Dec 5 it's unknown, like insights.
    assert [d.present for d in gas.days] == [False, False, None, None, None]
    assert [d.worst for d in gas.days] == [None] * 5
    # Tracked and never logged: not present on every check-in day.
    assert [d.present for d in burping.days] == [False, False, None, None, False]


def test_only_symptoms_tracked_on_a_check_in_day_have_a_row(session, user, week):
    # Nausea is tracked only after the range; free text has no key to line up by.
    keys = [s.key for s in build_trends(session, user, DEC[1], DEC[5]).symptoms]

    assert keys == ["bloating", "burping", "gas"]


def test_a_medicines_days_are_taken_not_taken_or_unknown(session, user, week):
    thyronorm = _medicine(session, user, "Thyronorm", dose="50 mcg")
    _dose(session, user, thyronorm, DEC[1], taken=True)
    # Two said that day, one taken and one not.
    _dose(session, user, thyronorm, DEC[2], taken=True)
    _dose(session, user, thyronorm, DEC[2], taken=False)
    _dose(session, user, thyronorm, DEC[2], taken=True)
    # A dose on a day without a check-in isn't counted, like everything else.
    _dose(session, user, thyronorm, DEC[3], taken=True)
    _dose(session, user, thyronorm, DEC[5], taken=False)

    [row] = build_trends(session, user, DEC[1], DEC[5]).medicines

    assert (row.id, row.name, row.dose) == (thyronorm.id, "Thyronorm", "50 mcg")
    assert [(d.log_date, d.taken, d.not_taken) for d in row.days] == [
        (DEC[1], 1, 0),
        (DEC[2], 2, 1),
        (DEC[3], 0, 0),
        (DEC[4], 0, 0),
        (DEC[5], 0, 1),
    ]


def test_a_check_in_days_activities_are_as_said(session, user, week):
    _activity(session, user, DEC[1], "yoga")
    _activity(session, user, DEC[1], "evening walk", minutes=30)
    _activity(session, user, DEC[1], "evening walk", minutes=10)
    _activity(session, user, DEC[1], "evening walk")
    _activity(session, user, DEC[5], "gym gayi", minutes=45)
    # An activity on a day without a check-in isn't counted, like everything else.
    _activity(session, user, DEC[3], "badminton", minutes=60)
    session.flush()

    days = build_trends(session, user, DEC[1], DEC[5]).days

    # By their words, then minutes, with "not said" last, the same every time.
    assert [(a.what, a.minutes) for a in days[0].activities] == [
        ("evening walk", 10), ("evening walk", 30), ("evening walk", None), ("yoga", None),
    ]
    assert [[(a.what, a.minutes) for a in d.activities] for d in days[1:]] == [
        [], [], [], [("gym gayi", 45)],
    ]


def test_only_medicines_with_a_dose_in_the_range_have_a_row_in_the_medicines_pages_order(session, user, week):
    stopped = _medicine(session, user, "Iron", stopped_on=DEC[3])
    taking = _medicine(session, user, "vitamin D")
    _medicine(session, user, "Metformin")  # no dose said at all
    outside = _medicine(session, user, "Inositol")
    for medicine in (stopped, taking):
        _dose(session, user, medicine, DEC[1], taken=True)
    _check_in(session, user, DEC[7])
    _dose(session, user, outside, DEC[7], taken=True)

    names = [m.name for m in build_trends(session, user, DEC[1], DEC[5]).medicines]

    # Still taken first, then stopped, as the Medicines page lists them.
    assert names == ["vitamin D", "Iron"]


def test_another_users_data_is_not_included(session, user, week):
    # Someone else's check-ins, on a day this user checked in and one they didn't.
    someone_else = _new_user(session)
    start_tracking(session, someone_else.id, ["nausea"], on=DEC[1])
    for day in (DEC[1], DEC[4]):
        _check_in(session, someone_else, day, energy=1, sleep_hours=4)
        _symptom(session, someone_else, day, "nausea", severity=3)
        _bowel(session, someone_else, day, 7)
    _period(session, someone_else, DEC[1], DEC[5])
    _activity(session, someone_else, DEC[1], "walk", minutes=20)
    _dose(session, someone_else, _medicine(session, someone_else, "Thyronorm"), DEC[1], taken=True)
    # A row of theirs naming this user's medicine still isn't this user's.
    _dose(session, someone_else, _medicine(session, user, "Iron"), DEC[1], taken=True)
    session.flush()

    trends = build_trends(session, user, DEC[1], DEC[5])

    dec_1, dec_4 = trends.days[0], trends.days[3]
    assert (dec_1.energy, dec_1.sleep_hours, dec_1.bowel_types) == (3, 7.5, [4, 6, None])
    assert (dec_4.checked_in, dec_4.energy, dec_4.bowel_types) == (False, None, [])
    assert [s.key for s in trends.symptoms] == ["bloating", "burping", "gas"]
    assert not any(d.period for d in trends.days)
    assert not any(d.activities for d in trends.days)
    assert trends.medicines == []


def test_one_day_and_no_check_ins(session, user):
    trends = build_trends(session, user, DEC[7], DEC[7])

    assert [(d.log_date, d.checked_in) for d in trends.days] == [(DEC[7], False)]
    assert trends.symptoms == []
    assert trends.medicines == []


def test_a_backwards_range_is_a_mistake(session, user):
    with pytest.raises(ValueError):
        build_trends(session, user, DEC[2], DEC[1])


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


def _bowel(session, user, day, stool_type):
    session.add(BowelEntry(user_id=user.id, log_date=day, stool_type=stool_type, source="dashboard"))


def _period(session, user, start, end=None):
    session.add(Period(user_id=user.id, start_date=start, end_date=end, source="dashboard"))
    session.flush()


def _medicine(session, user, name, dose=None, stopped_on=None) -> Medication:
    medicine = Medication(user_id=user.id, name=name, dose=dose, stopped_on=stopped_on)
    session.add(medicine)
    session.flush()
    return medicine


def _dose(session, user, medicine, day, taken):
    session.add(MedDose(user_id=user.id, log_date=day, medication_id=medicine.id, taken=taken, source="dashboard"))


def _activity(session, user, day, what, minutes=None):
    session.add(Workout(user_id=user.id, log_date=day, type=what, duration_min=minutes, source="dashboard"))
