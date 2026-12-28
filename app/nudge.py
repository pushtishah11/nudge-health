"""The evening nudge: asking each person who turned it on how their day was.

`python -m app.nudge` asks everyone who is due, once; a scheduler such as
cron runs it every few minutes. `--every 300` keeps it running, for a
developer's machine. Each person asked gets Nudge's question saved in their
conversation, for the day it asks about, and their reply goes the usual way
(app/chat/inbox.py).

It's due from their chosen time, in their own time zone, until their check-in
day ends at 4am (app/dates.py): the same stretch in which a reply counts for
that day. A time before 4am, such as 1am, asks about the day just ending.

It isn't sent to anyone who hasn't finished setup or turned it on, on a day
they already checked in or wrote to Nudge about, or twice for one day.
`users.nudged_on` keeps the last day asked about, read and set with the
person's row locked, so two runs at once can't both send.

Only in the app for now: the question waits on Today. A phone channel will
send it as an adapter around this, when there is one. The words are fixed
(app/chat/reply.py), so there's no AI call and nothing is paid for.
"""

import argparse
import logging
import time as clock
import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.chat import reply
from app.dates import CHECK_IN_DAY_STARTS, check_in_day
from app.db import SessionLocal
from app.models import DailyLog, Message, User
from app.models.chat import Direction
from app.models.people import Channel

log = logging.getLogger(__name__)


def due_day(timezone: str, at: time, now: datetime) -> date | None:
    """The day the nudge would ask about at `now`, if it's due then: from `at`
    on that day, in `timezone`, until the check-in day ends."""
    day = check_in_day(timezone, now)
    # A time before the day ends (1am) comes on the calendar day after.
    asks_on = day + timedelta(days=1) if at < CHECK_IN_DAY_STARTS else day
    return day if now >= datetime.combine(asks_on, at, tzinfo=ZoneInfo(timezone)) else None


def people_to_ask(session: Session) -> list[uuid.UUID]:
    """Everyone who might be due: set up, with the nudge on, in the app."""
    return list(session.scalars(
        select(User.id).where(User.nudge_on, User.consent_at.is_not(None), User.channel == Channel.IN_APP)
    ))


def nudge_if_due(session: Session, user: User, now: datetime) -> bool:
    """Ask the person how their day was, if they're due. Says whether it did.
    Nothing here commits; the caller does, which releases the lock."""
    # Read again with the row locked: a run at the same time waits here, then
    # sees the day this one set.
    session.refresh(user, with_for_update=True)
    if not (user.nudge_on and user.set_up):
        return False
    day = due_day(user.timezone, user.checkin_time, now)
    if day is None or (user.nudged_on is not None and user.nudged_on >= day):
        return False
    if _heard_from(session, user, day):
        return False
    user.nudged_on = day
    session.add(Message(
        user_id=user.id,
        direction=Direction.OUTBOUND,
        channel=Channel.IN_APP,
        body=reply.NUDGE,
        log_date=day,
        created_at=now,
    ))
    session.flush()
    return True


def _heard_from(session: Session, user: User, day: date) -> bool:
    """Whether the person already checked in that day, or wrote to Nudge
    about it: either way there's nothing to ask."""
    checked_in = exists().where(
        DailyLog.user_id == user.id, DailyLog.log_date == day, DailyLog.checked_in_at.is_not(None)
    )
    wrote = exists().where(
        Message.user_id == user.id, Message.log_date == day, Message.direction == Direction.INBOUND
    )
    return session.scalar(select(checked_in | wrote))


def send_due(now: datetime) -> int:
    """Ask everyone who's due, each in a transaction of their own, so one
    person's problem doesn't stop the rest. Returns how many were asked."""
    sent = 0
    with SessionLocal() as session:
        for user_id in people_to_ask(session):
            try:
                user = session.get(User, user_id)
                if user is not None and nudge_if_due(session, user, now):
                    sent += 1
                session.commit()
            except Exception as error:
                session.rollback()
                # The kind of problem only: never who, or anything they said.
                log.warning("A nudge couldn't be sent: %s", type(error).__name__)
    return sent


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Ask everyone who's due how their day was.")
    parser.add_argument("--every", type=int, metavar="SECONDS", help="keep running, asking again this often")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    while True:
        # Only how many: never who, or what anyone said.
        log.info("Nudges sent: %d", send_due(datetime.now(UTC)))
        if not args.every:
            return
        clock.sleep(args.every)


if __name__ == "__main__":
    main()
