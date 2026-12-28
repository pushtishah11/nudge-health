"""Changing what a person chose after setup: their name, timezone, nightly
nudge, packs and symptoms.

The whole set is sent each time, as the settings page shows it, and the
changes are worked out here. Everything is checked before anything is
written, with the same checks as setup (app/users/choices.py). Symptoms
start and stop through change_tracking, so the days already logged keep
their meaning. Nothing here commits.
"""

from dataclasses import dataclass
from datetime import datetime, time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dates import local_today
from app.models import DailyLog, Pack, Symptom, User, UserPack, UserSymptom
from app.periods import lock
from app.tracking import change_tracking
from app.users.choices import PackChoice, check_choices


@dataclass(frozen=True)
class Settings:
    name: str | None
    timezone: str
    nudge_on: bool
    # Their own local time, whether the nudge is on or off, so turning it
    # back on keeps the time they had.
    nudge_at: time
    # By key, so the same choices always read the same way.
    packs: list[PackChoice]
    # Tracked from here on: one stopping from tomorrow isn't listed, and
    # one starting tomorrow is.
    symptoms: list[str]


def read_settings(session: Session, user: User) -> Settings:
    packs = session.execute(
        select(Pack.key, UserPack.status)
        .join(UserPack, UserPack.pack_id == Pack.id)
        .where(UserPack.user_id == user.id)
        .order_by(Pack.key)
    )
    symptoms = session.scalars(
        select(Symptom.key)
        .join(UserSymptom, UserSymptom.symptom_id == Symptom.id)
        .where(UserSymptom.user_id == user.id, UserSymptom.stopped_on.is_(None))
        .order_by(Symptom.key)
    )
    return Settings(
        name=user.name,
        timezone=user.timezone,
        nudge_on=user.nudge_on,
        nudge_at=user.checkin_time,
        packs=[PackChoice(key=key, status=status) for key, status in packs],
        symptoms=list(symptoms),
    )


def change_settings(
    session: Session,
    user: User,
    *,
    name: str | None,
    timezone: str,
    nudge_on: bool,
    nudge_at: time,
    packs: list[PackChoice],
    symptom_keys: list[str],
    now: datetime,
) -> None:
    """Make the person's settings exactly these. Raises ChoiceError, with
    nothing changed, for anything unknown."""
    # ---- check everything first
    pack_ids = check_choices(session, timezone, packs, symptom_keys)

    # ---- then write, one change at a time per person, so two saves at once
    # can't both start the same symptom
    lock(session, user)
    user.name = name
    user.timezone = timezone
    user.nudge_on = nudge_on
    user.checkin_time = nudge_at

    chosen = {pack_ids[choice.key]: choice.status for choice in packs}
    for row in session.scalars(select(UserPack).where(UserPack.user_id == user.id)):
        if row.pack_id in chosen:
            row.status = chosen.pop(row.pack_id)
        else:
            session.delete(row)
    for pack_id, status in chosen.items():
        session.add(UserPack(user_id=user.id, pack_id=pack_id, status=status))

    # The day the change is made, in the timezone being saved, like setup.
    today = local_today(timezone, now)
    checked_in_today = session.scalar(
        select(DailyLog.id).where(
            DailyLog.user_id == user.id, DailyLog.log_date == today, DailyLog.checked_in_at.is_not(None)
        )
    ) is not None
    change_tracking(session, user.id, set(symptom_keys), today, checked_in_today=checked_in_today)
