"""A person's whole account: GET /account/export and DELETE /account.

The export is a copy of everything stored about them (app/users/export.py),
sent as a file to download and never cached. Deleting takes everything
with it (app/users/accounts.py) and can't be undone, so the request must
say so in words, and the page asks for them. Anyone signed in can do both,
set up or not: someone who signed up and never finished setup can leave too.
"""

import logging
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from app.api.auth import clear_session_cookie
from app.api.deps import SessionDep, SignedInUser
from app.labs import files
from app.users.accounts import delete_account
from app.users.export import export_account

log = logging.getLogger(__name__)

router = APIRouter(prefix="/account", tags=["account"])

CONFIRM = "delete my account"


class DeleteAccountIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Must be exactly these words: anything else is refused before any code runs.
    confirm: Literal["delete my account"]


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


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_account(body: DeleteAccountIn, user: SignedInUser, session: SessionDep) -> Response:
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
