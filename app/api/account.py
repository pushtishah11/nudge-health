"""A person's whole account: downloading it, and deleting it.

GET /account/export is a copy of everything stored about them
(app/users/export.py), sent as a file to download and never cached.

Deleting takes everything with it (app/users/accounts.py) and can't be
undone, so it takes two steps:

1. POST /account/delete-link, signed in, with the words "delete my
   account": we email the account's address a link. Nothing is deleted yet.
2. The link opens the dashboard's delete page, whose button sends the token
   to POST /account/delete. A button, not just opening the link, because
   some email scanners open every link in an email. The link alone is
   enough: whoever can open the email could sign in with it anyway.

Anyone signed in can do both, set up or not: someone who signed up and
never finished setup can leave too.
"""

import logging
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.auth import clear_session_cookie
from app.api.deps import SessionDep, SignedInUser
from app.config import settings
from app.email import send_delete_link
from app.labs import files
from app.models import User
from app.users.accounts import delete_account
from app.users.delete_links import create_delete_token, user_for_delete_token
from app.users.export import export_account

log = logging.getLogger(__name__)

router = APIRouter(prefix="/account", tags=["account"])

CONFIRM = "delete my account"


class DeleteAccountIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Must be exactly these words: anything else is refused before any code runs.
    confirm: Literal["delete my account"]


class DeleteWithLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(max_length=200)


@router.get("/export")
def export_my_account(user: SignedInUser, session: SessionDep) -> JSONResponse:
    return JSONResponse(
        export_account(session, user, datetime.now(UTC)),
        headers={
            # A neutral name: it says nothing about whose data it is.
            "Content-Disposition": 'attachment; filename="nudge-data.json"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/delete-link", status_code=status.HTTP_202_ACCEPTED)
def ask_for_delete_link(body: DeleteAccountIn, user: SignedInUser, session: SessionDep) -> dict[str, str]:
    token = create_delete_token(session, user, datetime.now(UTC))
    if token is None:
        # Only someone signed in can ask, so saying so gives nothing away.
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many links to delete this account. Please try again in an hour.",
        )
    session.commit()
    # In the fragment (#), so the token never reaches a server's logs.
    send_delete_link(user.email, f"{settings.frontend_url}/delete-account#token={token}")
    return {"detail": "Check your email for a link to delete your account."}


@router.post("/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_with_link(body: DeleteWithLinkIn, session: SessionDep) -> Response:
    user = user_for_delete_token(session, body.token, datetime.now(UTC))
    if user is None:
        # One answer for made-up, used and expired links alike.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This link is invalid or has expired")
    return _delete(session, user)


# Deleting in one step, kept only until the dashboard asks for a link instead.
@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_account(body: DeleteAccountIn, user: SignedInUser, session: SessionDep) -> Response:
    return _delete(session, user)


def _delete(session: SessionDep, user: User) -> Response:
    pdfs = delete_account(session, user)
    session.commit()
    # Only once the account is gone, so a failed delete never leaves a report
    # without its PDF. A file left behind is only logged, by its name (an id).
    for name in pdfs:
        try:
            files.remove(name)
        except OSError:
            log.exception("couldn't delete PDF %s of a deleted account", name)
    # Its sessions went with it; the browser is told to forget its cookie too.
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response)
    return response
