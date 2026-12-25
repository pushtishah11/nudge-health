"""Signing in with an emailed link.

1. POST /auth/sign-in {email}: if the email has an account, we email a link.
   The answer is the same either way, so nobody can check who has an account.
2. The link opens the dashboard's sign-in page, which sends the token to
   POST /auth/verify. Using the token needs a POST, not just opening the
   link, because some email scanners open every link in an email and would
   otherwise use it up first.
3. Verify starts a session and puts its token in a cookie.

GET /auth/me says who is signed in; POST /auth/sign-out ends the session.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep
from app.auth import (
    SESSION_COOKIE,
    SESSION_LIFETIME,
    create_sign_in_token,
    end_session,
    normalise_email,
    start_session,
    use_sign_in_token,
)
from app.config import settings
from app.email import send_sign_in_link
from app.models import User

router = APIRouter(prefix="/auth", tags=["sign-in"])


class SignInRequest(BaseModel):
    # A light check only (something@something). Whether the address really
    # works is proven by the user clicking the link.
    email: str = Field(max_length=254, pattern=r"^\s*[^@\s]+@[^@\s]+\s*$")


class VerifyRequest(BaseModel):
    token: str = Field(max_length=200)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str | None
    name: str | None
    timezone: str


@router.post("/sign-in", status_code=status.HTTP_202_ACCEPTED)
def request_sign_in_link(body: SignInRequest, session: SessionDep) -> dict[str, str]:
    email = normalise_email(body.email)
    user = session.scalar(select(User).where(User.email == email))

    if user is not None:
        token = create_sign_in_token(session, user, datetime.now(UTC))
        if token is not None:
            # Saved before sending, so we never email a link that doesn't exist.
            session.commit()
            # In the fragment (#), not the query string: browsers never send
            # the fragment to a server, so the token stays out of server logs.
            send_sign_in_link(email, f"{settings.frontend_url}/sign-in#token={token}")

    return {"detail": "If that email has an account, a sign-in link is on its way."}


@router.post("/verify", response_model=UserOut)
def verify_sign_in_link(
    body: VerifyRequest, response: Response, session: SessionDep
) -> User:
    now = datetime.now(UTC)
    user = use_sign_in_token(session, body.token, now)
    if user is None:
        # One answer for made-up, used and expired links alike.
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "This sign-in link is invalid or has expired"
        )

    session_token = start_session(session, user, now)
    session.commit()
    response.set_cookie(
        SESSION_COOKIE,
        session_token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        httponly=True,  # page scripts can't read it
        secure=settings.environment != "development",  # https only, except locally
        samesite="lax",  # other sites can't make the browser send it with a PUT/DELETE
    )
    return user


@router.get("/me", response_model=UserOut)
def who_am_i(user: CurrentUser) -> User:
    return user


@router.post("/sign-out", status_code=status.HTTP_204_NO_CONTENT)
def sign_out(
    session: SessionDep,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> Response:
    """End this browser's session. Always succeeds, even if already signed out."""
    if session_token is not None:
        end_session(session, session_token, datetime.now(UTC))
        session.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(
        SESSION_COOKIE,
        httponly=True,
        secure=settings.environment != "development",
        samesite="lax",
    )
    return response
