"""Creating user accounts. Signup, onboarding and the local create-user
command all go through here, so there's one way to create a user and one
timezone check."""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import normalise_email
from app.models import User
from app.models.people import Channel


def is_known_timezone(timezone: str) -> bool:
    """True for an IANA name Python knows, such as "Asia/Kolkata"."""
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


def find_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == normalise_email(email)))


def create_user(
    session: Session, email: str, timezone: str, name: str | None = None
) -> User:
    """Add a user. Doesn't commit. Refuses a taken email or an unknown timezone.

    The new user has no consent yet, so nothing about their health can be
    stored until they finish setting up.
    """
    if not is_known_timezone(timezone):
        raise ValueError(f"Unknown timezone: {timezone}")
    if find_user_by_email(session, email) is not None:
        raise ValueError(f"A user with {normalise_email(email)} already exists")

    user = User(
        email=normalise_email(email), timezone=timezone, name=name, channel=Channel.IN_APP
    )
    session.add(user)
    session.flush()  # gives the user its id
    return user
