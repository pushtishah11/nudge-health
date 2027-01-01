"""The days inside recorded periods, which trends and insights share, from
made-up periods in a rolled-back transaction."""

from datetime import UTC, date, datetime

from app.models import Period, User
from app.periods import period_days

JAN = {n: date(2027, 1, n) for n in range(1, 32)}


def test_both_ends_of_a_period_are_inside_it(session):
    user = _new_user(session)
    _period(session, user, JAN[3], JAN[7])
    _period(session, user, JAN[20], JAN[20])  # one day

    assert period_days(session, user.id, JAN[31]) == {JAN[3], JAN[4], JAN[5], JAN[6], JAN[7], JAN[20]}


def test_one_still_going_runs_up_to_today(session):
    user = _new_user(session)
    _period(session, user, JAN[3], JAN[5])
    _period(session, user, JAN[28], None)

    assert period_days(session, user.id, JAN[30]) == {JAN[3], JAN[4], JAN[5], JAN[28], JAN[29], JAN[30]}


def test_none_recorded_means_no_days(session):
    assert period_days(session, _new_user(session).id, JAN[31]) == set()


def test_only_the_persons_own_periods_count(session):
    user, other = _new_user(session), _new_user(session)
    _period(session, user, JAN[3], JAN[4])
    _period(session, other, JAN[10], JAN[12])

    assert period_days(session, user.id, JAN[31]) == {JAN[3], JAN[4]}


def _new_user(session) -> User:
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _period(session, user, start, end):
    session.add(Period(user_id=user.id, start_date=start, end_date=end, source="dashboard"))
    session.flush()
