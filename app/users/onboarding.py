"""Finishing setup: consent, packs and which symptoms to track.

Everything is checked before anything is written, so a mistake anywhere in
the request leaves the account exactly as it was. Nothing here commits.
"""

from datetime import datetime, time

from sqlalchemy.orm import Session

from app.dates import local_today
from app.models import User, UserPack
from app.tracking import start_tracking
from app.users.choices import PackChoice, check_choices


class AlreadySetUp(Exception):
    """Setup has been done before; changes go through settings instead."""


def complete_onboarding(
    session: Session,
    user: User,
    *,
    timezone: str,
    packs: list[PackChoice],
    symptom_keys: list[str],
    name: str | None,
    now: datetime,
    nudge_on: bool = False,
    nudge_at: time = time(21),
) -> None:
    """Record consent, the user's packs and the symptoms they'll track, and
    whether and when they'd like a nudge each evening (off unless they say).

    Only call this once the user has said yes to consent: the API makes
    consent=true a required part of the request.
    """
    if user.consent_at is not None:
        raise AlreadySetUp()

    # ---- check everything first
    pack_ids = check_choices(session, timezone, packs, symptom_keys)

    # ---- then write
    user.consent_at = now
    user.timezone = timezone
    user.nudge_on = nudge_on
    user.checkin_time = nudge_at
    if name is not None:
        user.name = name
    for choice in packs:
        session.add(UserPack(user_id=user.id, pack_id=pack_ids[choice.key], status=choice.status))
    # Tracking starts on the user's own today, in the timezone they just chose.
    start_tracking(session, user.id, symptom_keys, on=local_today(timezone, now))

