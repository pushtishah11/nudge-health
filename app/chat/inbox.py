"""Receiving a reply: what happens to every message from a user before confirm.

Two steps, and the caller commits after each:

1. save_inbound() stores the message exactly as it arrived. It is committed
   before anything else happens, so a message is never lost if drafting
   fails or crashes, and no transaction stays open during the AI call.
2. draft_message() runs the safety rules, then the drafter, then the draft
   check. The message ends up drafted (waiting for the user to confirm) or
   with no draft, red-flagged or not, and our reply is saved as an outbound
   message. A red flag's reply always starts with "see a doctor", and a
   flagged message is still drafted, so the person can log it too.

Every channel calls these same two functions: in-app chat now, WhatsApp and
iMessage later. Nothing here commits; the caller does.
"""

from collections.abc import Callable
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.chat import reply
from app.chat.parse import DraftingFailed
from app.claude import DrafterNotConfigured
from app.chat.prompt import LlmReply
from app.chat.draft import Draft
from app.dates import check_in_day
from app.medications import match_medicine, recorded_medications, taken_between
from app.models import Message, User
from app.models.chat import Direction, DraftStatus, RedFlagBy
from app.safety.red_flags import check, check_draft
from app.tracking import tracked_on

# make_draft, or a fake in tests: (text, log_date, tracked symptom keys) -> reply.
Drafter = Callable[[str, date, set[str]], LlmReply]


def save_inbound(
    session: Session, user: User, text: str, channel: str, *, now: datetime | None = None
) -> Message:
    """Store a reply from the user, for the day it is about."""
    message = Message(
        user_id=user.id,
        direction=Direction.INBOUND,
        channel=channel,
        body=text,
        log_date=check_in_day(user.timezone, now),
    )
    session.add(message)
    session.flush()
    return message


def draft_message(session: Session, user: User, message: Message, drafter: Drafter) -> Message:
    """Turn a saved reply into a draft, noting a red flag if there is one.
    Returns our reply.

    DraftingFailed becomes a "say it another way" reply. DrafterNotConfigured
    is left to the caller, since it's a setup problem and no reply is saved,
    unless the rules found a red flag: the doctor reply never waits on the AI.
    """
    if message.direction != Direction.INBOUND or message.parsed is not None or message.red_flag:
        raise ValueError("Only a new reply from the user can be drafted")

    # The rules run on the raw text first, so a red flag never depends on the AI.
    if flag := check(message.body):
        _flag(message, flag, RedFlagBy.RULES)

    tracked = tracked_on(session, user.id, message.log_date)
    try:
        result = drafter(message.body, message.log_date, tracked)
    except (DraftingFailed, DrafterNotConfigured) as error:
        if message.red_flag:
            return send_reply(session, message, reply.FLAGGED_NOT_LOGGED)
        if isinstance(error, DrafterNotConfigured):
            raise
        return send_reply(session, message, reply.REPHRASE)

    # The model can add a flag the rules missed, never remove one.
    if result.red_flag and not message.red_flag:
        _flag(message, result.red_flag, RedFlagBy.LLM)
    # The same check confirming runs (e.g. stomach pain at severity 3).
    if not message.red_flag and (flag := check_draft(result.draft)):
        _flag(message, flag, RedFlagBy.RULES)

    draft = _with_medicines(session, user, message.log_date, result.draft)
    message.parsed = draft.model_dump(mode="json")
    message.status = DraftStatus.PENDING
    return send_reply(session, message, reply.FLAGGED_DRAFTED if message.red_flag else reply.GOT_IT)


def _with_medicines(session: Session, user: User, day: date, draft: Draft) -> Draft:
    """Each dose matched by name to one of the medicines this person takes
    on that day, in plain code. The model never sees their list, and an
    unmatched dose is left for them to choose on the confirm screen."""
    if not draft.doses:
        return draft
    taking = taken_between(recorded_medications(session, user.id), day, day)
    doses = [d.model_copy(update={"medication_id": match_medicine(taking, d.said)}) for d in draft.doses]
    return draft.model_copy(update={"doses": doses})


def _flag(message: Message, flag: str, by: RedFlagBy) -> None:
    message.red_flag = flag
    message.red_flag_by = by


def send_reply(session: Session, answering: Message, text: str) -> Message:
    """Save our reply, on the same channel and for the same day as the
    message it answers. Sending it out (WhatsApp, ...) comes later."""
    outbound = Message(
        user_id=answering.user_id,
        direction=Direction.OUTBOUND,
        channel=answering.channel,
        body=text,
        log_date=answering.log_date,
    )
    session.add(outbound)
    session.flush()
    return outbound
