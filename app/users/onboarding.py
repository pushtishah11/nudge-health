"""Finishing setup: consent, packs and which symptoms to track.

Everything is checked before anything is written, so a mistake anywhere in
the request leaves the account exactly as it was. Nothing here commits.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dates import local_today
from app.models import Pack, Symptom, User, UserPack
from app.models.people import PackStatus
from app.tracking import start_tracking
from app.users.accounts import is_known_timezone


class OnboardingError(ValueError):
    """The request can't be used as it is (unknown key, timezone, ...)."""


class AlreadySetUp(Exception):
    """Setup has been done before; changes go through settings instead."""


@dataclass(frozen=True)
class PackChoice:
    key: str
    status: PackStatus


def complete_onboarding(
    session: Session,
    user: User,
    *,
    timezone: str,
    packs: list[PackChoice],
    symptom_keys: list[str],
    name: str | None,
    now: datetime,
) -> None:
    """Record consent, the user's packs and the symptoms they'll track.

    Only call this once the user has said yes to consent: the API makes
    consent=true a required part of the request.
    """
    if user.consent_at is not None:
        raise AlreadySetUp()

    # ---- check everything first
    if not is_known_timezone(timezone):
        raise OnboardingError(f"Unknown timezone: {timezone}")
    pack_keys = [choice.key for choice in packs]
    if len(pack_keys) != len(set(pack_keys)):
        raise OnboardingError("A pack was chosen more than once")
    pack_ids = _ids_by_key(session, Pack, pack_keys)
    _ids_by_key(session, Symptom, symptom_keys)  # refuses unknown symptoms

    # ---- then write
    user.consent_at = now
    user.timezone = timezone
    if name is not None:
        user.name = name
    for choice in packs:
        session.add(UserPack(user_id=user.id, pack_id=pack_ids[choice.key], status=choice.status))
    # Tracking starts on the user's own today, in the timezone they just chose.
    start_tracking(session, user.id, symptom_keys, on=local_today(timezone, now))


def _ids_by_key(session: Session, model, keys: list[str]) -> dict:
    found = dict(session.execute(select(model.key, model.id).where(model.key.in_(keys))).all())
    unknown = sorted(set(keys) - found.keys())
    if unknown:
        raise OnboardingError(f"Unknown {model.__tablename__}: {unknown}")
    return found
