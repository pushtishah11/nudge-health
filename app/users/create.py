"""Create a user on your own machine, so you can try signing in by hand:

    python -m app.users.create --email you@example.com

Development only. Real people sign up through the app, which records their
consent and their choices; this command skips all of that.
"""

import argparse
import sys

from app.config import settings
from app.db import SessionLocal
from app.users.accounts import create_user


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
