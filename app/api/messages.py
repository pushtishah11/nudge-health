"""In-app chat: send a reply, read the conversation, confirm or discard a draft.

Sending runs the path every channel shares (app/chat/inbox.py): save the
message and commit, then safety rules, drafter, draft check, and commit
again. Confirming and discarding go through app/chat/confirm.py, the only
place chat writes to the real tables.

Every query filters by the signed-in user, and another user's message is
answered with 404, never 403, so its existence isn't revealed.
"""

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, SessionDep
from app.chat import reply
from app.chat.confirm import (
    BadDraft,
    MessageNotFound,
    NotPending,
    confirm_draft,
    discard_draft,
    not_mentioned,
)
from app.chat.draft import Draft
from app.chat.inbox import Drafter, draft_message, save_inbound, send_reply
from app.chat.parse import make_draft
from app.claude import DrafterNotConfigured
from app.models import Message, User
from app.models.chat import Direction, DraftStatus
from app.models.people import Channel
from app.safety.red_flags import DOCTOR_REPLY

log = logging.getLogger(__name__)

router = APIRouter(prefix="/messages", tags=["chat"])

# Each drafted message is a paid AI call. No real check-in needs anywhere near
# this many; it caps the cost of a bug or of someone abusing an account.
DAILY_LIMIT = 20
MAX_LENGTH = 2000


def get_drafter() -> Drafter:
    """The real drafter. Tests replace it, so they never call the API."""
    return make_draft


DrafterDep = Annotated[Drafter, Depends(get_drafter)]


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=MAX_LENGTH)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, text: str) -> str:
        if not text.strip():
            raise ValueError("the message is empty")
        return text


class MessageOut(BaseModel):
    id: uuid.UUID
    direction: str
    body: str
    log_date: date
    created_at: datetime
    # The draft waiting for confirmation, or what was confirmed or discarded.
    draft: Draft | None
    status: str | None
    edited: bool
    red_flag: str | None
    # Only for a pending draft: tracked symptoms it doesn't mention. Confirming
    # counts them as not present, so the confirm screen shows them first.
    not_mentioned: list[str] | None


class SentOut(BaseModel):
    message: MessageOut
    reply: MessageOut


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The user's edited draft. Left out means the draft as it was shown.
    draft: Draft | None = None
    # Moves the whole draft to another day. Left out means the message's day.
    log_date: date | None = None


class ConfirmedOut(BaseModel):
    message: MessageOut
    reply: MessageOut


@router.post("", status_code=status.HTTP_201_CREATED, response_model=SentOut)
def send_message(
    body: MessageIn, user: CurrentUser, session: SessionDep, drafter: DrafterDep
) -> SentOut:
    """Send a check-in reply. It comes back as a draft to confirm, or a
    request to say it another way. A red flag's reply says to see a doctor
    first, and its draft can still be confirmed."""
    if _sent_in_last_day(session, user) >= DAILY_LIMIT:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "That's a lot of messages for one day. Please try again tomorrow.",
        )

    message = save_inbound(session, user, body.text, Channel.IN_APP)
    # Committed before drafting, so the message is kept whatever happens next.
    session.commit()

    try:
        answer = draft_message(session, user, message, drafter)
    except DrafterNotConfigured:
        log.error("drafter is not configured: no Claude API key or sign-in")
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Drafting isn't available right now. Your message is saved.",
        ) from None
    session.commit()
    return SentOut(message=_out(session, user, message), reply=_out(session, user, answer))


@router.get("", response_model=list[MessageOut])
def list_messages(
    user: CurrentUser,
    session: SessionDep,
    before: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=100),
) -> list[MessageOut]:
    """The conversation, newest first. Pass the oldest `created_at` you have
    as `before` to get the page before it."""
    query = select(Message).where(Message.user_id == user.id)
    if before is not None:
        query = query.where(Message.created_at < before)
    messages = session.scalars(
        query.order_by(
            Message.created_at.desc(),
            # A message and our reply to it can share a timestamp; newest
            # first, the reply comes before the message it answers.
            (Message.direction == Direction.OUTBOUND).desc(),
        ).limit(limit)
    )
    return [_out(session, user, message) for message in messages]


@router.post("/{message_id}/confirm", response_model=ConfirmedOut)
def confirm(
    message_id: uuid.UUID, body: ConfirmIn, user: CurrentUser, session: SessionDep
) -> ConfirmedOut:
    """Save a draft, as shown or as edited. A draft edited into a red flag
    (e.g. severe pain) is recorded as one and nothing is saved."""
    try:
        flag = confirm_draft(session, user, message_id, body.draft, log_date=body.log_date)
    except MessageNotFound:
        raise _not_found() from None
    except NotPending:
        raise _not_pending() from None
    except BadDraft as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None

    message = _find(session, user, message_id)
    answer = send_reply(session, message, DOCTOR_REPLY if flag else reply.SAVED)
    session.commit()
    return ConfirmedOut(message=_out(session, user, message), reply=_out(session, user, answer))


@router.post("/{message_id}/discard", status_code=status.HTTP_204_NO_CONTENT)
def discard(message_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    """Throw a draft away. Nothing is saved from it."""
    try:
        discard_draft(session, user, message_id)
    except MessageNotFound:
        raise _not_found() from None
    except NotPending:
        raise _not_pending() from None
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _sent_in_last_day(session: Session, user: User) -> int:
    since = datetime.now(UTC) - timedelta(days=1)
    return session.scalar(
        select(func.count())
        .select_from(Message)
        .where(
            Message.user_id == user.id,
            Message.direction == Direction.INBOUND,
            Message.created_at > since,
        )
    )


def _find(session: Session, user: User, message_id: uuid.UUID) -> Message:
    # confirm_draft has already found this message for this user. The filter
    # stays anyway: every query on a user's data filters by user_id.
    return session.scalars(
        select(Message).where(Message.id == message_id, Message.user_id == user.id)
    ).one()


def _out(session: Session, user: User, message: Message) -> MessageOut:
    draft = None if message.parsed is None else Draft.model_validate(message.parsed)
    pending = draft is not None and message.status == DraftStatus.PENDING
    return MessageOut(
        id=message.id,
        direction=message.direction,
        body=message.body,
        log_date=message.log_date,
        created_at=message.created_at,
        draft=draft,
        status=message.status,
        edited=message.edited,
        red_flag=message.red_flag,
        not_mentioned=not_mentioned(session, user, message.log_date, draft) if pending else None,
    )


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "No such message")


def _not_pending() -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, "That message has no draft waiting")
