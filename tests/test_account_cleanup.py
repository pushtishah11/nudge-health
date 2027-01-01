"""Deleting accounts that never finished signing up, with made-up accounts
in a rolled-back transaction."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.auth import create_sign_in_token, start_session
from app.models import AuthSession, SignInToken, User
from app.packs.sync import sync
from app.users import cleanup
from app.users.accounts import create_user
from app.users.cleanup import delete_unfinished, main
from tests.everything import everything

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)


@pytest.fixture
def command_session(session, monkeypatch):
    """The command opens its own session; here it's the test's, rolled back
    after, letting go of everything at the end like a real one closing."""
    @contextmanager
    def test_session():
        yield session
        session.expunge_all()

    monkeypatch.setattr(cleanup, "SessionLocal", test_session)
    return session


def _account(session, email, *, made_ago, consent=False) -> User:
    user = create_user(session, email, "Asia/Kolkata")
    user.created_at = NOW - made_ago
    if consent:
        user.consent_at = NOW - made_ago
    session.flush()
    return user


def _emails(session) -> set[str]:
    return set(session.scalars(select(User.email).where(User.email.like("made-up-%"))))


def test_an_account_that_never_finished_setup_goes_after_7_days(command_session):
    _account(command_session, "made-up-old@example.com", made_ago=timedelta(days=7, seconds=1))
    command_session.commit()  # there before the run, as a real one is

    assert delete_unfinished(NOW) == 1

    command_session.rollback()  # undoes anything the command didn't commit
    assert _emails(command_session) == set()


@pytest.mark.parametrize("made_ago", [timedelta(days=7), timedelta(days=6), timedelta(minutes=5)])
def test_one_with_up_to_7_days_to_go_is_kept(command_session, made_ago):
    _account(command_session, "made-up-new@example.com", made_ago=made_ago)

    assert delete_unfinished(NOW) == 0

    assert _emails(command_session) == {"made-up-new@example.com"}


def test_one_that_opened_its_link_but_never_finished_setup_goes_too(command_session):
    # Signed in, so the email is theirs, but they never agreed to anything.
    user = _account(command_session, "made-up-signed-in@example.com", made_ago=timedelta(days=10))
    create_sign_in_token(command_session, user, NOW - timedelta(days=10))
    start_session(command_session, user, NOW - timedelta(days=10))
    command_session.flush()
    user_id = user.id

    assert delete_unfinished(NOW) == 1

    # Its link and session go with it, on cascade.
    for table in (SignInToken, AuthSession):
        assert command_session.scalar(select(func.count()).select_from(table).where(table.user_id == user_id)) == 0


def test_a_finished_account_is_kept_however_old_with_everything_in_it(command_session, lab_files):
    sync(command_session)
    person = everything(command_session, "made-up-everything@example.com")
    person.created_at = NOW - timedelta(days=400)
    command_session.flush()

    assert delete_unfinished(NOW) == 0

    assert _emails(command_session) == {"made-up-everything@example.com"}


def test_only_the_unfinished_ones_go(command_session):
    _account(command_session, "made-up-old@example.com", made_ago=timedelta(days=30))
    _account(command_session, "made-up-new@example.com", made_ago=timedelta(days=1))
    _account(command_session, "made-up-finished@example.com", made_ago=timedelta(days=30), consent=True)

    assert delete_unfinished(NOW) == 1

    assert _emails(command_session) == {"made-up-new@example.com", "made-up-finished@example.com"}


def test_the_email_can_sign_up_again(command_session):
    _account(command_session, "made-up-old@example.com", made_ago=timedelta(days=8))
    delete_unfinished(NOW)

    again = create_user(command_session, "made-up-old@example.com", "Asia/Kolkata")

    assert again.consent_at is None


def test_the_command_says_only_how_many(command_session, monkeypatch, caplog):
    _account(command_session, "made-up-old@example.com", made_ago=timedelta(days=8))
    _account(command_session, "made-up-older@example.com", made_ago=timedelta(days=9))
    monkeypatch.setattr(cleanup, "datetime", _FixedNow)

    with caplog.at_level("INFO", logger="app.users.cleanup"):
        main()

    assert caplog.messages == ["Unfinished accounts deleted: 2"]
    assert _emails(command_session) == set()


class _FixedNow(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW
