"""The doctor summary's symptom, rating and bowel sections, on one made-up
week in a rolled-back transaction. Each day below checks a rule."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.insights.days import check_in_days
from app.models import BowelEntry, DailyLog, Symptom, SymptomEntry, User
from app.packs.sync import sync
from app.summary.sections import bowel, ratings, symptoms
from app.tracking import start_tracking, stop_tracking

DEC = {n: date(2026, 12, n) for n in range(1, 8)}
NONE_YET = {"mild": 0, "moderate": 0, "severe": 0, "not said": 0}


@pytest.fixture
def user(session):
    sync(session)
    return _new_user(session)


@pytest.fixture
def days(session, user):
    """Bloating tracked all week; gas tracked Dec 1-3 (stopped on Dec 4)."""
    start_tracking(session, user.id, ["bloating", "gas"], on=DEC[1])
    stop_tracking(session, user.id, ["gas"], on=DEC[4])

    # Dec 1: bloating twice (mild, then severe), free text, one bowel entry.
    _check_in(session, user, DEC[1], energy=3, mood=4, stress=2, sleep_hours=Decimal("7.5"))
    _symptom(session, user, DEC[1], "bloating", severity=1)
    _symptom(session, user, DEC[1], "bloating", severity=3)
    _symptom(session, user, DEC[1], text="Itchy eyes ")
    _bowel(session, user, DEC[1], 4)
    # Dec 2: bloating with no severity, the same free text, and free text that
    # happens to match a catalog symptom's name. A bowel entry with no type.
    _check_in(session, user, DEC[2], energy=3, sleep_hours=Decimal("6"))
    _symptom(session, user, DEC[2], "bloating")
    _symptom(session, user, DEC[2], text="itchy eyes")
    _symptom(session, user, DEC[2], text="bloating")
    _bowel(session, user, DEC[2], None)
    # Dec 3: nothing logged, and no bowel movement.
    _check_in(session, user, DEC[3], energy=1, sleep_hours=Decimal("9"), no_bowel_movement=True)
    # Dec 4: no check-in. None of this may be counted.
    session.add(DailyLog(user_id=user.id, log_date=DEC[4], energy=5, sleep_hours=Decimal("3")))
    _symptom(session, user, DEC[4], "bloating", severity=2)
    _symptom(session, user, DEC[4], "headache", severity=3)
    _bowel(session, user, DEC[4], 7)
    # Dec 5: gas after its tracking stopped, headache never tracked, two entries.
    _check_in(session, user, DEC[5])
    _symptom(session, user, DEC[5], "gas", severity=2)
    _symptom(session, user, DEC[5], "headache", severity=1)
    _bowel(session, user, DEC[5], 4)
    _bowel(session, user, DEC[5], 6)
    # Dec 6: only ratings.
    _check_in(session, user, DEC[6], stress=5, sleep_hours=Decimal("6.5"))

    # Someone else's day, which must never show up.
    other = _new_user(session)
    start_tracking(session, other.id, ["bloating"], on=DEC[1])
    _check_in(session, other, DEC[1], energy=5, sleep_hours=Decimal("4"))
    _symptom(session, other, DEC[1], "bloating", severity=3)
    _symptom(session, other, DEC[2], "headache", severity=3)
    _bowel(session, other, DEC[1], 1)
    session.flush()
    return check_in_days(session, user.id, DEC[1], DEC[7])


def test_symptoms(session, user, days):
    lines = symptoms(session, user.id, days)

    assert [(l.label, l.days, l.out_of) for l in lines] == [
        # Present on Dec 1 and 2, out of the 5 check-in days it was tracked.
        ("Bloating", 2, 5),
        # Free text: no days to count against. Grouped by its words.
        ("itchy eyes", 2, None),
        # Never tracked: only the day it was logged.
        ("Headache", 1, None),
        # Free text that matches a catalog name stays separate from it.
        ("bloating", 1, None),
        # Tracked Dec 1-3 and never logged then. Dec 5 was after tracking stopped.
        ("Gas", 0, 3),
    ]


def test_severity_is_the_worst_of_each_day(session, user, days):
    bloating, itchy_eyes, headache, *_ = symptoms(session, user.id, days)

    # Dec 1: mild then severe counts as severe. Dec 2: no severity given.
    # Dec 4's moderate isn't a check-in day.
    assert bloating.severity == NONE_YET | {"severe": 1, "not said": 1}
    assert itchy_eyes.severity == NONE_YET | {"not said": 2}
    assert headache.severity == NONE_YET | {"mild": 1}


def test_ratings_are_days_per_score(session, user, days):
    lines, _ = ratings(session, user.id, days)

    energy, mood, stress = lines
    assert (energy.name, energy.days_reported, energy.days_by_score) == (
        "energy", 3, {1: 1, 2: 0, 3: 2, 4: 0, 5: 0},
    )
    assert (mood.days_reported, mood.days_by_score) == (1, {1: 0, 2: 0, 3: 0, 4: 1, 5: 0})
    assert (stress.days_reported, stress.days_by_score) == (2, {1: 0, 2: 1, 3: 0, 4: 0, 5: 1})


def test_sleep_is_its_middle_and_range(session, user, days):
    _, sleep = ratings(session, user.id, days)

    # 6, 6.5, 7.5 and 9 hours: the middle is a night actually reported.
    assert (sleep.days_reported, sleep.middle, sleep.shortest, sleep.longest) == (
        4, Decimal("6.5"), Decimal("6"), Decimal("9"),
    )


def test_bowel_entries_by_type(session, user, days):
    section = bowel(session, user.id, days)

    assert section.entries == 4
    assert section.entries_by_type == {1: 0, 2: 0, 3: 0, 4: 2, 5: 0, 6: 1, 7: 0}
    assert section.type_not_said == 1
    assert section.no_movement_days == 1


def test_no_check_ins_gives_empty_sections(session, user):
    assert symptoms(session, user.id, []) == []
    lines, sleep = ratings(session, user.id, [])
    assert [l.days_reported for l in lines] == [0, 0, 0]
    assert (sleep.days_reported, sleep.middle) == (0, None)
    assert bowel(session, user.id, []).entries == 0


def _new_user(session) -> User:
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _check_in(session, user, day, **values):
    session.add(DailyLog(user_id=user.id, log_date=day, checked_in_at=datetime.now(UTC), source="dashboard", **values))


def _symptom(session, user, day, key=None, *, text=None, severity=None):
    symptom_id = session.scalar(select(Symptom.id).where(Symptom.key == key)) if key else None
    session.add(SymptomEntry(user_id=user.id, log_date=day, symptom_id=symptom_id,
                             other_text=text, severity=severity, source="dashboard"))


def _bowel(session, user, day, stool_type):
    session.add(BowelEntry(user_id=user.id, log_date=day, stool_type=stool_type, source="dashboard"))
