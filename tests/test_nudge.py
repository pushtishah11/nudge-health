"""The evening nudge, with made-up people in a rolled-back transaction.

Kolkata is UTC+5:30, so 9pm there on 21 Dec is 15:30 UTC.
"""

from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import select

from app import nudge
from app.chat import reply
from app.chat.inbox import save_inbound
from app.models import DailyLog, Message, User
from app.nudge import due_day, main, nudge_if_due, people_to_ask, send_due

KOLKATA = "Asia/Kolkata"
DEC_21 = date(2026, 12, 21)
NINE_PM = datetime(2026, 12, 21, 15, 30, tzinfo=UTC)  # 9pm on the 21st in Kolkata


def at_kolkata(day: int, hour: int, minute: int = 0) -> datetime:
    """A moment given as Kolkata's own clock on that day of December."""
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC) - timedelta(hours=5, minutes=30)


def _person(session, n=1, *, nudge_on=True, set_up=True, at=time(21), channel="in_app") -> User:
    user = User(
        channel=channel,
        timezone=KOLKATA,
        email=f"made-up-{n}@example.com",
        consent_at=NINE_PM - timedelta(days=30) if set_up else None,
        nudge_on=nudge_on,
        checkin_time=at,
    )
    session.add(user)
    session.flush()
    return user


def _messages(session, user) -> list[Message]:
    return list(session.scalars(select(Message).where(Message.user_id == user.id)))


@pytest.mark.parametrize(
    ("now", "day"),
    [
        (at_kolkata(21, 20, 59), None),  # not yet
        (at_kolkata(21, 21), DEC_21),  # from the time chosen
        (at_kolkata(21, 23, 59), DEC_21),
        (at_kolkata(22, 3, 59), DEC_21),  # after midnight, still the 21st's check-in day
        (at_kolkata(22, 4), None),  # the 22nd now, and not 9pm yet
        (at_kolkata(22, 21), date(2026, 12, 22)),
    ],
)
def test_it_is_due_from_the_time_chosen_until_the_check_in_day_ends(now, day):
    assert due_day(KOLKATA, time(21), now) == day


def test_a_time_after_midnight_asks_about_the_day_just_ending():
    assert due_day(KOLKATA, time(1), at_kolkata(22, 0, 59)) is None
    assert due_day(KOLKATA, time(1), at_kolkata(22, 1)) == DEC_21
    assert due_day(KOLKATA, time(1), at_kolkata(22, 3, 59)) == DEC_21


def test_the_time_is_the_persons_own():
    # 9pm in New York is 2am UTC the next day.
    assert due_day("America/New_York", time(21), datetime(2026, 12, 22, 1, 59, tzinfo=UTC)) is None
    assert due_day("America/New_York", time(21), datetime(2026, 12, 22, 2, 0, tzinfo=UTC)) == DEC_21


def test_when_due_nudge_asks_in_the_conversation_for_that_day(session):
    user = _person(session)

    assert nudge_if_due(session, user, NINE_PM) is True

    [message] = _messages(session, user)
    assert (message.direction, message.channel, message.body) == ("outbound", "in_app", reply.NUDGE)
    assert (message.log_date, message.created_at) == (DEC_21, NINE_PM)
    assert user.nudged_on == DEC_21


def test_it_asks_once_a_day(session):
    user = _person(session)
    nudge_if_due(session, user, NINE_PM)

    assert nudge_if_due(session, user, NINE_PM + timedelta(minutes=5)) is False
    assert nudge_if_due(session, user, at_kolkata(22, 2)) is False
    assert len(_messages(session, user)) == 1
    # And again the next evening.
    assert nudge_if_due(session, user, at_kolkata(22, 21)) is True
    assert [m.log_date for m in _messages(session, user)] == [DEC_21, date(2026, 12, 22)]


def test_not_before_the_time_chosen(session):
    user = _person(session, at=time(22, 30))

    assert nudge_if_due(session, user, NINE_PM) is False
    assert _messages(session, user) == []
    assert user.nudged_on is None


