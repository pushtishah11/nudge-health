"""Checking what a person chose to track: a timezone, packs and symptoms.

Setup and settings both take the same choices, so they're checked in one
place and can't accept different things. Nothing here writes.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Pack, Symptom
from app.models.people import PackStatus
from app.users.accounts import is_known_timezone


class ChoiceError(ValueError):
    """The choices can't be used as they are (unknown key, timezone, ...)."""


@dataclass(frozen=True)
class PackChoice:
    key: str
    status: PackStatus


def check_choices(session: Session, timezone: str, packs: list[PackChoice], symptom_keys: list[str]) -> dict:
    """Refuse anything unknown, or a pack chosen twice. Returns each chosen
    pack's id by its key."""
    if not is_known_timezone(timezone):
        raise ChoiceError(f"Unknown timezone: {timezone}")
    pack_keys = [choice.key for choice in packs]
    if len(pack_keys) != len(set(pack_keys)):
        raise ChoiceError("A pack was chosen more than once")
    pack_ids = _ids_by_key(session, Pack, pack_keys)
    _ids_by_key(session, Symptom, symptom_keys)  # refuses unknown symptoms
    return pack_ids


def _ids_by_key(session: Session, model, keys: list[str]) -> dict:
    found = dict(session.execute(select(model.key, model.id).where(model.key.in_(keys))).all())
    unknown = sorted(set(keys) - found.keys())
    if unknown:
        raise ChoiceError(f"Unknown {model.__tablename__}: {unknown}")
    return found
