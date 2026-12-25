"""What routes ask FastAPI for: a database session, and the user making the
request. Routes declare these as parameters and FastAPI fills them in."""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import SESSION_COOKIE, user_for_session
from app.db import SessionLocal
from app.models import User


def get_session() -> Iterator[Session]:
    """One session per request, closed when the request ends.

    Routes commit themselves; anything they don't commit is rolled back when
    the session closes. Tests replace this with their rolled-back session.
    """
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def get_signed_in_user(
    session: SessionDep,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> User:
    """The signed-in user, from the session cookie set at sign-in."""
    if session_token is None:
        raise _not_signed_in()
    user = user_for_session(session, session_token, datetime.now(UTC))
    if user is None:
        raise _not_signed_in()
    return user


# For the few routes that work before setup is finished (onboarding, "who am I").
SignedInUser = Annotated[User, Depends(get_signed_in_user)]


def get_current_user(user: SignedInUser) -> User:
    """The user for every route that reads or stores their data.

    Nothing about someone's health is stored or shown until they've
    consented, which happens when they finish setting up.
    """
    if not user.set_up:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Finish setting up first")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def _not_signed_in() -> HTTPException:
    # The same answer for every failure (no cookie, made-up, expired or
    # signed-out session), so it reveals nothing about which sessions exist.
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
