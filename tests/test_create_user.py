"""Creating a user account, and the local create-user command."""

import pytest

from app.config import settings
from app.users.accounts import create_user
from app.users.create import main


def test_a_user_is_created_with_a_tidied_email(session):
    user = create_user(session, "  Made-Up@Example.com ", "Asia/Kolkata", "Made Up")

    assert user.id is not None
    assert user.email == "made-up@example.com"
    assert user.consent_at is None  # consent only comes from real signup


def test_an_email_already_taken_is_refused(session):
    create_user(session, "made-up@example.com", "Asia/Kolkata")

    with pytest.raises(ValueError, match="already exists"):
        create_user(session, "MADE-UP@example.com", "Asia/Kolkata")


@pytest.mark.parametrize("timezone", ["Mars/Olympus_Mons", "not a timezone"])
def test_an_unknown_timezone_is_refused(session, timezone):
    with pytest.raises(ValueError, match="Unknown timezone"):
        create_user(session, "made-up@example.com", timezone)


def test_the_command_refuses_to_run_outside_development(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")

    with pytest.raises(SystemExit, match="only runs in development"):
        main(["--email", "made-up@example.com"])
