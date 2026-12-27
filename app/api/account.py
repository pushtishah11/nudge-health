"""A person's whole account: DELETE /account.

Deleting takes everything with it (app/users/accounts.py) and can't be
undone, so the request must say so in words, and the page asks for them.
Anyone signed in can delete, set up or not: someone who signed up and
never finished setup can leave too.
"""

import logging
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, ConfigDict

from app.api.auth import clear_session_cookie
from app.api.deps import SessionDep, SignedInUser
from app.labs import files
from app.users.accounts import delete_account

log = logging.getLogger(__name__)

router = APIRouter(prefix="/account", tags=["account"])

CONFIRM = "delete my account"


class DeleteAccountIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Must be exactly these words: anything else is refused before any code runs.
    confirm: Literal["delete my account"]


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
