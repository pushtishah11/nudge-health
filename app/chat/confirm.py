"""Confirming or discarding a draft: the only place chat writes to the real tables.

A reply becomes a draft in messages.parsed. Nothing reaches daily_logs or
the moment tables until the user confirms it here. Everything is checked
before anything is written, so a refused confirm leaves the database as it
was. The one exception is a red flag, which is recorded on the message.

Nothing here commits; the caller (the route) does.
"""

import uuid
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.chat.draft import Draft, DraftBowel, DraftMeal, DraftSymptom
from app.dates import local_today
from app.models import BowelEntry, DailyLog, Meal, Message, Symptom, SymptomEntry, User
from app.models.chat import Direction, DraftStatus, RedFlagBy
from app.models.daily import CheckInSource
from app.models.moments import EntrySource
from app.safety.red_flags import check_draft
from app.tracking import tracked_on


class MessageNotFound(Exception):
    """No such message for this user. Another user's message counts as not found."""


class NotPending(Exception):
    """The message has no draft waiting: it was already confirmed or
    discarded, it was red-flagged, or it isn't a reply from the user."""


class BadDraft(ValueError):
    """The draft can't be saved as it is (unknown symptom, a future day, ...)."""


def confirm_draft(
    session: Session,
    user: User,
    message_id: uuid.UUID,
    draft: Draft | None = None,
    *,
    log_date: date | None = None,
    now: datetime | None = None,
) -> str | None:
    """Save a draft to the real tables.

    `draft` is the user's edit of the draft; left out, the stored draft is
    saved as it was shown. `log_date` moves the whole draft to another day.
    Returns the red flag that stopped it, or None once everything is saved.
    """
    now = now or datetime.now(UTC)
    message = _pending_message(session, user, message_id)
    stored = Draft.model_validate(message.parsed)
    draft = draft or stored

    flag = check_draft(draft)
    if flag:
        # A red flag is never a normal log: record it, drop the draft, save nothing.
        message.red_flag = flag
        message.red_flag_by = RedFlagBy.RULES
        message.parsed = None
        message.status = None
        session.flush()
        return flag

    day = log_date or message.log_date
    if day > local_today(user.timezone, now):
        raise BadDraft("That day hasn't happened yet")
    symptom_ids = _symptom_ids(session, draft)
    if draft.day.no_bowel_movement and _has_bowel_entries(session, user.id, day):
        raise BadDraft("That day already has a bowel movement logged")

    edited = day != message.log_date or draft != stored
    _save_day(session, user, message, day, draft, now)
    _save_entries(session, user, message, day, draft, symptom_ids)
    message.log_date = day
    message.parsed = draft.model_dump(mode="json")
    message.status = DraftStatus.CONFIRMED
    message.edited = edited
    session.flush()
    return None


def discard_draft(session: Session, user: User, message_id: uuid.UUID) -> None:
    """The user said no to the draft. Nothing is written; the draft is kept
    on the message with its status, so we can see what was turned down."""
    message = _pending_message(session, user, message_id)
    message.status = DraftStatus.DISCARDED
    session.flush()


def not_mentioned(session: Session, user: User, log_date: date, draft: Draft) -> list[str]:
    """Symptoms the user tracks that day that the draft doesn't mention.

    On a confirmed check-in these count as "not present", so the confirm
    screen shows them and the user agrees to that too.
    """
    mentioned = {s.symptom_key for s in draft.symptoms}
    return sorted(tracked_on(session, user.id, log_date) - mentioned)


def _pending_message(session: Session, user: User, message_id: uuid.UUID) -> Message:
    # Filtering by user_id is what keeps one user's messages from another.
    # The row lock means two confirms at once can't both save the entries.
    message = session.scalar(
        select(Message)
        .where(Message.id == message_id, Message.user_id == user.id)
        .with_for_update()
    )
    if message is None:
        raise MessageNotFound
    # A red-flagged message never holds a draft (the red_flag_no_draft check),
    # so it has no status and is refused here too.
    if message.direction != Direction.INBOUND or message.status != DraftStatus.PENDING:
        raise NotPending
    return message


def _symptom_ids(session: Session, draft: Draft) -> dict[str, uuid.UUID]:
    keys = {s.symptom_key for s in draft.symptoms if s.symptom_key}
    found = dict(
        session.execute(select(Symptom.key, Symptom.id).where(Symptom.key.in_(keys))).all()
    )
    unknown = sorted(keys - found.keys())
    if unknown:
        raise BadDraft(f"Unknown symptoms: {', '.join(unknown)}")
    return found


def _has_bowel_entries(session: Session, user_id: uuid.UUID, day: date) -> bool:
    found = session.scalar(
        select(BowelEntry.id)
        .where(BowelEntry.user_id == user_id, BowelEntry.log_date == day)
        .limit(1)
    )
    return found is not None


def _save_day(
    session: Session, user: User, message: Message, day: date, draft: Draft, now: datetime
) -> None:
    """Merge the draft into the day. Values the draft gives replace the old
    ones, values it leaves out keep what was there, and notes are added to
    the end. So a second message ("and I slept badly") adds to the day
    instead of wiping it."""
    log = session.scalar(
        select(DailyLog)
        .where(DailyLog.user_id == user.id, DailyLog.log_date == day)
        .with_for_update()
    )
    if log is None:
        log = DailyLog(user_id=user.id, log_date=day)
        session.add(log)

    given = draft.day
    for field in ("energy", "mood", "stress", "sleep_hours"):
        value = getattr(given, field)
        if value is not None:
            setattr(log, field, value)
    if given.notes:
        log.notes = f"{log.notes}\n{given.notes}" if log.notes else given.notes
    if given.no_bowel_movement:
        log.no_bowel_movement = True
    if draft.bowel:
        # A bowel movement was logged, so "none today" no longer holds.
        log.no_bowel_movement = False

    # Any confirmed draft is a check-in, even an empty "all fine today".
    # The first check-in of a day records how it was given and where it came from.
    if log.checked_in_at is None:
        log.checked_in_at = now
        log.source = CheckInSource.CHAT
        log.message_id = message.id


def _save_entries(
    session: Session,
    user: User,
    message: Message,
    day: date,
    draft: Draft,
    symptom_ids: dict[str, uuid.UUID],
) -> None:
    tz = ZoneInfo(user.timezone)

    def common(entry: DraftSymptom | DraftMeal | DraftBowel) -> dict:
        # Only as precise as the user was: a part of the day, or a clock time
        # they actually gave, turned into UTC in their own timezone.
        occurred_at = None
        if entry.clock_time is not None:
            occurred_at = datetime.combine(day, entry.clock_time, tzinfo=tz).astimezone(UTC)
        return {
            "user_id": user.id,
            "log_date": day,
            "part_of_day": entry.part_of_day,
            "occurred_at": occurred_at,
            "source": EntrySource.CHAT,
            "message_id": message.id,
        }

    for s in draft.symptoms:
        session.add(
            SymptomEntry(
                **common(s),
                symptom_id=symptom_ids.get(s.symptom_key) if s.symptom_key else None,
                other_text=s.other_text,
                severity=s.severity,
            )
        )
    for m in draft.meals:
        session.add(Meal(**common(m), description=m.description, tags=[str(t) for t in m.tags]))
    for b in draft.bowel:
        session.add(BowelEntry(**common(b), stool_type=b.stool_type))
