"""Deleting accounts that never finished signing up.

Anyone can type an email into sign-up, even someone else's, and an account
is made before the link proves who owns the address. Kept forever, that is an
email address nobody agreed to give Nudge. So an account that hasn't finished
setup (no consent) 7 days after it was made is deleted, with the same
`delete_account` as "Delete my account", so the two can't differ.

Nothing about anyone's health can be lost: nothing is stored before consent.
Someone who comes back later signs up again and gets a new link.

`python -m app.users.cleanup` deletes them once; a scheduler runs it every
day. Logs say how many, never which emails.
"""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.labs import files
from app.models import User
from app.users.accounts import delete_account

log = logging.getLogger(__name__)

# How long a new account has to finish setup.
TIME_TO_FINISH = timedelta(days=7)


def unfinished_accounts(session: Session, now: datetime) -> list[User]:
    """Accounts made more than 7 days ago that never gave consent, each row
    locked until the caller commits, so none can finish setup halfway
    through being deleted. One being set up right now is already locked by
    that, and is skipped: it's looked at again on the next run."""
    return list(session.scalars(
        select(User)
        .where(User.consent_at.is_(None), User.created_at < now - TIME_TO_FINISH)
        .with_for_update(skip_locked=True)
    ))


def delete_unfinished(now: datetime) -> int:
    """Delete every unfinished account, in one transaction. Returns how many."""
    with SessionLocal() as session:
        unfinished = unfinished_accounts(session, now)
        pdfs = [pdf for user in unfinished for pdf in delete_account(session, user)]
        session.commit()
    # An account without consent can't have uploaded a report, but if one
    # ever had, its PDF goes once the account has, as "Delete my account" does.
    for name in pdfs:
        try:
            files.remove(name)
        except OSError:
            log.exception("couldn't delete PDF %s of a deleted account", name)
    return len(unfinished)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # Only how many: never who.
    log.info("Unfinished accounts deleted: %d", delete_unfinished(datetime.now(UTC)))


if __name__ == "__main__":
    main()
