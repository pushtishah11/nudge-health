"""Sign-in links and sessions: making tokens, checking them, using them up.

A token is 32 random bytes. The user gets the token itself (in a link or a
cookie); the database keeps only its SHA-256 hash. A fast hash is enough
here: slow password hashes exist to stop people guessing weak passwords, and
a random 32-byte token can't be guessed.

Every function takes `now`, so tests can check expiry without waiting.
Nothing here commits; the caller does.
"""

import hashlib
import secrets
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import AuthSession, SignInToken, User

# The cookie that carries a session token.
SESSION_COOKIE = "nudge_session"

SIGN_IN_LINK_LIFETIME = timedelta(minutes=15)
SESSION_LIFETIME = timedelta(days=30)
MAX_LINKS_PER_HOUR = 5


def normalise_email(email: str) -> str:
    return email.strip().lower()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_sign_in_token(session: Session, user: User, now: datetime) -> str | None:
    """A new sign-in link token for this user, or None if they've had too many
    links in the last hour (so nobody can flood someone's inbox)."""
    links_last_hour = session.scalar(
        select(func.count())
        .select_from(SignInToken)
        .where(
            SignInToken.user_id == user.id,
            SignInToken.created_at > now - timedelta(hours=1),
        )
    )
    if links_last_hour >= MAX_LINKS_PER_HOUR:
        return None

    token = secrets.token_urlsafe(32)
    session.add(
        SignInToken(
            user_id=user.id,
            token_hash=hash_token(token),
            created_at=now,
            expires_at=now + SIGN_IN_LINK_LIFETIME,
        )
    )
    return token


def use_sign_in_token(session: Session, token: str, now: datetime) -> User | None:
    """The user this link belongs to, if it's real, unused and not expired.
    Using it marks it used, so it never works again."""
    sign_in_token = session.scalar(
        select(SignInToken)
        .where(
            SignInToken.token_hash == hash_token(token),
            SignInToken.used_at.is_(None),
            SignInToken.expires_at > now,
        )
        # Locks the row: if the same link is used twice at once, the second
        # request waits, then finds it already used.
        .with_for_update()
    )
    if sign_in_token is None:
        return None
    sign_in_token.used_at = now
    return session.get(User, sign_in_token.user_id)


def start_session(session: Session, user: User, now: datetime) -> str:
    """A new session for this user. Returns the token for the cookie."""
    token = secrets.token_urlsafe(32)
    session.add(
        AuthSession(
            user_id=user.id,
            token_hash=hash_token(token),
            created_at=now,
            expires_at=now + SESSION_LIFETIME,
        )
    )
    return token


def user_for_session(session: Session, token: str, now: datetime) -> User | None:
    """The user a session token belongs to, if the session is still live:
    not signed out and not past its 30 days."""
    auth_session = session.scalar(
        select(AuthSession).where(
            AuthSession.token_hash == hash_token(token),
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
    )
    if auth_session is None:
        return None
    return session.get(User, auth_session.user_id)


def end_session(session: Session, token: str, now: datetime) -> None:
    """Sign out: the session never works again, even if its cookie is kept."""
    session.execute(
        update(AuthSession)
        .where(
            AuthSession.token_hash == hash_token(token),
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
