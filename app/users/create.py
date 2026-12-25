"""Create a user on your own machine, so you can try signing in by hand:

    python -m app.users.create --email you@example.com

Development only. Real people sign up through the app, which records their
consent and their choices; this command skips all of that.
"""

import argparse
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import normalise_email
from app.config import settings
from app.db import SessionLocal
from app.models import User
from app.models.people import Channel


def create_user(
    session: Session, email: str, timezone: str, name: str | None = None
) -> User:
    """Add a user. Doesn't commit. Refuses a taken email or an unknown timezone."""
    email = normalise_email(email)
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"Unknown timezone: {timezone}") from None
    if session.scalar(select(User).where(User.email == email)) is not None:
        raise ValueError(f"A user with {email} already exists")

    user = User(email=email, timezone=timezone, name=name, channel=Channel.IN_APP)
    session.add(user)
    session.flush()  # gives the user its id
    return user


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Create a user for local development.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--timezone", default="Asia/Kolkata", help="IANA name")
    parser.add_argument("--name")
    args = parser.parse_args(argv)

    if settings.environment != "development":
        sys.exit("This command only runs in development.")

    with SessionLocal() as session:
        try:
            user = create_user(session, args.email, args.timezone, args.name)
        except ValueError as error:
            sys.exit(str(error))
        session.commit()
        print(f"Created user {user.id} ({user.email}).")


if __name__ == "__main__":
    main()
