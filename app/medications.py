"""Medicines and supplements as a record of what the person takes or took.

Each is only what the person typed: a name and a dose that are never
checked against a list of drugs or read as numbers, so nothing here can
suggest a medicine or a dose. A start day is optional, since people often
don't remember it, and an empty stop day means they still take it.

Read with recorded_medications, which the Medicines page and the doctor
summary share, so they can't list one differently. Every query filters by
the user.
"""

import uuid
from datetime import date

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Medication


class MedicationOut(BaseModel):
    id: uuid.UUID
    name: str
    # As typed, e.g. "50 mcg". Empty if not given.
    dose: str | None
    # Empty if not known.
    started_on: date | None
    # Empty while it's still taken.
    stopped_on: date | None


def recorded_medications(session: Session, user_id: uuid.UUID) -> list[MedicationOut]:
    """Those still taken first, by name, so the list reads like the one a
    doctor asks for. Then those stopped, most recently stopped first."""
    rows = session.scalars(select(Medication).where(Medication.user_id == user_id))
    meds = [MedicationOut.model_validate(row, from_attributes=True) for row in rows]
    taking = sorted((m for m in meds if m.stopped_on is None), key=lambda m: (m.name.casefold(), m.id))
    stopped = sorted((m for m in meds if m.stopped_on is not None), key=lambda m: (m.stopped_on, m.id),
                     reverse=True)
    return taking + stopped

