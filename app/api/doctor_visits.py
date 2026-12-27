"""Doctor visits: list, add, edit and delete.

A visit is a day, one already had or one booked up to a year ahead, and
optional notes kept exactly as typed. Nothing here reminds anyone of a
visit or reads the notes.

Every query filters by the signed-in user, and another user's visit is
answered with 404, never 403.
"""

import uuid
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, SessionDep
from app.dates import local_today
from app.doctor_visits import RecordedVisits, VisitOut, recorded_visits
from app.models import DoctorVisit, User

router = APIRouter(prefix="/doctor-visits", tags=["doctor visits"])

# 366, so a year ahead always fits, leap day or not.
MOST_DAYS_AHEAD = 366
TOO_FAR_AHEAD = "A visit can be booked at most a year ahead."


class VisitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    visit_date: date
    # Left out, or blank, when there are none.
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None

    @field_validator("notes")
    @classmethod
    def _blank_is_none(cls, notes: str | None) -> str | None:
        return notes or None


@router.get("", response_model=RecordedVisits)
def list_visits(user: CurrentUser, session: SessionDep) -> RecordedVisits:
    """Those still to come, soonest first, and those had, most recent first."""
    return recorded_visits(session, user.id, local_today(user.timezone))


@router.post("", response_model=VisitOut, status_code=status.HTTP_201_CREATED)
def add_visit(body: VisitIn, user: CurrentUser, session: SessionDep) -> VisitOut:
    return _save(session, user, DoctorVisit(user_id=user.id), body)


@router.put("/{visit_id}", response_model=VisitOut)
def edit_visit(visit_id: uuid.UUID, body: VisitIn, user: CurrentUser, session: SessionDep) -> VisitOut:
    """Replace it as a whole."""
    return _save(session, user, _find(session, user, visit_id), body)


@router.delete("/{visit_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_visit(visit_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    session.delete(_find(session, user, visit_id))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _save(session: Session, user: User, visit: DoctorVisit, body: VisitIn) -> VisitOut:
    if body.visit_date > local_today(user.timezone) + timedelta(days=MOST_DAYS_AHEAD):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, TOO_FAR_AHEAD)
    visit.visit_date = body.visit_date
    visit.notes = body.notes
    session.add(visit)  # a new one joins the session; an edited one is already in it
    session.commit()
    return VisitOut.model_validate(visit, from_attributes=True)


def _find(session: Session, user: User, visit_id: uuid.UUID) -> DoctorVisit:
    # Filtering by user_id is what keeps one user's visits from another.
    visit = session.scalar(
        select(DoctorVisit).where(DoctorVisit.id == visit_id, DoctorVisit.user_id == user.id)
    )
    if visit is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such visit")
    return visit