@pytest.mark.parametrize("person", [{"nudge_on": False}, {"set_up": False}], ids=["turned off", "not set up"])
def test_only_people_who_turned_it_on_after_setup_are_asked(session, person):
    user = _person(session, **person)

    assert user.id not in people_to_ask(session)
    assert nudge_if_due(session, user, NINE_PM) is False
    assert _messages(session, user) == []


def test_only_in_app_for_now(session):
    # No phone channel can send it yet, so it isn't saved as if it had been.
    assert _person(session, channel="whatsapp").id not in people_to_ask(session)


def test_not_on_a_day_already_checked_in(session):
    user = _person(session)
    session.add(DailyLog(user_id=user.id, log_date=DEC_21, checked_in_at=NINE_PM - timedelta(hours=2), source="dashboard"))
    session.flush()

    assert nudge_if_due(session, user, NINE_PM) is False
    assert _messages(session, user) == []


def test_not_on_a_day_they_already_wrote_about(session):
    user = _person(session)
    save_inbound(session, user, "Made-up message about today", "in_app", now=NINE_PM - timedelta(hours=1))

    assert nudge_if_due(session, user, NINE_PM) is False
    assert [m.direction for m in _messages(session, user)] == ["inbound"]


def test_a_day_without_a_check_in_is_still_asked_about(session):
    # A day with only something else logged (no check-in) hasn't been answered.
    user = _person(session)
    session.add(DailyLog(user_id=user.id, log_date=DEC_21))
    save_inbound(session, user, "Made-up message about yesterday", "in_app", now=at_kolkata(21, 2))
    session.flush()

    assert nudge_if_due(session, user, NINE_PM) is True


def test_someone_elses_check_in_or_nudge_changes_nothing_for_another(session):
    mine, theirs = _person(session, 1), _person(session, 2)
    session.add(DailyLog(user_id=theirs.id, log_date=DEC_21, checked_in_at=NINE_PM - timedelta(hours=2), source="dashboard"))
    session.flush()

    assert nudge_if_due(session, mine, NINE_PM) is True
    assert nudge_if_due(session, theirs, NINE_PM) is False
    # Each nudge is in its own person's conversation only.
    assert len(_messages(session, mine)) == 1
    assert _messages(session, theirs) == []


@pytest.fixture
def command_session(session, monkeypatch):
    """The command opens its own session; here it's the test's, rolled back
    after, letting go of everything at the end like a real one closing."""
    @contextmanager
    def test_session():
        yield session
        session.expunge_all()

    monkeypatch.setattr(nudge, "SessionLocal", test_session)
    return session


def test_the_command_asks_everyone_due_and_says_only_how_many(command_session, monkeypatch, caplog):
    due, later, off = _person(command_session, 1), _person(command_session, 2, at=time(23)), _person(command_session, 3, nudge_on=False)
    ids = due.id, later.id, off.id
    command_session.commit()
    monkeypatch.setattr(nudge, "datetime", _FixedNow)

    with caplog.at_level("INFO", logger="app.nudge"):
        main([])

    asked = command_session.scalars(select(Message.user_id).where(Message.user_id.in_(ids))).all()
    assert asked == [ids[0]]
    assert caplog.messages == ["Nudges sent: 1"]


def test_one_persons_problem_doesnt_stop_the_rest(command_session, monkeypatch, caplog):
    first, second = _person(command_session, 1), _person(command_session, 2)
    ids = first.id, second.id
    # Saved before the run, as real people are, so rolling back one person's
    # nudge can't take them with it. The test's own rollback still does.
    command_session.commit()
    real = nudge.nudge_if_due

    def failing_for_the_first(session, user, now):
        if user.id == ids[0]:
            raise RuntimeError("made-up failure")
        return real(session, user, now)

    monkeypatch.setattr(nudge, "nudge_if_due", failing_for_the_first)

    with caplog.at_level("INFO", logger="app.nudge"):
        assert send_due(NINE_PM) == 1

    asked = command_session.scalars(select(Message.user_id).where(Message.user_id.in_(ids))).all()
    assert asked == [ids[1]]
    assert caplog.messages == ["A nudge couldn't be sent: RuntimeError"]


class _FixedNow(datetime):
    """datetime, with now() at 9pm on the 21st in Kolkata."""

    @classmethod
    def now(cls, tz=None):
        return NINE_PM
