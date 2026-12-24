"""What routes ask FastAPI for: a database session, and the user making the
request. Routes declare these as parameters and FastAPI fills them in."""

import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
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


def get_current_user(
    session: SessionDep,
    x_dev_user_id: Annotated[str | None, Header()] = None,
) -> User:
    """The user making this request.

    For now this trusts an X-Dev-User-Id header, and only when the
    ALLOW_DEV_AUTH setting is on. Real sign-in replaces this one function;
    routes and their tests don't change.
    """
    if not settings.allow_dev_auth or x_dev_user_id is None:
        raise _not_signed_in()
    try:
        user_id = uuid.UUID(x_dev_user_id)
    except ValueError:
        raise _not_signed_in() from None

    user = session.get(User, user_id)
    if user is None:
        raise _not_signed_in()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def _not_signed_in() -> HTTPException:
    # The same answer for every failure, so it doesn't reveal whether a user
    # id exists.
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
