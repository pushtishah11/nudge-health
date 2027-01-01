"""Links that delete an account: making them and using them.

Typing "delete my account" only asks for a link, emailed to the account's
address. Opening it is what deletes, so someone at a computer left signed
in can't delete an account without its email too.

They work like sign-in links (app/auth.py): 32 random bytes, only the hash
stored, 15 minutes, once. They're kept in their own table (DeleteToken), so
neither kind of link can stand in for the other, and have their own limit,
so asking for delete links can't use up a person's sign-in links.

Every function takes `now`, so tests can check expiry without waiting.
Nothing here commits; the caller does.
"""

import secrets
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import hash_token
from app.models import DeleteToken, User

DELETE_LINK_LIFETIME = timedelta(minutes=15)
MAX_DELETE_LINKS_PER_HOUR = 5


def create_delete_token(session: Session, user: User, now: datetime) -> str | None:
    """A new delete link token for this user, or None if they've had too many
    in the last hour, so nobody can flood their inbox."""
    links_last_hour = session.scalar(
        select(func.count())
        .select_from(DeleteToken)
        .where(
            DeleteToken.user_id == user.id,
            DeleteToken.created_at > now - timedelta(hours=1),
        )
    )
    if links_last_hour >= MAX_DELETE_LINKS_PER_HOUR:
        return None

    token = secrets.token_urlsafe(32)
    session.add(
        DeleteToken(
            user_id=user.id,
            token_hash=hash_token(token),
            created_at=now,
            expires_at=now + DELETE_LINK_LIFETIME,
        )
    )
    return token


def user_for_delete_token(session: Session, token: str, now: datetime) -> User | None:
    """The user this link would delete, if it's real and not expired.

    Its row is locked, so if the link is used twice at once the second waits,
    then finds the row gone with the account. A used link is gone the same way.
    """
    delete_token = session.scalar(
        select(DeleteToken)
        .where(
            DeleteToken.token_hash == hash_token(token),
            DeleteToken.expires_at > now,
        )
        .with_for_update()
    )
    if delete_token is None:
        return None
    return session.get(User, delete_token.user_id)
