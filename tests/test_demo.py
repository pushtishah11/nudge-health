"""The demo account: made-up history, written through the app's real code."""

from contextlib import contextmanager
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from app import claude
from app.config import settings
from app.demo import make
from app.demo.days import TRACKED, made_up_days
from app.demo.make import DAYS, EMAIL, main, make_demo, replace_demo
from app.insights import meal_tags, stress
from app.insights.refresh import refresh
from app.models import DailyLog, Message, User
from app.models.chat import Direction, DraftStatus
from app.packs.sync import sync
from app.safety.red_flags import check
from app.tracking import tracked_on

# Evening of the 28th in Kolkata, so the history runs to the 27th.
NOW = datetime(2026, 12, 28, 14, 0, tzinfo=UTC)
LAST = date(2026, 12, 27)
FIRST = date(2026, 9, 29)


@pytest.fixture
def kiara(session):
    sync(session)
    return make_demo(session, now=NOW)


def _messages(session, user, direction=Direction.INBOUND):
    return session.scalars(
        select(Message)
        .where(Message.user_id == user.id, Message.direction == direction)
        .order_by(Message.created_at)
    ).all()


def test_kiara_is_set_up_and_tracks_her_symptoms_from_the_first_day(session, kiara):
    assert kiara.name == "Kiara"
    assert kiara.email == EMAIL
    assert kiara.consent_at is not None
    assert tracked_on(session, kiara.id, FIRST) == set(TRACKED)
    assert tracked_on(session, kiara.id, LAST) == set(TRACKED)


def test_every_day_is_a_chat_saved_through_confirm_with_gaps_and_no_red_flags(session, kiara):
    sent = _messages(session, kiara)
    days = [message.log_date for message in sent]

    # 90 days back from yesterday, about 1 in 6 left out, so gaps show.
    assert days[0] >= FIRST and days[-1] <= LAST
    assert 65 <= len(days) <= 85
    assert len(set(days)) == len(days)
    assert all(message.status == DraftStatus.CONFIRMED for message in sent)
    assert all(message.red_flag is None and check(message.body) is None for message in sent)
    # Each is a check-in, as a real one would be.
    logged = session.scalars(select(DailyLog.log_date).where(DailyLog.user_id == kiara.id)).all()
    assert sorted(logged) == days
    # Today is left for typing one in during a demo.
    assert date(2026, 12, 28) not in days


def test_the_conversation_reads_in_order_with_our_fixed_replies(session, kiara):
    everything = session.scalars(
        select(Message).where(Message.user_id == kiara.id).order_by(Message.created_at, Message.direction)
    ).all()
    # Her message and "Got it" at the same moment, "Saved" two minutes on.
    first = [m for m in everything if m.log_date == everything[0].log_date]
    assert [(m.direction, m.body) for m in first[1:]] == [
        (Direction.OUTBOUND, "Got it. Anything to fix before I save it?"),
        (Direction.OUTBOUND, "Saved. Thank you!"),
    ]
    # Every message is stamped with its own evening, not when it was made.
    stamped = [m.created_at.date() for m in everything]
    assert stamped == sorted(stamped)
    assert everything[0].created_at < NOW.replace(month=10)


def test_her_messages_are_in_english_and_hinglish(session, kiara):
    bodies = [message.body for message in _messages(session, kiara)]
    assert any(body.startswith("Breakfast was") for body in bodies)
    assert any(body.startswith("Aaj breakfast mein") for body in bodies)
    # Every sentence starts with a capital, as she'd type it.
    sentences = [sentence for body in bodies for sentence in body.split(". ")]
    assert all(sentence[0].isupper() or sentence[0].isdigit() for sentence in sentences)


def test_patterns_finds_what_was_built_in(session, kiara):
    found = {(insight.type, insight.subject) for insight in refresh(session, kiara, today=LAST)}

    assert (meal_tags.TYPE, "bloating+dairy") in found
    assert (stress.TYPE, "bloating+stress") in found


def test_it_is_the_same_every_time(session, kiara):
    first = [(m.log_date, m.body) for m in _messages(session, kiara)]

    replace_demo(session, EMAIL)
    session.flush()
    again = make_demo(session, now=NOW)

    assert [(m.log_date, m.body) for m in _messages(session, again)] == first


def test_each_message_says_what_its_draft_holds():
    days = [date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)]
    for check_in in made_up_days(days).values():
        draft = check_in.draft
        for meal in draft.meals:
            assert meal.description in check_in.text
        assert f"Energy {draft.day.energy}, mood {draft.day.mood}, stress {draft.day.stress}" in check_in.text
        assert f"{draft.day.sleep_hours:g}" in check_in.text


def test_it_never_calls_the_ai(session, monkeypatch):
    def no_calls():
        raise AssertionError("the demo called Claude")

    monkeypatch.setattr(claude, "client", no_calls)
    sync(session)

    make_demo(session, now=NOW)


def test_an_account_already_there_is_refused_unless_replaced(session, kiara):
    with pytest.raises(ValueError, match="already exists"):
        make_demo(session, now=NOW)

    replace_demo(session, EMAIL)
    session.flush()
    assert session.scalar(select(User).where(User.email == EMAIL)) is None
    assert make_demo(session, now=NOW).email == EMAIL


def test_replacing_when_there_is_no_account_does_nothing(session):
    assert replace_demo(session, EMAIL) == []


def test_ninety_days_of_history():
    assert DAYS == 90
    assert (LAST - FIRST).days + 1 == DAYS


def test_the_command_refuses_to_run_outside_development(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(make, "make_demo", lambda *_, **__: pytest.fail("made a demo"))

    with pytest.raises(SystemExit, match="only runs in development"):
        main([])


def test_the_command_makes_kiara_then_refuses_or_replaces(session, monkeypatch, capsys):
    monkeypatch.setattr(settings, "environment", "development")
    # The command opens its own session; here it's the test's, rolled back
    # after. Like a real one closing, it lets go of everything at the end,
    # so nothing can be read from it once the command is done with it.
    @contextmanager
    def test_session():
        yield session
        session.expunge_all()

    monkeypatch.setattr(make, "SessionLocal", test_session)
    sync(session)

    main([])
    assert f"Made Kiara's demo account, {EMAIL}." in capsys.readouterr().out
    with pytest.raises(SystemExit, match="already exists"):
        main([])
    main(["--replace"])
    assert session.scalars(select(User).where(User.email == EMAIL)).all() != []
    assert len(session.scalars(select(User).where(User.email == EMAIL)).all()) == 1
