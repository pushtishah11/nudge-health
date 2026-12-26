"""Starting, stopping and reading symptom tracking. Runs in a rolled-back
transaction, with the catalog synced inside it and made-up users."""

from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from app.models import User, UserSymptom
from app.packs.sync import sync
from app.tracking import start_tracking, stop_tracking, tracked_between, tracked_on

DEC_1 = date(2026, 12, 1)
DEC_9 = date(2026, 12, 9)
DEC_10 = date(2026, 12, 10)
DEC_11 = date(2026, 12, 11)


@pytest.fixture
def user(session):
    sync(session)
    return _new_user(session)


def test_tracked_from_the_start_day_onwards(session, user):
    start_tracking(session, user.id, ["bloating"], on=DEC_10)

    assert tracked_on(session, user.id, DEC_9) == set()
    assert tracked_on(session, user.id, DEC_10) == {"bloating"}
    assert tracked_on(session, user.id, DEC_11) == {"bloating"}


def test_the_stop_day_is_no_longer_tracked(session, user):
    start_tracking(session, user.id, ["bloating"], on=DEC_1)
    stop_tracking(session, user.id, ["bloating"], on=DEC_10)

    assert tracked_on(session, user.id, DEC_9) == {"bloating"}
    assert tracked_on(session, user.id, DEC_10) == set()


def test_starting_again_keeps_the_original_start(session, user):
    start_tracking(session, user.id, ["bloating"], on=DEC_1)
    start_tracking(session, user.id, ["bloating"], on=DEC_10)

    rows = session.scalars(select(UserSymptom).where(UserSymptom.user_id == user.id))
    assert [row.started_on for row in rows] == [DEC_1]


def test_stopping_and_restarting_on_the_same_day_leaves_no_gap(session, user):
    start_tracking(session, user.id, ["bloating"], on=DEC_1)
    stop_tracking(session, user.id, ["bloating"], on=DEC_10)
    start_tracking(session, user.id, ["bloating"], on=DEC_10)

    for day in (DEC_9, DEC_10, DEC_11):
        assert tracked_on(session, user.id, day) == {"bloating"}
    assert _row_count(session, user) == 2  # the history is kept


def test_an_unknown_symptom_key_is_refused(session, user):
    with pytest.raises(ValueError, match="made_up_symptom"):
        start_tracking(session, user.id, ["bloating", "made_up_symptom"], on=DEC_1)


def test_one_users_tracking_never_shows_for_another(session, user):
    other_user = _new_user(session)
    start_tracking(session, user.id, ["bloating"], on=DEC_1)
    start_tracking(session, other_user.id, ["acne"], on=DEC_1)

    stop_tracking(session, other_user.id, ["bloating"], on=DEC_9)

    assert tracked_on(session, user.id, DEC_10) == {"bloating"}
    assert tracked_on(session, other_user.id, DEC_10) == {"acne"}


def _new_user(session) -> User:
    user = User(channel="in_app", timezone="Asia/Kolkata")
    session.add(user)
    session.flush()  # gives the user its id before the test uses it
    return user


def _row_count(session, user) -> int:
    return session.scalar(
        select(func.count()).select_from(UserSymptom).where(UserSymptom.user_id == user.id)
    )


def test_tracked_between_agrees_with_tracked_on_for_every_day(session, user):
    other_user = _new_user(session)
    # Starts, a stop, a restart and someone else's tracking, around the edges.
    start_tracking(session, user.id, ["bloating", "gas"], on=date(2026, 12, 3))
    stop_tracking(session, user.id, ["gas"], on=date(2026, 12, 6))
    start_tracking(session, user.id, ["gas"], on=date(2026, 12, 8))
    start_tracking(session, user.id, ["acne"], on=date(2026, 12, 12))
    start_tracking(session, other_user.id, ["headache"], on=DEC_1)

    days = tracked_between(session, user.id, DEC_1, DEC_10)

    assert list(days) == [DEC_1 + timedelta(days=n) for n in range(10)]
    for day, keys in days.items():
        assert keys == tracked_on(session, user.id, day), day
    assert days[date(2026, 12, 5)] == {"bloating", "gas"}
    assert days[date(2026, 12, 6)] == {"bloating"}
