"""Signing in with an emailed link.

1. POST /auth/sign-in {email}: if the email has an account, we email a link.
   The answer is the same either way, so nobody can check who has an account.
2. The link opens the dashboard's sign-in page, which sends the token to
   POST /auth/verify. Using the token needs a POST, not just opening the
   link, because some email scanners open every link in an email and would
   otherwise use it up first.
3. Verify starts a session and puts its token in a cookie.

POST /auth/sign-up {email, timezone} is step 1 for someone new: it creates a
bare account (no consent yet) and sends the same kind of link. For an email
that already has an account it just sends a link, with the same answer, so
signing up can't be used to find out who has an account either.

Both are limited per network as well as per email (app/sign_in_limit.py):
past the limit the answer is 429, whatever the email.

GET /auth/me says who is signed in; POST /auth/sign-out ends the session.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app import sign_in_limit
from app.api.deps import SessionDep, SignedInUser
from app.auth import (
    SESSION_COOKIE,
    SESSION_LIFETIME,
    create_sign_in_token,
    end_session,
    start_session,
    use_sign_in_token,
)
from app.config import settings
from app.email import send_sign_in_link
from app.models import User
from app.users.accounts import create_user, find_user_by_email, is_known_timezone

router = APIRouter(prefix="/auth", tags=["sign-in"])


# A light check only (something@something). Whether the address really
# works is proven by the user clicking the link.
EMAIL_PATTERN = r"^\s*[^@\s]+@[^@\s]+\s*$"


class SignInRequest(BaseModel):
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)


class SignUpRequest(BaseModel):
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    # Sent by the browser, so the user doesn't have to pick it.
    timezone: str = Field(max_length=64)


class VerifyRequest(BaseModel):
    token: str = Field(max_length=200)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str | None
    name: str | None
    timezone: str
    # False until onboarding is done; the dashboard shows setup until then.
    set_up: bool


@router.post("/sign-in", status_code=status.HTTP_202_ACCEPTED)
def request_sign_in_link(body: SignInRequest, request: Request, session: SessionDep) -> dict[str, str]:
    _limit_network(session, request)
    user = find_user_by_email(session, body.email)
    if user is not None:
        _send_link(session, user)
    return {"detail": "If that email has an account, a sign-in link is on its way."}


@router.post("/sign-up", status_code=status.HTTP_202_ACCEPTED)
def sign_up(body: SignUpRequest, request: Request, session: SessionDep) -> dict[str, str]:
    _limit_network(session, request)
    # Checked before looking anything up, so the answer can't depend on
    # whether the email already has an account.
    if not is_known_timezone(body.timezone):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown timezone")

    user = find_user_by_email(session, body.email)
    if user is None:
        user = create_user(session, body.email, body.timezone)
    _send_link(session, user)
    return {"detail": "Check your email for a sign-in link."}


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
def who_am_i(user: SignedInUser) -> User:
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
    clear_session_cookie(response)
    return response


def clear_session_cookie(response: Response) -> None:
    """Tell the browser to forget its session cookie, set as it was set."""
    response.delete_cookie(
        SESSION_COOKIE,
        httponly=True,
        secure=settings.environment != "development",
        samesite="lax",
    )


def _limit_network(session: SessionDep, request: Request) -> None:
    """Refuse once this network has asked for too many links this hour.
    Checked first, so the answer never depends on the email."""
    address = request.client.host if request.client else None
    if not sign_in_limit.allow(session, address, datetime.now(UTC)):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many sign-in requests from this network. Please try again in an hour.",
        )
    # Counted even when the email has no account, which sends nothing.
    session.commit()


def _send_link(session: SessionDep, user: User) -> None:
    """Email this user a sign-in link, unless they've had too many this hour."""
    token = create_sign_in_token(session, user, datetime.now(UTC))
    # Committed either way: a new account is saved even when no link is sent.
    session.commit()
    if token is not None:
        # In the fragment (#), not the query string: browsers never send the
        # fragment to a server, so the token stays out of server logs.
        send_sign_in_link(user.email, f"{settings.frontend_url}/sign-in#token={token}")
