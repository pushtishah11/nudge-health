"""Creating and deleting user accounts. Signup, onboarding and the local
create-user command all go through here, so there's one way to create a
user and one timezone check."""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import normalise_email
from app.models import LabReport, User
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


def delete_account(session: Session, user: User) -> list[str]:
    """Delete the account and everything in it. Doesn't commit.

    Every table holding a person's data has a foreign key to users that
    deletes on cascade, so deleting the one row deletes all of it, in one
    statement the database keeps whole: there's no list here to forget a
    table in. Returns the names of the account's lab report PDFs, for the
    caller to remove once the delete is committed.
    """
    pdfs = list(session.scalars(
        select(LabReport.file_path).where(LabReport.user_id == user.id, LabReport.file_path.is_not(None))
    ))
    session.execute(delete(User).where(User.id == user.id))
    return pdfs
