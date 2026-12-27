"""Medicines and supplements: list, add, edit and delete.

A name and a dose are kept exactly as typed and never checked against a
list of drugs, so nothing here can suggest a medicine or a dose. Stopping
one is an edit that gives it a stop day, which keeps the history; deleting
is for one added by mistake, and takes its logged doses with it.

Every query filters by the signed-in user, and another user's medicine is
answered with 404, never 403.
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, SessionDep
from app.dates import local_today
from app.medications import MedicationOut, recorded_medications
from app.models import Medication, User

router = APIRouter(prefix="/medications", tags=["medications"])

AFTER_TODAY = "A medicine can't start or stop after today."


class MedicationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    # Left out, or blank, when not given.
    dose: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    started_on: date | None = None
    # Left out while it's still taken.
    stopped_on: date | None = None

    @field_validator("dose")
    @classmethod
    def _blank_is_not_given(cls, dose: str | None) -> str | None:
        return dose or None

    @model_validator(mode="after")
    def _stops_after_it_starts(self) -> "MedicationIn":
        if self.started_on and self.stopped_on and self.stopped_on < self.started_on:
            raise ValueError("a medicine can't stop before it starts")
        return self


@router.get("", response_model=list[MedicationOut])
def list_medications(user: CurrentUser, session: SessionDep) -> list[MedicationOut]:
    """Those still taken first, by name, then those stopped, most recent first."""
    return recorded_medications(session, user.id)


@router.post("", response_model=MedicationOut, status_code=status.HTTP_201_CREATED)
def add_medication(body: MedicationIn, user: CurrentUser, session: SessionDep) -> MedicationOut:
    return _save(session, user, Medication(user_id=user.id), body)


@router.put("/{medication_id}", response_model=MedicationOut)
def edit_medication(
    medication_id: uuid.UUID, body: MedicationIn, user: CurrentUser, session: SessionDep
) -> MedicationOut:
    """Replace it as a whole, e.g. to say it was stopped."""
    return _save(session, user, _find(session, user, medication_id), body)


@router.delete("/{medication_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_medication(medication_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    session.delete(_find(session, user, medication_id))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _save(session: Session, user: User, medication: Medication, body: MedicationIn) -> MedicationOut:
    today = local_today(user.timezone)
    if any(day is not None and day > today for day in (body.started_on, body.stopped_on)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, AFTER_TODAY)
    medication.name = body.name
    medication.dose = body.dose
    medication.started_on = body.started_on
    medication.stopped_on = body.stopped_on
    session.add(medication)  # a new one joins the session; an edited one is already in it
    session.commit()
    return MedicationOut.model_validate(medication, from_attributes=True)


def _find(session: Session, user: User, medication_id: uuid.UUID) -> Medication:
    # Filtering by user_id is what keeps one user's medicines from another.
    medication = session.scalar(
        select(Medication).where(Medication.id == medication_id, Medication.user_id == user.id)
    )
    if medication is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such medicine")
    return medication
